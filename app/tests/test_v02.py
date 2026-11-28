from datetime import datetime,timedelta
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import sqlite3
import pytest
from test_workflows import env,write,key
from adc_app.db import insert
from adc_app.domain import issue_invoice
from adc_app.maintenance import run_due,status,put_json
from adc_app.backup import snapshot
from adc_app.xlsx import workbook


def test_reset_requires_new_password_revokes_sessions_and_never_logs_secret(env):
    app,cfg,login,root=env
    admin,front=login('admin'),login('frontdesk')
    body={'password':'TemporaryOnly2026!','reason':'本人忘记密码','request_key':key()}
    write(front,'/users/4/reset-password',body,403)
    write(admin,'/users/1/reset-password',body,400)
    write(admin,'/users/2/reset-password',body)
    assert front.get('/api/bootstrap').status_code==401
    assert write(admin,'/users/2/reset-password',body)['replayed']
    write(admin,'/users/2/reset-password',{**body,'password':'AnotherTemporary2026!'},409)
    target=login('frontdesk','TemporaryOnly2026!')
    assert target.get('/api/auth/me').json()['user']['must_change_password']==1
    assert target.get('/api/patients?clinic_id=1').status_code==403
    assert target.get('/api/bootstrap').status_code==403
    assert target.post('/api/auth/password',json={'old_password':'TemporaryOnly2026!','new_password':'TemporaryOnly2026!'}).status_code==400
    assert target.post('/api/auth/password',json={'old_password':'TemporaryOnly2026!','new_password':'MyChangedSecret2026!'}).status_code==200
    assert login('frontdesk','MyChangedSecret2026!').get('/api/bootstrap').status_code==200
    # Replaying the admin's old request must not change the user's new password again.
    assert write(admin,'/users/2/reset-password',body)['replayed']
    assert login('frontdesk','MyChangedSecret2026!').get('/api/auth/me').json()['user']['must_change_password']==0
    with app.state.db.read() as c:
        assert 'TemporaryOnly2026!' not in str([tuple(r) for r in c.execute('SELECT * FROM command_receipt')])
        assert 'TemporaryOnly2026!' not in str([tuple(r) for r in c.execute('SELECT * FROM audit_log')])


def test_reset_does_not_enable_disabled_user(env):
    app,cfg,login,root=env;admin=login('admin')
    write(admin,'/users/7/enabled',{'enabled':False},method='PATCH')
    write(admin,'/users/7/reset-password',{'password':'TemporaryNew2026!','reason':'管理员核实重置'})
    assert root.post('/api/auth/login',json={'username':'frontdesk_yuexiu','password':'TemporaryNew2026!'}).status_code==401


def add_history(db,count=215):
    with db.write() as c:
        for n in range(count):
            pid=insert(c,'patient',patient_no=f'BULK-{n:04}',name=f'历史患者{n:04}',birth_date='1990-01-01',billing_address='测试',phone='13800001111',emergency_name='家属',emergency_phone='13800002222')
            insert(c,'patient_clinic',patient_id=pid,clinic_id=1)
            vid=insert(c,'visit',visit_no=f'HISTORY-{n:04}',patient_id=pid,dentist_id=1,clinic_id=1,arrived_at='2026-10-20 09:00:00',started_at='2026-10-20 09:05:00',chief_complaint='历史检查',operator_id=2)
            insert(c,'visit_treatment',visit_id=vid,treatment_id=1,quantity_milli=1000,unit_price_cents=8000,performed_at='2026-10-20 09:20:00',confirmed_at='2026-10-20 09:21:00',source_kind='ADDED',logical_line_no=1,change_reason='测试历史',label_snapshot='口腔检查',unit_snapshot='标准单位')
            c.execute("UPDATE visit SET treatment_ended_at='2026-10-20 09:20:00',treatment_confirmed_at='2026-10-20 09:21:00',clinical_revision=1 WHERE id=?",(vid,))
            issue_invoice(c,vid,2,'2026-10-20 09:22:00','历史出单')


