from test_workflows import env, write, appointment, key
from fastapi.testclient import TestClient

def patient(app,front,pid=1):
    invite=write(front,f'/portal/invites/{pid}')['code']
    client=TestClient(app)
    r=client.post('/api/portal/session',json={'code':invite});assert r.status_code==200,r.text
    client.headers['Authorization']='Bearer '+r.json()['token']
    return client,invite

def test_patient_to_staff_confirmation_and_isolation(env):
    app,cfg,login,root=env;front=login('frontdesk')
    p,code=patient(app,front)
    assert root.post('/api/portal/session',json={'code':code}).status_code==401
    assert p.get('/api/portal/me').json()['patient']['id']==1
    assert p.get('/api/patients/1').status_code==401
    body={'clinic_id':1,'preferred_at':'2026-10-31T15:00:00','need':'复查','request_key':key()}
    r=p.post('/api/portal/requests',json=body);assert r.status_code==200,r.text
    rid=r.json()['id']
    assert p.post('/api/portal/requests',json=body).json()['id']==rid
    assert p.post('/api/portal/requests',json={**body,'need':'不同内容'}).status_code==409
    other,_=patient(app,front,2)
    assert not other.get('/api/portal/requests').json()
    assert other.post(f'/api/portal/requests/{rid}/cancel').status_code==404
    assert front.get('/api/portal-inbox?clinic_id=1').json()[0]['id']==rid
    assert login('frontdesk_yuexiu').get('/api/portal-inbox?clinic_id=1').status_code==403
    write(front,f'/portal-inbox/{rid}/confirm',{**appointment(),'patient_id':2},409)
    write(front,f'/portal-inbox/{rid}/confirm',appointment())
    assert p.get('/api/portal/requests').json()[0]['confirmed_at']=='2026-10-31 15:00:00'
    assert p.post(f'/api/portal/requests/{rid}/cancel').status_code==409
    assert p.post('/api/portal/logout').status_code==200
    assert p.get('/api/portal/me').status_code==401
    p.close();other.close()

def test_expiry_reissue_and_cancel_decline(env):
    app,cfg,login,root=env;front=login('frontdesk')
    write(login('dentist_lin'),'/portal/invites/1',status=403)
    old=write(front,'/portal/invites/1')['code'];p,_=patient(app,front)
    assert root.post('/api/portal/session',json={'code':old}).status_code==401
    with app.state.db.write() as c:c.execute('UPDATE portal_invite SET expires_at=0')
    assert p.post('/api/portal/requests',json={'clinic_id':2,'preferred_at':'2026-10-31T15:00:00','need':'跨店','request_key':key()}).status_code==403
    def book():
        r=p.post('/api/portal/requests',json={'clinic_id':1,'preferred_at':'2026-10-31T15:00:00','need':'检查','request_key':key()});assert r.status_code==200,r.text
        return r.json()['id']
    rid=book();assert p.post(f'/api/portal/requests/{rid}/cancel').status_code==200
    write(front,f'/portal-inbox/{rid}/confirm',appointment(),409)
    rid=book();write(front,f'/portal-inbox/{rid}/decline',{'reason':'该日停诊，请电话联系'})
    assert p.get('/api/portal/requests').json()[0]['note']=='该日停诊，请电话联系'
    with app.state.db.write() as c:c.execute('UPDATE portal_session SET expires_at=0')
    assert p.get('/api/portal/me').status_code==401
    p.close()

def test_resource_conflict_rolls_back_request_confirmation(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front)
    r=p.post('/api/portal/requests',json={'clinic_id':1,'preferred_at':'2026-10-31T15:00:00','need':'检查','request_key':key()})
    rid=r.json()['id']
    write(front,'/appointments',appointment())
    result=front.post(f'/api/portal-inbox/{rid}/confirm',json={**appointment(),'request_key':key()})
    assert result.status_code in (400,409),result.text
    assert p.get('/api/portal/requests').json()[0]['state']=='PENDING'
    p.close()
