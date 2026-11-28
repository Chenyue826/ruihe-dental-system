"""Chair workflow integration tests, always on isolated databases."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import pytest
from test_workflows import env, write, appointment, key


def chair(manager, room=2, name='新增牙椅', cleanup=10):
    return write(manager,'/chairs',dict(operatory_id=room,name=name,cleanup_minutes=cleanup))['id']


def slot(front, body, **changes):
    q={**body,**changes};q.pop('request_key',None);q.pop('chief_complaint',None)
    r=front.get('/api/appointments/availability',params=q)
    assert r.status_code==200,r.text
    return r.json()


def test_separate_chairs_in_same_room_and_explicit_choice(env):
    app,cfg,login,_=env;front=login('frontdesk');manager=login('manager')
    other=chair(manager,room=1,cleanup=0)
    a={**appointment(),'operatory_id':1,'chair_id':1}
    write(front,'/appointments',a)
    # Different doctors/patients can share a room only on separate chairs.
    b={**a,'dentist_id':3,'patient_id':3,'chair_id':other}
    write(front,'/appointments',b)
    write(front,'/appointments',{**b,'patient_id':4,'chair_id':1},409)
    write(front,'/appointments',{**appointment(),'operatory_id':1},409)
    write(front,'/appointments',{**appointment(),'chair_id':other},409)
    with app.state.db.read() as c:
        assert c.execute('SELECT count(*) FROM appointment WHERE chair_id IS NULL').fetchone()[0]==0
    app.state.db.initialize()  # Idempotent restart migration keeps additional chairs.
    assert any(h['id']==other for h in front.get('/api/bootstrap').json()['chairs'])


def test_cleanup_boundaries_and_setting_change_guard(env):
    _,_,login,_=env;front=login('frontdesk');manager=login('manager')
    h=chair(manager)
    a={**appointment(),'chair_id':h}
    write(front,'/appointments',a)
    b={**a,'patient_id':3,'dentist_id':3,'starts_at':'2026-10-31T15:30:00'}
    assert '消毒' in slot(front,b)['reason']
    write(front,'/appointments',b,409)
    b['starts_at']='2026-10-31T15:40:00'
    assert slot(front,b)['available']
    write(front,'/appointments',b)
    # A new booking before the existing one must also reserve its cleanup.
    before={**a,'patient_id':4,'dentist_id':3,'starts_at':'2026-10-31T14:25:00'}
    write(front,'/appointments',before,409)
    write(manager,f'/chairs/{h}',dict(operatory_id=2,name='新增牙椅',active=True,cleanup_minutes=15),409,'PUT')


def test_blocks_authorization_release_and_overlap(env):
    _,_,login,_=env;front=login('frontdesk');manager=login('manager')
    h=chair(manager)
    body=dict(starts_at='2026-10-31T15:00:00',ends_at='2026-10-31T16:00:00',reason='设备维修')
    write(front,f'/chairs/{h}/blocks',body,403)
    write(manager,'/chairs/4/blocks',body,403)
    bid=write(manager,f'/chairs/{h}/blocks',body)['id']
    write(manager,f'/chairs/{h}/blocks',body,409)
    a={**appointment(),'chair_id':h}
    assert '设备维修' in slot(front,a)['reason']
    write(front,'/appointments',a,409)
    write(manager,f'/chair-blocks/{bid}/release',{'reason':'维修完成并检查通过'})
    assert slot(front,a)['available']
    write(front,'/appointments',a)
    write(manager,f'/chairs/{h}/blocks',body,409)
    write(manager,f'/chairs/{h}',dict(operatory_id=2,name='新增牙椅',active=False,cleanup_minutes=10),409,'PUT')
    saved=front.get('/api/chair-blocks',params={'clinic_id':1,'day':'2026-10-31'}).json()[0]
    assert saved['released_at'] and saved['release_reason']=='维修完成并检查通过'


def test_cancel_releases_chair_and_failed_move_preserves_original(env):
    app,_,login,_=env;front=login('frontdesk');manager=login('manager')
    h=chair(manager)
    a={**appointment(),'chair_id':h}
    aid=write(front,'/appointments',a)['id']
    assert slot(front,a,exclude_id=aid)['available']
    write(manager,f'/chairs/{h}/blocks',dict(starts_at='2026-10-31T16:00:00',ends_at='2026-10-31T17:00:00',reason='消毒维护'))
    write(front,f'/appointments/{aid}/reschedule',{**a,'starts_at':'2026-10-31T16:00:00','reason':'患者改约'},409)
    with app.state.db.read() as c:
        assert c.execute('SELECT booking_state FROM appointment WHERE id=?',(aid,)).fetchone()[0]=='CONFIRMED'
        assert not c.execute('SELECT 1 FROM appointment_event WHERE appointment_id=?',(aid,)).fetchone()
    write(front,f'/appointments/{aid}/cancel',{'reason':'患者取消'})
    assert slot(front,a)['available']
    write(front,'/appointments',a)


def test_concurrent_chair_reservation_and_precheck_is_not_lock(env):
    _,_,login,_=env;manager=login('manager');h=chair(manager)
    a,b=login('frontdesk'),login('frontdesk')
    x={**appointment(),'chair_id':h};y={**x,'patient_id':3,'dentist_id':3}
    assert slot(a,x)['available'] and slot(b,y)['available']
    def book(pair):
        client,body=pair
        return client.post('/api/appointments',json={**body,'request_key':key()}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(book,[(a,x),(b,y)]))==[200,409]


def test_inactive_chair_and_cross_store_doctor_schedule(env):
    _,_,login,_=env;front=login('frontdesk');manager=login('manager')
    h=chair(manager)
    write(manager,f'/chairs/{h}',dict(operatory_id=2,name='新增牙椅',active=False,cleanup_minutes=10),method='PUT')
    assert not slot(front,{**appointment(),'chair_id':h})['available']
    write(front,'/appointments',{**appointment(),'chair_id':h},409)
    result=slot(front,{**appointment(),'dentist_id':1,'chair_id':2})
    assert not result['available'] and '出诊' in result['reason']


def test_database_rejects_direct_chair_collision_and_legacy_upgrade(env):
    app,_,login,_=env;front=login('frontdesk');manager=login('manager')
    h=chair(manager)
    a={**appointment(),'chair_id':h}
    aid=write(front,'/appointments',a)['id']
    with pytest.raises(sqlite3.IntegrityError,match='dental chair'):
        with app.state.db.write() as c:
            c.execute("""INSERT INTO appointment(appointment_no,patient_id,schedule_id,starts_at,ends_at,
                chief_complaint,request_key,operator_id,created_at,operatory_id,chair_id)
                SELECT ?,3,s.id,?,?,?,?,2,?,2,? FROM dentist_schedule s
                WHERE s.dentist_id=3 AND s.clinic_id=1 AND s.starts_at='2026-10-31 14:00:00'""",
                (key(),'2026-10-31 15:00:00','2026-10-31 15:30:00','直接插入冲突',key(),'2026-10-30 15:00:00',h))
    # Reconstruct the pre-chair schema in the isolated fixture, then upgrade it.
    with app.state.db.write() as c:
        original=c.execute('SELECT count(*) FROM appointment').fetchone()[0]
        for name in ('appointment_chair_insert','appointment_chair_update'):
            c.execute('DROP TRIGGER '+name)
        c.execute('DROP INDEX ix_appointment_chair')
        c.execute('ALTER TABLE appointment DROP COLUMN chair_id')
        c.execute('DROP TABLE chair_block')
        c.execute('DROP TABLE dental_chair')
        c.execute("UPDATE app_meta SET value='5' WHERE key='schema_version'")
    app.state.db.initialize()
    with app.state.db.read() as c:
        assert c.execute('SELECT count(*) FROM appointment').fetchone()[0]==original
        assert c.execute('SELECT chair_id FROM appointment WHERE id=?',(aid,)).fetchone()[0]
        assert not list(c.execute('PRAGMA foreign_key_check'))
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