def test_pagination_over_old_caps_has_no_duplicates_or_missing_records(env):
    app,cfg,login,root=env;add_history(app.state.db)
    front,doctor,restricted=login('frontdesk'),login('dentist_lin'),login('frontdesk_yuexiu')
    for client,path,id_field in [(front,'/billing','visit_id'),(doctor,'/visits','id')]:
        found=[];total=None
        for page in range(1,12):
            r=client.get(f'/api{path}?clinic_id=1&q=HISTORY-&page={page}&page_size=20').json()
            total=r['total'];found.extend(x[id_field] for x in r['items'])
        assert total==215 and len(found)==len(set(found))==215
        assert client.get(f'/api{path}?clinic_id=1&page=1&date_from=2026-10-21&date_to=2026-10-19').status_code==400
    found=[]
    for offset in range(0,215,20):
        r=front.get(f'/api/patients?clinic_id=1&q=历史患者&limit=20&offset={offset}').json()
        assert r['total']==215;found.extend(x['id'] for x in r['items'])
    assert len(found)==len(set(found))==215
    assert restricted.get('/api/billing?clinic_id=1&page=1').status_code==403
    assert doctor.get('/api/visits?clinic_id=1&q=HISTORY-0000&page=1').json()['total']==1
    assert doctor.get('/api/visits?clinic_id=1&page=1&state=pending').json()['total']==1
    assert front.get('/api/billing?clinic_id=1&page=1&state=paid').json()['total']==1
    assert front.get('/api/billing?clinic_id=1&page=99999&q=HISTORY-').json()['page']==11


def test_billing_reissue_filter_keeps_corrected_paid_invoices_out_of_paid(env):
    app,cfg,login,root=env;doctor=login('dentist_lin');front=login('frontdesk')
    v=doctor.get('/api/visits/4').json()
    write(doctor,'/visits/4/amend',{'expected_revision':v['clinical_revision'],'reason':'更正数量','items':[{'line_id':x['id'],'quantity_milli':2000,'void':False} for x in v['treatments']]})
    assert front.get('/api/billing?clinic_id=1&page=1&state=reissue').json()['total']==1
    assert front.get('/api/billing?clinic_id=1&page=1&state=paid').json()['total']==0


def sheets(content):
    with ZipFile(BytesIO(content)) as z:
        assert z.testzip() is None
        parsed={name:ET.fromstring(z.read(name)) for name in z.namelist() if name.endswith('.xml') or name.endswith('.rels')}
        return {name:node for name,node in parsed.items() if name.startswith('xl/worksheets/')}


