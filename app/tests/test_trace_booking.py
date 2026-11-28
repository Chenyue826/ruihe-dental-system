from pathlib import Path
import sys
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
root=Path.cwd()
sys.path[:0]=[str(root),str(root/'tests')]
from test_workflows import env,write,appointment,key
from test_portal import patient
from test_portal_changes import submit
from test_chair_scheduling import chair,slot

def test_two_confirms_then_reject_then_release(env):
    app,_,login,_=env
    front=[login('frontdesk'),login('frontdesk')]
    patients=[patient(app,front[0],pid)[0] for pid in (1,3)]
    seat=chair(login('manager'),name='预约验收椅')
    payloads=[{**appointment(),'patient_id':pid,'dentist_id':dent,'chair_id':seat,'request_key':key()}
              for pid,dent in [(1,2),(3,3)]]
    request_ids=[]
    for c,body in zip(patients,payloads):
        res=c.post('/api/portal/requests',json={'clinic_id':1,'preferred_at':body['starts_at'],'need':'复查',
                    'dentist_id':body['dentist_id'],'chair_id':seat,'duration_minutes':30,'request_key':key()})
        assert res.status_code==200,res.text
        request_ids.append(res.json()['id'])
    gate=Barrier(2)
    def confirm(i):
        gate.wait()
        return front[i].post(f'/api/portal-inbox/{request_ids[i]}/confirm',json=payloads[i])
    with ThreadPoolExecutor(max_workers=2) as pool: replies=list(pool.map(confirm,[0,1]))
    codes=[r.status_code for r in replies];assert sorted(codes)==[200,409],codes
    win=codes.index(200);lose=1-win; aid=replies[win].json()['appointment_id']
    def check_db():
        with app.state.db.read() as db:
            rows=db.execute('SELECT state,appointment_id FROM portal_request ORDER BY id').fetchall()
            assert tuple(rows[lose])==('PENDING', None)
            assert tuple(rows[win])==('CONFIRMED',aid)
            assert db.execute('SELECT count(*) FROM appointment WHERE chair_id=?',(seat,)).fetchone()[0]==1
    check_db()
    p=patients[win]
    ch,_=submit(p,aid)
    write(front[win],f'/portal-changes/{ch}/reject',{'reason':'核对后保留预约'})
    assert p.get('/api/portal/changes').json()[0]['state']=='REJECTED'
    assert not slot(front[win],payloads[win])['available']
    ch,_=submit(p,aid)
    write(front[win],f'/portal-changes/{ch}/cancel',{'reason':'同意取消'})
    assert p.get('/api/portal/changes').json()[0]['state']=='DONE'
    assert slot(front[lose],payloads[lose])['available']
    retry=front[lose].post(f'/api/portal-inbox/{request_ids[lose]}/confirm',json=payloads[lose])
    assert retry.status_code==200,retry.text
    with app.state.db.read() as db:
        assert db.execute('SELECT count(*) FROM appointment_event WHERE appointment_id=?',(aid,)).fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM appointment WHERE chair_id=? AND booking_state='CONFIRMED'",(seat,)).fetchone()[0]==1
    print('same chair: confirmed=1 pending=1; rejection held; approval released; pending request subsequently confirmed')
    for c in patients:c.close()

