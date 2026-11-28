from fastapi.testclient import TestClient
import pytest
from adc_app.app import create_app
from adc_app.db import Settings

PASSWORD='IsolatedPublicDemo2026!'

def test_secure_demo_cookies_and_default_password_rejected(tmp_path):
    cfg=Settings(db_path=tmp_path/'new.sqlite',secure=True,demo_password=PASSWORD)
    with TestClient(create_app(cfg),base_url='https://testserver') as c:
        assert c.post('/api/auth/login',json={'username':'frontdesk','password':'AdcDemo2026!'}).status_code==401
        r=c.post('/api/auth/login',json={'username':'frontdesk','password':PASSWORD})
        assert r.status_code==200
        cookie=r.headers['set-cookie'].lower()
        assert 'secure' in cookie and 'httponly' in cookie and 'samesite=strict' in cookie
        assert c.get('/api/bootstrap').status_code==200
        assert c.get('/api/openapi.json').status_code==404

def test_public_mode_refuses_default_database_without_changing_password(tmp_path):
    path=tmp_path/'local.sqlite'
    with TestClient(create_app(Settings(db_path=path))):pass
    with pytest.raises(RuntimeError,match='默认演示密码'):
        with TestClient(create_app(Settings(db_path=path,secure=True,demo_password=PASSWORD))):pass
    with TestClient(create_app(Settings(db_path=path))) as c:
        assert c.post('/api/auth/login',json={'username':'frontdesk','password':'AdcDemo2026!'}).status_code==200

def test_public_mode_requires_secret(tmp_path):
    with pytest.raises(RuntimeError,match='至少16位'):
        with TestClient(create_app(Settings(db_path=tmp_path/'bad.sqlite',secure=True))):pass

def test_chunked_body_limit_without_content_length(tmp_path):
    with TestClient(create_app(Settings(db_path=tmp_path/'test.sqlite'))) as c:
        r=c.post('/api/auth/login',content=(b'x'*100000 for _ in range(22)))
        assert r.status_code==413
        assert c.get('/api/health').status_code==200


def test_course_login_stays_in_a_read_only_sample_database(tmp_path):
    app=create_app(Settings(db_path=tmp_path/'primary.sqlite',secure=True,demo_password=PASSWORD))
    with TestClient(app,base_url='https://testserver') as c:
        with app.state.db.write() as primary:
            primary.execute("UPDATE patient SET name='primary-only-patient' WHERE id=1")
        credentials={'username':'demo','password':'123456'}
        assert c.post('/api/auth/login',json=credentials).status_code==401
        assert c.get('/api/bootstrap').status_code==401
        front=c.get('/demo/api/bootstrap').json()
        assert front['demo_seed'] and front['user']['role']=='front'
        role_pages = {
            'front': '/patients?clinic_id=1',
            'dentist': '/visits?clinic_id=1',
            'finance': '/billing?clinic_id=1',
            'manager': '/reports/store?clinic_id=1',
            'executive': '/reports/group',
            'admin': '/users',
        }
        assert [role['id'] for role in front['course_roles']] == list(role_pages)
        for role, page in role_pages.items():
            headers = {'X-Course-Role': role}
            assert c.get('/demo/api/bootstrap', headers=headers).json()['user']['role'] == role
            assert c.get('/demo/api'+page, headers=headers).status_code == 200
        assert c.get('/demo/api/bootstrap',headers={'X-Course-Role':'unknown'}).json()['user']['role']=='front'
        assert c.get('/demo/api/users').status_code == 403
        assert c.get('/api/users', headers={'X-Course-Role':'admin'}).status_code == 401
        assert c.post('/demo/api/users', headers={'X-Course-Role':'admin'}, json={}).status_code == 403
        assert c.post('/demo/api/appointments/5/arrive',json={}).status_code==403
        patients=c.get('/demo/api/patients?clinic_id=1').json()['items']
        assert any(p['id']==1 and p['name']!='primary-only-patient' for p in patients)
        assert c.get('/api/bootstrap',headers={'X-Course-Role':'dentist'}).status_code==401


def test_public_password_policy_all_mutations_and_restart(tmp_path):
    from uuid import uuid4
    from adc_app.security import hash_password
    cfg=Settings(db_path=tmp_path/'policy.sqlite',secure=True,demo_password=PASSWORD)
    app=create_app(cfg)
    with TestClient(app,base_url='https://testserver') as c:
        response=c.post('/api/auth/login',json={'username':'frontdesk','password':PASSWORD})
        c.headers['X-CSRF-Token']=response.json()['csrf_token']
        assert c.post('/api/auth/password',json={'old_password':PASSWORD,'new_password':'AdcDemo2026!'}).status_code==400
        assert c.get('/api/bootstrap').status_code==200
        response=c.post('/api/auth/login',json={'username':'admin','password':PASSWORD})
        c.headers['X-CSRF-Token']=response.json()['csrf_token']
        def body(**kw):return {'request_key':str(uuid4()),**kw}
        assert c.post('/api/users/2/reset-password',json=body(password='AdcDemo2026!',reason='test reset')).status_code==400
        assert c.post('/api/users',json=body(password='AdcDemo2026!',**{'login_name': 'public_test', 'display_name': '测试', 'role': 'front', 'clinic_ids': [1]})).status_code==400
        with app.state.db.write() as db:
            db.execute('UPDATE operator_account SET enabled=0 WHERE id=2')
            db.execute('UPDATE auth_profile SET password_hash=? WHERE account_id=?',(hash_password('AdcDemo2026!'),2))
        assert c.request('PATCH','/api/users/2/enabled',json=body(enabled=True)).status_code==400
        assert c.post('/api/users/2/reset-password',json=body(password='NewAccountSecret2026!',reason='replace old secret')).status_code==200
        assert c.request('PATCH','/api/users/2/enabled',json=body(enabled=True)).status_code==200
    with TestClient(create_app(cfg),base_url='https://testserver') as c:
        assert c.get('/api/health').status_code==200
