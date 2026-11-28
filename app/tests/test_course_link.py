from datetime import date, timedelta
from uuid import uuid4
from fastapi.testclient import TestClient
from adc_app.app import create_app
from adc_app.db import Settings


def test_course_phone_request_reaches_web_front_desk(tmp_path):
    app = create_app(Settings(db_path=tmp_path/'primary.sqlite', secure=True,
                              demo_password='PrimaryTestPublic2045!'))
    with TestClient(app, base_url='https://testserver') as staff, TestClient(app, base_url='https://testserver') as phone:
        credentials = {'username': 'demo', 'password': '123456'}
        assert phone.post('/api/portal/login', json=credentials).status_code == 401
        assert phone.post('/demo/api/portal/session', json={'code': 'x'*40}).status_code == 403
        authorized = phone.post('/demo/api/portal/login', json=credentials)
        assert authorized.status_code == 200, authorized.text
        phone.headers['Authorization'] = 'Bearer '+authorized.json()['token']
        profile = phone.get('/demo/api/portal/me').json()
        overview = phone.get('/demo/api/portal/overview').json()
        assert overview['records'] and overview['bills']
        tomorrow = date.fromisoformat(staff.get('/demo/api/clock').json()['now'][:10]) + timedelta(days=1)
        clinic = profile['clinics'][0]['id']
        slots = phone.get('/demo/api/portal/availability', params={'clinic_id': clinic, 'day': tomorrow}).json()['slots']
        slot = slots[0]
        booking = {'clinic_id': clinic, 'preferred_at': slot['starts_at'], 'dentist_id': slot['dentist_id'],
                   'chair_id': slot['chair_id'], 'duration_minutes': slot['duration_minutes'],
                   'need': '常规检查演示', 'request_key': str(uuid4())}
        assert phone.post('/demo/api/portal/requests', json={**booking, 'need':'private remark'}).status_code == 400
        created = phone.post('/demo/api/portal/requests', json=booking)
        assert created.status_code == 200, created.text
        assert phone.post('/demo/api/portal/requests', json=booking).json() == created.json()
        request_id = created.json()['id']
        target = f'/demo/api/portal-inbox/{request_id}/confirm'
        assert staff.post(target, json={}).status_code == 401
        logged_in = staff.post('/demo/api/course/staff-login', json=credentials)
        assert logged_in.status_code == 200, logged_in.text
        assert 'adc_course_session=' in logged_in.headers['set-cookie']
        assert staff.get('/api/bootstrap').status_code == 401
        meta = staff.get('/demo/api/bootstrap').json()
        assert staff.get('/demo/api/portal-inbox', params={'clinic_id': clinic}).json()[0]['id'] == request_id
        chair = next(chair for chair in meta['chairs'] if chair['id'] == slot['chair_id'])
        payload = {'clinic_id': clinic, 'patient_id': profile['patient']['id'], 'starts_at': slot['starts_at'],
                   'chair_id': slot['chair_id'], 'dentist_id': slot['dentist_id'], 'operatory_id': chair['operatory_id'],
                   'duration_minutes': slot['duration_minutes'], 'chief_complaint': booking['need'],
                   'special_need': '', 'request_key': str(uuid4())}
        assert staff.post(target, json=payload).status_code == 403
        csrf = {'X-CSRF-Token': meta['csrf_token']}
        assert staff.post(target, headers={**csrf, 'X-Course-Role':'admin'}, json=payload).status_code == 403
        confirmed = staff.post(target, headers=csrf, json=payload)
        assert confirmed.status_code == 200, confirmed.text
        assert staff.post(target, headers=csrf, json=payload).json() == {**confirmed.json(), 'replayed': True}
        request = phone.get('/demo/api/portal/requests').json()[0]
        assert (request['id'], request['state'], request['booking_state']) == (request_id, 'CONFIRMED', 'CONFIRMED')
        with app.state.db.read() as db:
            assert db.execute("SELECT count(*) FROM portal_request").fetchone()[0] == 0
        assert staff.post('/demo/api/auth/logout', headers=csrf).status_code == 200
        assert staff.post(target, headers=csrf, json=payload).status_code == 401
