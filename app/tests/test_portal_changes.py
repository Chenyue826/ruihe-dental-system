from test_workflows import env,write,appointment,key
from test_portal import patient

def submit(p,aid,kind='CANCEL',preferred=None):
    body={'appointment_id':aid,'kind':kind,'reason':'患者另有安排','request_key':key()}
    if preferred:body['preferred_at']=preferred
    r=p.post('/api/portal/changes',json=body)
    assert r.status_code==200,r.text
    return r.json()['id'],body

def state(app,aid):
    with app.state.db.read() as c:return c.execute('SELECT booking_state FROM appointment WHERE id=?',(aid,)).fetchone()[0]

def test_cancellation_scope_replay_and_patient_result(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front);other,_=patient(app,front,2)
    aid=write(front,'/appointments',appointment())['id'];rid,body=submit(p,aid)
    assert state(app,aid)=='CONFIRMED'
    assert p.post('/api/portal/changes',json=body).json()['id']==rid
    assert p.post('/api/portal/changes',json={**body,'reason':'不同','request_key':key()}).status_code==409
    assert other.get('/api/portal/changes').json()==[]
    assert other.post(f'/api/portal/changes/{rid}/withdraw').status_code==404
    assert login('frontdesk_yuexiu').get('/api/portal-changes?clinic_id=1').status_code==403
    action={'reason':'已核对，按患者申请取消','request_key':key()}
    write(front,f'/portal-changes/{rid}/cancel',action)
    write(front,f'/portal-changes/{rid}/cancel',action)
    assert state(app,aid)=='CANCELLED'
    r=p.get('/api/portal/changes').json()[0];assert r['state']=='DONE' and r['reply']==action['reason']
    assert p.post(f'/api/portal/changes/{rid}/withdraw').status_code==409
    p.close();other.close()

def test_reschedule_conflict_preserves_original_then_succeeds(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front)
    aid=write(front,'/appointments',appointment())['id']
    blocker=write(front,'/appointments',{**appointment(),'patient_id':2,'starts_at':'2026-10-31T16:00:00'})['id']
    rid,_=submit(p,aid,'RESCHEDULE','2026-10-31T16:00:00')
    body={**appointment(),'starts_at':'2026-10-31T16:00:00','reason':'同意改约','initiator':'PATIENT'}
    r=front.post(f'/api/portal-changes/{rid}/reschedule',json={**body,'request_key':key()})
    assert r.status_code in (400,409),r.text
    assert state(app,aid)=='CONFIRMED'
    assert p.get('/api/portal/changes').json()[0]['state']=='PENDING'
    write(front,f'/appointments/{blocker}/cancel',{'reason':'测试释放冲突时段'})
    replacement=write(front,f'/portal-changes/{rid}/reschedule',body)['appointment_id']
    assert state(app,aid)=='RESCHEDULED' and state(app,replacement)=='CONFIRMED'
    r=p.get('/api/portal/changes').json()[0];assert r['state']=='DONE' and r['replacement_at']=='2026-10-31 16:00:00'
    p.close()

def test_withdraw_and_reject_leave_original_unchanged(env):
    app,cfg,login,root=env;front=login('frontdesk');p,_=patient(app,front)
    aid=write(front,'/appointments',appointment())['id'];rid,_=submit(p,aid)
    assert p.post(f'/api/portal/changes/{rid}/withdraw').status_code==200
    write(front,f'/portal-changes/{rid}/cancel',{'reason':'过期页面提交'},409)
    rid,_=submit(p,aid);write(front,f'/portal-changes/{rid}/reject',{'reason':'请先电话核对行程'})
    assert state(app,aid)=='CONFIRMED'
    assert p.get('/api/portal/changes').json()[0]['state']=='REJECTED'
    p.close()
