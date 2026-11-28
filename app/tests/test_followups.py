from test_workflows import env,write,appointment
from datetime import datetime

def test_followup_completed_through_actual_subsequent_visit(env):
    _,cfg,login,_=env;doctor=login('dentist_xu');front=login('frontdesk')
    fid=write(doctor,'/followups',{'visit_id':3,'title':'后续复诊','due_date':'2026-10-31'})['id']
    aid=write(front,'/appointments',{**appointment(),'patient_id':3})['id']
    write(front,f'/followups/{fid}/appointment',{'appointment_id':aid,'revision':1})
    cfg.fixed_now=datetime(2026,10,31,15,30)
    vid=write(front,f'/appointments/{aid}/arrive')['id']
    write(doctor,f'/visits/{vid}/start')
    write(doctor,f'/visits/{vid}/draft',{'expected_revision':0,'items':[{'treatment_id':1,'quantity_milli':1000,'location':'全口'}],'note':'复查完成'},method='PUT')
    write(doctor,f'/visits/{vid}/confirm',{'expected_revision':1,'ended_at':'2026-10-31T15:30:00'})
    write(doctor,f'/followups/{fid}/resolve',{'revision':2,'completed_visit_id':vid,'reason':'后续诊疗已确认'})
    task=front.get('/api/followups?clinic_id=1&state=all').json()[0]
    assert task['state']=='DONE' and task['completed_visit_id']==vid

def test_task_scope_booking_link_and_terminal_guard(env):
    app,cfg,login,_=env
    doctor=login('dentist_xu');front=login('frontdesk');other=login('dentist_lin')
    body={'visit_id':2,'title':'第二次复诊','due_date':'2026-10-31','note':'交接说明'}
    write(front,'/followups',body,403)
    write(other,'/followups',body,403)
    fid=write(doctor,'/followups',body)['id']
    a=write(front,'/appointments',{**appointment(),'patient_id':2})['id']
    write(front,f'/followups/{fid}/appointment',{'appointment_id':a,'revision':1})
    write(front,f'/followups/{fid}/appointment',{'appointment_id':a,'revision':1},409)
    task=front.get('/api/followups?clinic_id=1').json()[0]
    assert task['id']==fid and task['appointment_at'] and task['revision']==2
    assert not other.get('/api/followups?clinic_id=1').json()
    assert login('frontdesk_yuexiu').get('/api/followups?clinic_id=1').status_code==403
    write(doctor,f'/followups/{fid}/resolve',{'revision':2,'completed_visit_id':2,'reason':'错误地关联来源就诊'},409)
    write(doctor,f'/followups/{fid}/resolve',{'revision':2,'reason':'患者暂缓治疗'})
    write(doctor,f'/followups/{fid}/resolve',{'revision':3,'reason':'再次处理'},409)

def test_task_rejects_wrong_patient_and_unconfirmed_completion(env):
    _,_,login,_=env;doctor=login('dentist_xu');front=login('frontdesk')
    fid=write(doctor,'/followups',{'visit_id':2,'title':'复诊','due_date':'2026-10-31'})['id']
    a=write(front,'/appointments',appointment())['id']
    write(front,f'/followups/{fid}/appointment',{'appointment_id':a,'revision':1},409)
    write(doctor,f'/followups/{fid}/resolve',{'revision':1,'completed_visit_id':3,'reason':'患者不匹配'},409)
    write(doctor,'/followups',{'visit_id':2,'title':'过期任务','due_date':'2026-10-29'},400)
