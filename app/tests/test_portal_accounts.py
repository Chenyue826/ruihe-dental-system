from test_workflows import env,write
from test_portal import patient
from fastapi.testclient import TestClient

PASSWORD='Patient-private-2026!'
def configure(p,username='patient_one',password=PASSWORD):
    r=p.post('/api/portal/account',json={'username':username,'password':password})
    assert r.status_code==200,r.text
    return r.json()['token']

def test_account_login_and_single_use_verified_setup(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front)
    old=p.headers['Authorization'];token=configure(p)
    assert p.get('/api/portal/me').status_code==401
    p.headers['Authorization']='Bearer '+token
    me=p.get('/api/portal/me').json();assert me['account']['username']=='patient_one'
    assert not me['can_manage_account']
    assert p.post('/api/portal/account',json={'username':'changed','password':PASSWORD}).status_code==403
    q=TestClient(app);r=q.post('/api/portal/login',json={'username':'PATIENT_ONE','password':PASSWORD})
    assert r.status_code==200,r.text
    q.headers['Authorization']='Bearer '+r.json()['token']
    assert q.get('/api/portal/me').json()['patient']['id']==1
    assert q.get('/api/patients/1').status_code==401
    with app.state.db.read() as c:
        row=c.execute('SELECT password_hash FROM portal_account').fetchone()
        assert row[0].startswith('scrypt$') and PASSWORD not in row[0]
        assert not c.execute('SELECT 1 FROM audit_log WHERE detail_json LIKE ?',('%'+PASSWORD+'%',)).fetchone()
    p.close();q.close()

def test_recovery_revokes_sessions_and_does_not_take_other_username(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front);token=configure(p)
    other,_=patient(app,front,2)
    r=other.post('/api/portal/account',json={'username':'patient_one','password':PASSWORD});assert r.status_code==409
    with app.state.db.write() as c:c.execute('UPDATE portal_session SET verified_until=0 WHERE patient_id=2')
    assert other.post('/api/portal/account',json={'username':'patient_two','password':PASSWORD}).status_code==403
    recovery,_=patient(app,front)
    configure(recovery,password='Updated-private-2026!')
    p.headers['Authorization']='Bearer '+token
    assert p.get('/api/portal/me').status_code==401
    assert root.post('/api/portal/login',json={'username':'patient_one','password':PASSWORD}).status_code==401
    assert root.post('/api/portal/login',json={'username':'patient_one','password':'Updated-private-2026!'}).status_code==200
    p.close();other.close();recovery.close()

def test_failed_login_counts_commit_and_lockout(env):
    app,cfg,login,root=env;p,_=patient(app,login('frontdesk'));configure(p)
    for i in range(6):assert root.post('/api/portal/login',json={'username':'patient_one','password':'incorrect'}).status_code==401
    assert root.post('/api/portal/login',json={'username':'patient_one','password':PASSWORD}).status_code==429
    with app.state.db.write() as c:c.execute('UPDATE login_attempt SET attempt_at=0')
    assert root.post('/api/portal/login',json={'username':'patient_one','password':PASSWORD}).status_code==200
    p.close()
