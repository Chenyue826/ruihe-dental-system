from test_workflows import env,write,key,appointment
from test_portal import patient
from adc_app.chairs import check_slot

def test_public_store_scope_revision_and_visibility(env):
    app,cfg,login,root=env
    assert root.get('/api/portal/stores').json()==[]
    body=dict(address='课程门店一示例地址',phone='020-12345678',hours='09:00–18:00',latitude=23.12,longitude=113.27,published=True,revision=0)
    write(login('frontdesk'),'/clinic-public/1',body,403,method='PUT')
    manager=login('manager')
    write(manager,'/clinic-public/1',body,method='PUT')
    stores=root.get('/api/portal/stores').json()
    assert len(stores)==1 and stores[0]['address']==body['address'] and 'revision' not in stores[0]
    write(manager,'/clinic-public/1',body,409,method='PUT')
    write(manager,'/clinic-public/1',{**body,'revision':1,'published':False},method='PUT')
    assert root.get('/api/portal/stores').json()==[]

def test_availability_matches_chair_validation_and_rechecks_on_submit(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front)
    url='/api/portal/availability?clinic_id=1&day=2026-10-31&duration_minutes=30'
    r=p.get(url);assert r.status_code==200,r.text
    slots=r.json()['slots'];assert slots
    with app.state.db.read() as c:
        for s in slots:
            room=c.execute('SELECT operatory_id FROM dental_chair WHERE id=?',(s['chair_id'],)).fetchone()[0]
            check_slot(c,clinic_id=1,patient_id=1,dentist_id=s['dentist_id'],operatory_id=room,chair_id=s['chair_id'],starts_at=s['starts_at'],duration_minutes=s['duration_minutes'])
    assert p.get(url.replace('clinic_id=1','clinic_id=2')).status_code==403
    assert p.get(url.replace('duration_minutes=30','duration_minutes=31')).status_code==422
    s=slots[0];body={'clinic_id':1,'preferred_at':s['starts_at'],'need':'检查','request_key':key(),**{k:s[k] for k in ('dentist_id','chair_id','duration_minutes')}}
    r=p.post('/api/portal/requests',json=body);assert r.status_code==200,r.text
    assert p.post('/api/portal/requests',json=body).json()==r.json()
    with app.state.db.read() as c:room=c.execute('SELECT operatory_id FROM dental_chair WHERE id=?',(s['chair_id'],)).fetchone()[0]
    write(front,'/appointments',{**appointment(),'starts_at':s['starts_at'],'dentist_id':s['dentist_id'],'operatory_id':room,'chair_id':s['chair_id']})
    assert p.post('/api/portal/requests',json={**body,'request_key':key()}).status_code==409
    assert s not in p.get(url).json()['slots']
    p.close()

def test_service_reply_history_message_versions_and_isolation(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front);other,_=patient(app,front,2)
    body={'clinic_id':1,'kind':'FEEDBACK','body':'希望协助调整复查时间','request_key':key()}
    r=p.post('/api/portal/tickets',json=body);assert r.status_code==200,r.text
    tid=r.json()['id'];assert p.post('/api/portal/tickets',json=body).json()==r.json()
    assert p.post('/api/portal/tickets',json={**body,'body':'不同内容'}).status_code==409
    assert other.get('/api/portal/tickets').json()==[]
    assert login('frontdesk_yuexiu').get('/api/patient-services?clinic_id=1').status_code==403
    write(front,f'/patient-services/{tid}/reply',{'reply':'正在安排','state':'OPEN','revision':1})
    m=p.get('/api/portal/messages').json()[0];assert m['read'] is False
    assert other.post('/api/portal/messages/read',json={'key':m['key'],'version':m['version']}).status_code==404
    assert p.post('/api/portal/messages/read',json={'key':m['key'],'version':m['version']}).status_code==200
    assert p.get('/api/portal/messages').json()[0]['read'] is True
    write(front,f'/patient-services/{tid}/reply',{'reply':'请按新的确认结果到店','revision':2})
    assert p.post('/api/portal/messages/read',json={'key':m['key'],'version':m['version']}).status_code==409
    assert not p.get('/api/portal/messages').json()[0]['read']
    assert len(p.get('/api/portal/tickets').json()[0]['replies'])==2
    write(front,f'/patient-services/{tid}/reply',{'reply':'旧页面提交','revision':1},409)
    p.close();other.close()

def test_bill_details_only_owner_no_payment_evidence(env):
    app,cfg,login,root=env;front=login('frontdesk')
    with app.state.db.read() as c:
        invoices=list(c.execute('SELECT i.id,v.patient_id FROM invoice i JOIN visit v ON v.id=i.visit_id JOIN v_invoice_balance b ON b.invoice_id=i.id'))
    assert invoices
    for bid,pid in invoices:
        owner,_=patient(app,front,pid);other,_=patient(app,front,2 if pid==1 else 1)
        r=owner.get(f'/api/portal/bills/{bid}');assert r.status_code==200,r.text
        b=r.json();assert sum(l['subtotal_cents'] for l in b['lines'])==b['total_cents']
        assert all('evidence_no' not in x for x in b['payments'])
        assert other.get(f'/api/portal/bills/{bid}').status_code==404
        owner.close();other.close()
