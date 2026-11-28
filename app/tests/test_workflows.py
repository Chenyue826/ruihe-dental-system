"""Integration checks use isolated databases; they never touch data/adc.sqlite."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4
import sqlite3
import os
import pytest
from fastapi.testclient import TestClient
from adc_app.app import create_app
from adc_app.db import Settings, Database
from adc_app.backup import snapshot, restore
from adc_app.security import DEMO_PASSWORD


def key(): return str(uuid4())


@pytest.fixture
def env(tmp_path):
    cfg = Settings(db_path=tmp_path / "app.sqlite", fixed_now=datetime(2026, 10, 30, 15, 0, 0))
    app = create_app(cfg)
    remote_server=None
    if os.getenv('ADC_TEST_REMOTE')=='1':
        import httpx
        from hrana_fixture import HranaFixture
        remote_server=HranaFixture(tmp_path/'remote.sqlite')
        cfg.remote_url='https://test.turso.io';cfg.remote_token='fake-test-token'
        app.state.db._remote_transport=httpx.MockTransport(remote_server)
        cfg._remote_transport=app.state.db._remote_transport
    with TestClient(app) as root:
        clients = []
        def login(name, password=DEMO_PASSWORD):
            c = TestClient(app)
            clients.append(c)
            response = c.post('/api/auth/login', json={'username': name, 'password': password})
            assert response.status_code == 200, response.text
            c.headers['X-CSRF-Token'] = response.json()['csrf_token']
            return c
        yield app, cfg, login, root
        for client in clients: client.close()
    if remote_server:remote_server.close()


def write(client, path, body=None, status=200, method='POST'):
    payload = {'request_key': key(), **(body or {})}
    r = client.request(method, '/api'+path, json=payload)
    assert r.status_code == status, (path, r.status_code, r.text)
    return r.json()


def appointment(**values):
    return dict(clinic_id=1, patient_id=1, dentist_id=2, operatory_id=2,
                starts_at='2026-10-31T15:00:00', duration_minutes=30,
                chief_complaint='测试复诊', **values)


def test_login_scopes_and_csrf(env):
    app, cfg, login, root = env
    assert root.get('/api/bootstrap').status_code == 401
    front = login('frontdesk')
    assert front.get('/api/visits/1').status_code == 403
    assert front.get('/api/users').status_code == 403
    assert front.post('/api/appointments/5/arrive', json={'request_key': key()}, headers={'X-CSRF-Token': ''}).status_code == 403
    assert front.post('/api/appointments/5/arrive', json={'request_key': key()}, headers={'Origin':'https://other.example'}).status_code == 403
    doctor = login('dentist_lin')
    assert doctor.get('/api/visits/1').status_code == 200
    assert doctor.get('/api/visits/2').status_code == 403
    restricted = login('frontdesk_yuexiu')
    assert restricted.get('/api/patients/1').status_code == 404
    body = appointment();body.update(clinic_id=2, dentist_id=1, operatory_id=4)
    write(restricted, '/appointments', body, 404)
    with app.state.db.read() as c:
        assert not c.execute('SELECT 1 FROM patient_clinic WHERE patient_id=1 AND clinic_id=2').fetchone()


def test_patient_persistence_and_concurrent_edit(env):
    app, cfg, login, root = env
    front = login('frontdesk')
    p = dict(clinic_id=1,name='测试新患者',birth_date='1990-01-02',sex='女',
             billing_address='测试地址',phone='13800000000',email='',emergency_name='测试联系人',
             emergency_phone='13800000000',allergy_reviewed=False,allergies=[],request_key=key())
    result = write(front, '/patients', p)
    assert write(front, '/patients', p)['replayed']
    second = write(front, '/patients', {**p,'request_key':key(),'name':'同手机号家属'})
    assert result['id'] != second['id']
    pid = result['id']
    update = {**p,'request_key':key(),'record_version':1,'allergy_reviewed':True,'allergies':['乳胶','青霉素']}
    write(front, f'/patients/{pid}', update, method='PUT')
    write(front, f'/patients/{pid}', {**update,'request_key':key()},409,method='PUT')
    with TestClient(create_app(cfg)) as restarted:
        r=restarted.post('/api/auth/login',json={'username':'frontdesk','password':DEMO_PASSWORD})
        assert r.status_code==200
        p2=restarted.get(f'/api/patients/{pid}').json()
        assert p2['name']=='测试新患者' and len(p2['allergies'])==2 and p2['record_version']==2


def test_appointment_conflicts_reschedule_rollback_and_arrival(env):
    app,cfg,login,root=env;front=login('frontdesk')
    body=appointment();a=write(front,'/appointments',body)['id']
    write(front,'/appointments',{**body,'patient_id':3,'operatory_id':3},409)
    write(front,'/appointments',{**body,'dentist_id':1,'clinic_id':2,'operatory_id':4},409)
    write(front,'/appointments',{**body,'patient_id':3,'dentist_id':3},409)
    write(front,f'/appointments/{a}/reschedule',{**body,'starts_at':'2026-10-31T18:00:00','reason':'超出排班'},409)
    with app.state.db.read() as c:
        assert c.execute('SELECT booking_state FROM appointment WHERE id=?',(a,)).fetchone()[0]=='CONFIRMED'
        assert c.execute('SELECT count(*) FROM appointment_event WHERE appointment_id=?',(a,)).fetchone()[0]==0
    new=write(front,f'/appointments/{a}/reschedule',{**body,'starts_at':'2026-10-31T15:15:00','reason':'延后十五分钟'})
    assert new['id']!=a
    write(front,'/appointments/5/no-show',{'reason':'尚未到时'},409)
    arrived=write(front,'/appointments/5/arrive')
    assert write(front,'/appointments/5/arrive')['id']==arrived['id']
    write(front,f'/appointments/{new["id"]}/arrive',status=400)


def test_two_receptionists_cannot_book_same_room(env):
    app,cfg,login,root=env
    a,b=login('frontdesk'),login('frontdesk')
    body=appointment()
    def book(client):return client.post('/api/appointments',json={**body,'request_key':key()}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(book,[a,b]))==[200,409]
    with app.state.db.read() as c:
        assert c.execute("SELECT count(*) FROM appointment WHERE starts_at='2026-10-31 15:00:00'").fetchone()[0]==1


def test_clinical_to_partial_payment_full_flow(env):
    app,cfg,login,root=env;doctor=login('dentist_lin');front=login('frontdesk')
    v=doctor.get('/api/visits/1').json()
    write(doctor,'/visits/1/confirm',{'expected_revision':v['draft']['revision'],'ended_at':'2026-10-30T14:55:00'})
    write(doctor,'/visits/1/draft',{'expected_revision':1,'items':[],'note':''},409,'PUT')
    invoice=write(front,'/visits/1/invoice')['id']
    pay={'amount_cents':10000,'channel':'微信','evidence_no':'TEST-R1','confirmed':False,'request_key':key()}
    receipt=write(front,f'/invoices/{invoice}/payments',pay)
    assert write(front,f'/invoices/{invoice}/payments',pay)['replayed']
    write(front,f'/invoices/{invoice}/payments',{**pay,'amount_cents':20000},409)
    assert front.get(f'/api/invoices/{invoice}').json()['balance']['outstanding_cents']==28000
    write(front,f'/payments/{receipt["id"]}/verify',{'outcome':'CONFIRMED','reason':'核对到账'})
    write(front,f'/invoices/{invoice}/payments',{'amount_cents':18001,'channel':'现金','evidence_no':'TEST-R2'},409)
    write(front,f'/invoices/{invoice}/payments',{'amount_cents':18000,'channel':'现金','evidence_no':'TEST-R2'})
    detail=front.get(f'/api/invoices/{invoice}').json()
    assert detail['balance']['outstanding_cents']==0
    assert len(detail['payments'])==2 and len(detail['versions'])==1
    write(front,f'/invoices/{invoice}/payments',{'amount_cents':1,'channel':'现金','evidence_no':'TEST-R3','operator_id':1},422)


def test_allergy_unknown_blocks_confirmation_and_stale_draft(env):
    app,cfg,login,root=env;doctor=login('dentist_xu')
    write(doctor,'/visits/2/start')
    draft={'expected_revision':0,'items':[{'treatment_id':1,'quantity_milli':1000,'location':'全口'}],'note':'实际检查'}
    write(doctor,'/visits/2/draft',draft,method='PUT')
    write(doctor,'/visits/2/draft',draft,409,'PUT')
    confirm={'expected_revision':1,'ended_at':'2026-10-30T15:00:00'}
    write(doctor,'/visits/2/confirm',confirm,409)
    write(doctor,'/patients/2/allergies',{'reviewed':True,'allergies':[],'record_version':1},method='PUT')
    write(doctor,'/visits/2/confirm',confirm)


@pytest.mark.parametrize('amount',[-1,0,1.5])
def test_payment_invalid_amounts(env,amount):
    app,cfg,login,root=env
    write(login('frontdesk'),'/invoices/1/payments',{'amount_cents':amount,'channel':'现金','evidence_no':'INVALID'},422)


def test_amendment_refund_preserves_history_and_invalidates_quarter(env):
    app,cfg,login,root=env;doctor=login('dentist_lin');front=login('frontdesk');finance=login('finance')
    write(finance,'/reports/quarter/2026-10-01/confirm',{'acknowledge_complete':True})
    before=front.get('/api/invoices/2').json()
    v=doctor.get('/api/visits/4').json();old_time=v['treatment_confirmed_at']
    items=[{'line_id':t['id'],'quantity_milli':t['quantity_milli'],'void':True} for t in v['treatments']]
    write(doctor,'/visits/4/amend',{'expected_revision':v['clinical_revision'],'items':items,'reason':'纠正误录项目'})
    report=finance.get('/api/reports/quarter?quarter=2026-10-01').json()
    assert not report['complete'] and report['fund_cents'] is None
    write(finance,'/reports/quarter/2026-10-01/confirm',{'acknowledge_complete':True},409)
    write(front,'/visits/4/invoice',{'reason':'按治疗更正重出'},409)
    refund={'original_entry_id':1,'amount_cents':30000,'channel':'现金','evidence_no':'REFUND-1','reason':'退回误录差额'}
    write(front,'/invoices/2/refunds',refund,403)
    write(finance,'/invoices/2/refunds',{**refund,'amount_cents':30001},409)
    write(finance,'/invoices/2/refunds',refund)
    write(finance,'/invoices/2/refunds',{**refund,'evidence_no':'REFUND-2','amount_cents':1},409)
    cfg.fixed_now=datetime(2027,1,2,15,0,0)
    write(front,'/visits/4/invoice',{'reason':'退款后按治疗更正出单'})
    after=front.get('/api/invoices/2').json()
    assert after['issued_at']==before['issued_at'] and len(after['versions'])==2
    assert after['balance']['outstanding_cents']==0 and after['balance']['total_cents']==0
    assert doctor.get('/api/visits/4').json()['treatment_confirmed_at']==old_time
    write(finance,'/reports/quarter/2026-10-01/confirm',{'acknowledge_complete':True})
    report=finance.get('/api/reports/quarter?quarter=2026-10-01').json()
    assert report['complete'] and report['fund_cents']==1300 and len(report['rows'])==3
    adjustment,=report['post_quarter_adjustments']
    assert adjustment['before_cents']==30000 and adjustment['after_cents']==0
    assert adjustment['changed_at'].startswith('2027-01-02')
    assert report['quarter_end_revenue_cents']==report['revenue_cents']+30000
    archive,=report['archives']
    assert archive['revenue_cents']==report['revenue_cents']
    assert archive['confirmed_at'].startswith('2027-01-02')


def test_group_and_store_follow_up_respect_scope(env):
    _,_,login,_=env
    manager=login('manager')
    assert manager.get('/api/reports/group').status_code==403
    assert manager.get('/api/reports/store/follow-up?clinic_id=1').status_code==200
    assert manager.get('/api/reports/store/follow-up?clinic_id=2').status_code==403
    executive=login('executive')
    report=executive.get('/api/reports/group')
    assert report.status_code==200
    assert {store['id'] for store in report.json()['stores']}=={1,2}
    doctor=login('dentist_lin')
    assert doctor.get('/api/visits/4/tooth-history?tooth=11').status_code==200
    assert doctor.get('/api/visits/4/tooth-history?tooth=19').status_code==400


def test_temporary_store_access_expires_in_existing_session(env):
    _,cfg,login,_=env
    admin=login('admin')
    manager=login('manager')
    path='/api/reports/store?clinic_id=2'
    assert manager.get(path).status_code==403
    write(admin,'/temporary-access',dict(account_id=6,clinic_id=2,expires_at='2026-10-30T16:00:00',reason='代班'))
    assert manager.get(path).status_code==200
    cfg.fixed_now=datetime(2026,10,30,16)
    assert manager.get(path).status_code==403


def test_store_target_and_cash_handoff(env):
    _,_,login,_=env
    executive=login('executive')
    manager=login('manager')
    front=login('frontdesk')
    target='/reports/store/target/1/2026-10-01'
    write(manager,target,{'receipt_cents':20000},403,method='PUT')
    write(executive,target,{'receipt_cents':20000},method='PUT')
    assert manager.get('/api/reports/store?clinic_id=1').json()['target_receipt_cents']==20000
    for day in ('2026-10-28','2026-10-29','2026-10-30'):
        path='/cash-handoff/1/'+day
        channels=front.get('/api'+path).json()['channels']
        if channels:
            break
    channel=channels[0]
    expected=channel['receipt_cents']-channel['refund_cents']
    payload=dict(channel=channel['channel'],expected_cents=expected,counted_cents=expected+100)
    write(front,path,payload,400)
    write(front,path,{**payload,'note':'测试差额'})
    assert manager.get('/api'+path).json()['history'][0]['counted_cents']==expected+100


def test_referral_reuses_patient_only_after_receiving_store_accepts(env):
    app,_,login,_=env
    source=login('frontdesk')
    destination=login('frontdesk_yuexiu')
    with app.state.db.read() as c:
        patient=c.execute("""SELECT id,patient_no FROM patient WHERE id IN
            (SELECT patient_id FROM patient_clinic WHERE clinic_id=1) AND id NOT IN
            (SELECT patient_id FROM patient_clinic WHERE clinic_id=2) LIMIT 1""").fetchone()
    path=f"/api/patients/{patient['id']}"
    assert destination.get(path).status_code==404
    referral=write(source,'/referrals',dict(patient_no=patient['patient_no'],from_clinic_id=1,
                                          to_clinic_id=2,reason='续诊安排'))
    incoming=destination.get('/api/referrals?clinic_id=2').json()['records'][0]
    assert incoming['patient_no'] is None
    write(destination,f"/referrals/{referral['id']}/resolve",dict(accept=True,resolution='已接收'))
    assert destination.get(path).json()['patient_no']==patient['patient_no']


def test_cross_store_duplicate_requires_explicit_confirmation(env):
    app,_,login,_=env
    with app.state.db.read() as c:
        existing=c.execute("SELECT name,birth_date FROM patient WHERE id=1").fetchone()
    front=login('frontdesk_yuexiu')
    body=dict(clinic_id=2,name=existing["name"],birth_date=existing["birth_date"],
              billing_address="测试地址",phone="13912345678",emergency_name="联系人",
              emergency_phone="13912345679",allergy_reviewed=False,request_key=key())
    response=front.post('/api/patients',json=body)
    assert response.status_code==409
    created=front.post('/api/patients?confirm_distinct=true',json=body)
    assert created.status_code==200
    with app.state.db.read() as c:
        assert c.execute("SELECT 1 FROM audit_log WHERE action='patient.duplicate_reviewed' AND entity_id=?",
                         (str(created.json()["id"]),)).fetchone()


def test_cost_allocation_completeness_and_loss_policy(env):
    app,cfg,login,root=env;finance=login('finance')
    cost={'clinic_id':1,'cost_kind':'SUPPLIES','quarter_start':'2026-10-01','occurred_on':'2026-10-29',
          'source_reference':'TEST-COST-1','amount_cents':100000,'verified':False,
          'allocations':[{'dentist_id':1,'amount_cents':1,'basis':'采购凭据'}]}
    write(finance,'/costs',cost,400)
    cost['allocations'][0]['amount_cents']=100000
    cid=write(finance,'/costs',cost)['id']
    write(finance,'/costs',cost,409)
    write(finance,'/reports/quarter/2026-10-01/confirm',{'acknowledge_complete':True},409)
    write(finance,f'/costs/{cid}',{**cost,'verified':True},method='PUT')
    write(finance,'/reports/quarter/2026-10-01/confirm',{'acknowledge_complete':True})
    report=finance.get('/api/reports/quarter?quarter=2026-10-01').json()
    assert report['complete'] and report['net_profit_cents']==-57000 and report['fund_cents']==0
    write(finance,f'/costs/{cid}',{**cost,'verified':True,'source_reference':'TEST-COST-EDIT'},method='PUT')
    assert not finance.get('/api/reports/quarter?quarter=2026-10-01').json()['complete']


def test_user_disable_access_change_password_and_secret_idempotency(env):
    app,cfg,login,root=env;admin=login('admin');front=login('frontdesk')
    write(admin,'/users/2/enabled',{'enabled':False},method='PATCH')
    assert front.get('/api/bootstrap').status_code==401
    write(admin,'/users/2/enabled',{'enabled':True},method='PATCH')
    assert front.get('/api/bootstrap').status_code==401
    front=login('frontdesk')
    write(admin,'/users/2/access',{'role':'front','dentist_id':None,'clinic_ids':[2]},method='PUT')
    assert front.get('/api/bootstrap').status_code==401
    assert login('frontdesk').get('/api/patients?clinic_id=1').status_code==403
    body={'login_name':'new_account','display_name':'测试账号','password':'StrongPassword2026!',
          'role':'front','dentist_id':None,'clinic_ids':[1],'request_key':key()}
    write(admin,'/users',body)
    assert write(admin,'/users',body)['replayed']
    write(admin,'/users',{**body,'password':'DifferentPassword2026!'},409)
    user=login('new_account','StrongPassword2026!');other=login('new_account','StrongPassword2026!')
    r=user.post('/api/auth/password',json={'old_password':'StrongPassword2026!','new_password':'ChangedPassword2026!'})
    assert r.status_code==200 and other.get('/api/bootstrap').status_code==401
    assert login('new_account','ChangedPassword2026!').get('/api/bootstrap').status_code==200
    with app.state.db.read() as c:
        assert 'StrongPassword2026!' not in str(c.execute('SELECT * FROM command_receipt').fetchall())


def test_legacy_upgrade_keeps_data_and_rebuilds_qualification_dictionary(env):
    app,cfg,login,root=env
    with app.state.db.write() as c:
        c.execute('ALTER TABLE command_receipt DROP COLUMN secret_hash')
        c.execute("UPDATE app_meta SET value='2' WHERE key='schema_version'")
    app.state.db.initialize()
    admin=login('admin')
    write(admin,'/users/7/enabled',{'enabled':False},method='PATCH')
    with app.state.db.read() as c:
        assert c.execute('SELECT count(*) FROM patient').fetchone()[0]==8
        assert c.execute("SELECT value FROM app_meta WHERE key='schema_version'").fetchone()[0]=='6'


def test_production_initialization_and_demo_guard(tmp_path):
    cfg=Settings(db_path=tmp_path/'prod.sqlite',production=True,seed_demo=False,admin_password='InitialProduction2026!')
    db=Database(cfg);db.initialize()
    with db.read() as c:
        assert c.execute('SELECT count(*) FROM patient').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM qualification').fetchone()[0]==2
    db2=Database(Settings(db_path=tmp_path/'demo.sqlite'));db2.initialize()
    with pytest.raises(RuntimeError,match='演示数据库'):
        Database(Settings(db_path=db2.settings.db_path,production=True,seed_demo=False)).initialize()
    with pytest.raises(RuntimeError,match='至少12位'):
        Database(Settings(db_path=tmp_path/'bad.sqlite',production=True,seed_demo=False)).initialize()


def test_backup_restore_is_consistent_and_non_destructive(env,tmp_path):
    app,cfg,login,root=env;login('frontdesk')
    backup,restored=tmp_path/'backup.sqlite',tmp_path/'restore.sqlite'
    result=snapshot(cfg.db_path,backup);assert result['bytes']>0
    with pytest.raises(ValueError,match='拒绝覆盖'):snapshot(cfg.db_path,backup)
    restore(backup,restored)
    with sqlite3.connect(restored) as c:
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not list(c.execute('PRAGMA foreign_key_check'))
        assert c.execute('SELECT count(*) FROM patient').fetchone()[0]==8
        assert c.execute('SELECT count(*) FROM auth_session').fetchone()[0]==0
    with app.state.db.read() as c:assert c.execute('SELECT count(*) FROM auth_session').fetchone()[0]>0
