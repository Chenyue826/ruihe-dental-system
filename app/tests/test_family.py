from test_workflows import env,write,key
from test_portal import patient

def test_family_consent_revocation_account_owner_and_isolation(env):
    app,cfg,login,root=env;front=login('frontdesk');a,_=patient(app,front,1);b,_=patient(app,front,2)
    # Family fixture age is intentionally explicit, independent of original demo seeds.
    with app.state.db.write() as c:c.execute("UPDATE patient SET birth_date='1990-01-01' WHERE id IN (1,2)")
    a.headers['X-Patient-ID']='2';assert a.get('/api/portal/overview').status_code==403
    a.headers.pop('X-Patient-ID')
    code=b.post('/api/portal/family/invite').json()['code']
    assert a.post('/api/portal/family/accept',json={'code':code}).status_code==200
    assert a.post('/api/portal/family/accept',json={'code':code}).status_code==409
    family=a.get('/api/portal/family').json();assert len(family['members'])==2
    gid=family['members'][1]['grant_id']
    a.headers['X-Patient-ID']='2'
    me=a.get('/api/portal/me').json();assert me['patient']['id']==2 and me['owner_id']==1 and not me['can_manage_account']
    # Password changes while switched can only alter the authenticated account owner.
    r=a.post('/api/portal/account',json={'username':'family-owner','password':'FamilyPassword2026!'})
    assert r.status_code==200,r.text
    a.headers['Authorization']='Bearer '+r.json()['token']
    with app.state.db.read() as c:
        assert c.execute("SELECT patient_id FROM portal_account WHERE username='family-owner'").fetchone()[0]==1
    assert a.get('/api/portal/overview').status_code==200
    assert b.post(f'/api/portal/family/{gid}/revoke').status_code==200
    assert a.get('/api/portal/overview').status_code==403
    # Owner routes remain usable even after active member's permission was revoked.
    assert a.get('/api/portal/family').status_code==200
    assert a.post('/api/portal/logout').status_code==200
    a.close();b.close()

def test_verified_guardian_requires_adult_account_and_minor(env):
    app,cfg,login,root=env;front=login('frontdesk');a,_=patient(app,front,1)
    with app.state.db.write() as c:
        c.execute("UPDATE patient SET birth_date='1990-01-01' WHERE id=1")
        c.execute("UPDATE patient SET birth_date='2018-01-01' WHERE id=2")
        numbers={r['id']:r['patient_no'] for r in c.execute('SELECT id,patient_no FROM patient WHERE id IN (1,2)')}
    body={'caregiver_no':numbers[1],'child_no':numbers[2],'clinic_id':1,'evidence':'已当面核验监护关系'}
    write(front,'/family/guardian',body,400)
    assert a.post('/api/portal/account',json={'username':'guardian-one','password':'FamilyPassword2026!'}).status_code==200
    write(login('manager'),'/family/guardian',body,403)
    write(front,'/family/guardian',body)
    write(front,'/family/guardian',body,409)
    child,_=patient(app,front,2)
    assert child.post('/api/portal/family/invite').status_code==403
    child.close();a.close()
