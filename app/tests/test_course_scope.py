"""Additional checks against the course system's isolated SQLite fixture."""
from pathlib import Path
from datetime import datetime
import sys
project = Path.cwd()
sys.path.insert(0, str(project))
sys.path.insert(0, str(project / 'tests'))
from test_workflows import env, write, appointment

def test_close_shift_after_rebooking_or_cancelling_both_patients(env):
    app, _, login, _ = env
    manager, front = login('manager'), login('frontdesk')
    shift = dict(dentist_id=2, clinic_id=1, starts_at='2027-01-08T14:00:00', ends_at='2027-01-08T17:00:00')
    original = write(manager, '/schedules', shift)['id']
    replacement = write(manager, '/schedules', {**shift, 'starts_at':'2027-01-09T14:00:00','ends_at':'2027-01-09T17:00:00'})['id']
    first = {**appointment(), 'starts_at':'2027-01-08T14:00:00'}
    second = {**appointment(), 'patient_id':3, 'starts_at':'2027-01-08T15:00:00'}
    a = write(front, '/appointments', first)['id']
    b = write(front, '/appointments', second)['id']
    def active():
        with app.state.db.read() as c:
            return c.execute('SELECT active FROM dentist_schedule WHERE id=?',(original,)).fetchone()[0]
    assert manager.post('/api/schedules/%s/deactivate'%original,json={'request_key':'test-shift-stop-0001'}).status_code >= 400
    assert active()==1
    moved=write(front, f'/appointments/{a}/reschedule', {**first,'starts_at':'2027-01-09T14:00:00','reason':'门诊停诊','initiator':'CLINIC'})['id']
    assert manager.post('/api/schedules/%s/deactivate'%original,json={'request_key':'test-shift-stop-0002'}).status_code >= 400
    assert active()==1
    write(front, f'/appointments/{b}/cancel', {'reason':'门诊停诊','initiator':'CLINIC'})
    write(manager, f'/schedules/{original}/deactivate')
    assert active()==0
    with app.state.db.read() as c:
        assert c.execute('SELECT schedule_id,booking_state FROM appointment WHERE id=?',(moved,)).fetchone()['schedule_id']==replacement
        assert c.execute('SELECT COUNT(*) FROM appointment WHERE schedule_id=? AND booking_state="CONFIRMED"',(original,)).fetchone()[0]==0
        assert c.execute('SELECT replacement_id FROM appointment_event WHERE appointment_id=?',(a,)).fetchone()[0]==moved

def test_head_office_catalog_and_qualification_history(env):
    app, _, login, _ = env
    executive = login('executive')
    data = dict(treatment_code='COURSE26',name='示例项目',category='课程',unit_name='次',duration_minutes=30,unit_price_cents=2000)
    tid = write(executive,'/catalog',data)['id']
    write(executive, f'/catalog/{tid}',{**data,'unit_price_cents':2500,'reason':'课程调整'},method='PUT')
    prices=executive.get(f'/api/catalog/{tid}/prices').json()
    assert [r['unit_price_cents'] for r in prices[:2]]==[2500,2000]
    with app.state.db.read() as c:
        old=c.execute('SELECT id FROM dentist_qualification WHERE dentist_id=2 AND qualification_id=1 ORDER BY id DESC LIMIT 1').fetchone()[0]
    updated=write(executive,'/dentists/2/qualifications',{'qualification_id':1,'proof_reference':'课程凭据','reason':'复核'})['id']
    with app.state.db.read() as c:
        assert c.execute('SELECT supersedes_id FROM dentist_qualification WHERE id=?',(updated,)).fetchone()[0]==old