def test_excel_export_matches_report_and_preserves_pending_values(env):
    app,cfg,login,root=env;finance=login('finance')
    assert login('frontdesk').get('/api/reports/quarter/export?quarter=2026-10-01').status_code==403
    report=finance.get('/api/reports/quarter?quarter=2026-10-01').json()
    r=finance.get('/api/reports/quarter/export?quarter=2026-10-01')
    assert r.status_code==200 and r.headers['content-type'].startswith('application/vnd.openxmlformats')
    data=sheets(r.content);assert len(data)==6
    ns={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    summary=data['xl/worksheets/sheet1.xml'];mapping={}
    for row in summary.findall('.//x:row',ns):
        cells=row.findall('x:c',ns)
        if len(cells)>=2:mapping[''.join(cells[0].itertext())]=''.join(cells[1].itertext())
    assert mapping['有效结算收入']==str(report['revenue_cents']//100)
    assert mapping['正式净利润']=='待核' and mapping['基金']=='待核'
    assert mapping['M1有效样本数']=='1'
    write(finance,'/reports/quarter/2026-10-01/confirm',{'acknowledge_complete':True})
    assert finance.get('/api/reports/quarter/export?quarter=2026-10-01').status_code==200


def test_excel_user_strings_cannot_be_formulas():
    data=sheets(workbook([('文字',[['标题'],['=HYPERLINK("https://example.invalid")'],['+1+1'],['<xml>& 中文\x01']])]))
    ns={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    sheet=next(iter(data.values()))
    assert not sheet.findall('.//x:f',ns)
    assert all(c.attrib['t']=='inlineStr' for c in sheet.findall('.//x:c',ns))


def test_automatic_backup_interval_retention_and_restore_copy(env):
    app,cfg,login,root=env;admin=login('admin');db=app.state.db
    assert run_due(db)
    assert not run_due(db)
    manual=cfg.db_path.parent/'backups'/'adc-20261030-150000-12345678.sqlite'
    snapshot(cfg.db_path,manual)
    write(admin,'/backup-policy',{'enabled':True,'interval_hours':1,'keep_count':3},method='PUT')
    for _ in range(5):cfg.fixed_now+=timedelta(hours=2);assert run_due(db)
    files=list((cfg.db_path.parent/'backups').glob('adc-auto-*.sqlite'))
    assert len(files)==3 and manual.exists()
    latest=status(db)['last_file']
    assert admin.get('/api/backups/'+latest).status_code==200
    result=write(admin,f'/backups/{latest}/restore-copy')
    with sqlite3.connect(result['path']) as c:
        assert c.execute('SELECT COUNT(*) FROM auth_session').fetchone()[0]==0
        assert c.execute('SELECT COUNT(*) FROM patient').fetchone()[0]==8
    assert admin.get('/api/auth/me').status_code==200
    write(admin,'/backup-policy',{'enabled':False,'interval_hours':1,'keep_count':3},method='PUT')
    cfg.fixed_now+=timedelta(hours=2);assert not run_due(db)
    assert login('frontdesk').get('/api/backup-policy').status_code==403


def test_backup_failure_is_visible_without_deleting_previous_snapshots(env,monkeypatch):
    app,cfg,login,root=env;db=app.state.db
    assert run_due(db);cfg.fixed_now+=timedelta(days=2)
    def failure(*args):raise OSError('simulated disk full')
    monkeypatch.setattr('adc_app.maintenance.snapshot_database',failure)
    assert not run_due(db)
    assert status(db)['error']
    assert len(list((cfg.db_path.parent/'backups').glob('*.sqlite')))==1


def test_audit_paging_and_reset_reason_search(env):
    app,cfg,login,root=env;admin=login('admin')
    for n in range(28):write(admin,'/users/7/enabled',{'enabled':bool(n%2)},method='PATCH')
    a=admin.get('/api/audit?page=1&page_size=10&q=user.enabled:7').json()
    b=admin.get('/api/audit?page=2&page_size=10&q=user.enabled:7').json()
    assert a['total']==b['total']==28
    assert not {x['id'] for x in a['items']} & {x['id'] for x in b['items']}
    assert admin.get('/api/audit?page=1&date_from=2026-10-31').json()['total']==0


def test_reset_revokes_already_authenticated_but_not_yet_committed_request(env,monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    import adc_app.routes_patients as patients
    app,cfg,login,root=env;front=login('frontdesk');admin=login('admin')
    entered,release=threading.Event(),threading.Event()
    actual=patients.mutate
    def delayed(*args,**kwargs):
        entered.set();assert release.wait(10);return actual(*args,**kwargs)
    monkeypatch.setattr(patients,'mutate',delayed)
    body={'reviewed':True,'allergies':[],'record_version':1,'request_key':key()}
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(front.put,'/api/patients/1/allergies',json=body)
        assert entered.wait(5)
        write(admin,'/users/2/reset-password',{'password':'RaceTemporary2026!','reason':'竞态验证'})
        release.set();assert future.result().status_code==401
    with app.state.db.read() as c:
        assert c.execute('SELECT record_version FROM patient WHERE id=1').fetchone()[0]==1


def test_incomplete_backup_files_do_not_evict_good_snapshots(env):
    app,cfg,login,root=env;db=app.state.db
    with db.write() as c:put_json(c,'backup_policy',{'enabled':True,'interval_hours':1,'keep_count':3})
    for _ in range(3):assert run_due(db);cfg.fixed_now+=timedelta(hours=2)
    folder=cfg.db_path.parent/'backups'
    for n in range(2):(folder/f'adc-auto-20990101-000000-0000000{n}.sqlite').write_bytes(b'interrupted')
    assert run_due(db)
    good=[]
    for p in folder.glob('*.sqlite'):
        if p.read_bytes().startswith(b'SQLite format 3'):good.append(p)
    assert len(good)==3
    assert not list(folder.glob('*.partial'))


def test_restore_failure_returns_to_actual_running_database_and_port(env,tmp_path,monkeypatch):
    import manage_service as service
    import adc_app.backup as backup
    app,cfg,login,root=env
    runtime=tmp_path/'runtime';runtime.mkdir()
    monkeypatch.setattr(service,'STATE',runtime/'state.json');monkeypatch.setattr(service,'CONFIG',runtime/'config.json')
    state={'pid':42,'instance':'owned','database':str(cfg.db_path),'port':9099,'host':'127.0.0.1'}
    service.save(service.STATE,state)
    service.save(service.CONFIG,{'database':str(tmp_path/'wrong.sqlite'),'port':8080,'host':'0.0.0.0'})
    current={'running':True};starts=[];backups=[]
    monkeypatch.setattr(service,'owns',lambda s:current['running'])
    monkeypatch.setattr(service,'stop',lambda:current.update(running=False))
    def start():
        config=service.read(service.CONFIG);starts.append(config)
        if len(starts)==1:raise RuntimeError('simulated startup failure')
        current['running']=True
    monkeypatch.setattr(service,'start',start)
    actual=backup.snapshot
    def record(source,target):backups.append(str(source));return actual(source,target)
    monkeypatch.setattr(backup,'snapshot',record)
    for variable in ('ADC_DATABASE','ADC_HOST','ADC_PORT'):monkeypatch.delenv(variable,raising=False)
    source=tmp_path/'input.sqlite';snapshot(cfg.db_path,source)
    with pytest.raises(RuntimeError,match='simulated startup failure'):service.restore_to_new(source)
    assert starts[-1]['database']==str(cfg.db_path) and starts[-1]['port']==9099 and starts[-1]['host']=='127.0.0.1'
    assert str(cfg.db_path) in backups and current['running']


def test_cancel_statistics_exclude_reschedules_clinic_cancels_future_and_unresolved(env):
    app,cfg,login,root=env
    with app.state.db.write() as c:
        def booking(day,hour,patient=1):
            sid=insert(c,'dentist_schedule',dentist_id=2,clinic_id=1,starts_at=f'{day} {hour:02}:00:00',ends_at=f'{day} {hour:02}:30:00',operator_id=6,changed_at=f'{day} 08:00:00')
            return insert(c,'appointment',appointment_no=key(),patient_id=patient,schedule_id=sid,starts_at=f'{day} {hour:02}:00:00',ends_at=f'{day} {hour:02}:30:00',chief_complaint='统计测试',request_key=key(),operator_id=2,created_at=f'{day} 08:00:00')
        def event(a,kind,initiator='PATIENT',replacement=None,day='2026-10-20'):
            insert(c,'appointment_event',appointment_id=a,event_kind=kind,initiator=initiator,replacement_id=replacement,reason='统计测试',occurred_at=f'{day} 20:00:00',request_key=key(),operator_id=2)
        ids=[booking('2026-10-20',h,1) for h in (9,10,11,12,13,14)]
        insert(c,'visit',visit_no='STAT-VISIT',appointment_id=ids[0],patient_id=1,dentist_id=2,clinic_id=1,arrived_at='2026-10-20 09:00:00',chief_complaint='已到诊',operator_id=2)
        event(ids[1],'CANCEL');event(ids[2],'CANCEL','CLINIC');event(ids[3],'NO_SHOW')
        # A future replacement is outside the denominator; the old booking is rescheduled.
        replacement=booking('2026-11-20',9)
        event(ids[4],'RESCHEDULE',replacement=replacement)
        # ids[5] stays unresolved; a prior-quarter cancellation also stays excluded.
        prior=booking('2026-09-20',9);event(prior,'CANCEL',day='2026-09-20')
    finance=login('finance')
    report=finance.get('/api/reports/quarter?quarter=2026-10-01').json()
    row=next(x for x in report['appointment_stats'] if x['clinic_id']==1)
    assert row['arrived']==5 and row['patient_cancel']==1 and row['clinic_cancel']==1 and row['no_show']==1
    assert row['unresolved']==1 and row['denominator']==7
    assert row['patient_cancel_rate']==pytest.approx(1/7) and row['no_show_rate']==pytest.approx(1/7)
    data=sheets(finance.get('/api/reports/quarter/export?quarter=2026-10-01').content)
    text=''.join(data['xl/worksheets/sheet6.xml'].itertext())
    assert '排除：改约转出' in text and '排除：未到期' in text and '排除：待核实' in text
