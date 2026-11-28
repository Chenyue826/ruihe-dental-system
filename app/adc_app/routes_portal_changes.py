from datetime import datetime,timedelta
from typing import Literal
from fastapi import APIRouter,Request,Depends
from pydantic import Field,model_validator
from .models import Model,Key,Text,RescheduleInput
from .routes_portal import identity,Decline
from .common import current_user,mutate
from .security import require_clinic,require_role
from .domain import stamp,create_appointment
from .db import one,rows,insert,BusinessError

router=APIRouter(prefix='/api')
def initialize(c):
    c.execute('''CREATE TABLE IF NOT EXISTS portal_change(id INTEGER PRIMARY KEY,
      patient_id INTEGER NOT NULL REFERENCES patient(id),clinic_id INTEGER NOT NULL REFERENCES clinic(id),
      appointment_id INTEGER NOT NULL REFERENCES appointment(id),kind TEXT NOT NULL CHECK(kind IN ('CANCEL','RESCHEDULE')),
      reason TEXT NOT NULL,preferred_at TEXT,state TEXT NOT NULL DEFAULT 'PENDING'
      CHECK(state IN ('PENDING','DONE','REJECTED','WITHDRAWN')),reply TEXT NOT NULL DEFAULT '',
      replacement_id INTEGER REFERENCES appointment(id),request_key TEXT NOT NULL,created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,UNIQUE(patient_id,request_key))''')
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS portal_change_pending ON portal_change(appointment_id) WHERE state='PENDING'")

class ChangeInput(Model):
    appointment_id:int
    kind:Literal['CANCEL','RESCHEDULE']
    reason:Text
    preferred_at:datetime|None=None
    request_key:Key
    @model_validator(mode='after')
    def check(self):
        if (self.kind=='RESCHEDULE') != (self.preferred_at is not None):raise ValueError('改约需提供期望时间，取消不填写新时间')
        return self

def original(c,aid):
    return one(c,'''SELECT a.*,s.clinic_id,s.dentist_id,d.name AS dentist_name,p.name AS patient_name
      FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id JOIN dentist d ON d.id=s.dentist_id
      JOIN patient p ON p.id=a.patient_id WHERE a.id=?''',(aid,))

def actionable(a,now):
    if a['booking_state']!='CONFIRMED' or a['starts_at']<=now:
        raise BusinessError('原预约已到诊、变更、取消或超过开始时间，请刷新后联系门诊处理。',409)

@router.get('/portal/changes')
def patient_list(request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        return rows(c,'''SELECT r.*,k.name AS clinic_name,a.starts_at AS original_at,n.starts_at AS replacement_at
          FROM portal_change r JOIN clinic k ON k.id=r.clinic_id JOIN appointment a ON a.id=r.appointment_id
          LEFT JOIN appointment n ON n.id=r.replacement_id WHERE r.patient_id=? ORDER BY r.id DESC LIMIT 100''',(pid,))

@router.post('/portal/changes')
def submit(body:ChangeInput,request:Request):
    db=request.app.state.db
    with db.write() as c:
        pid=identity(c,request);preferred=stamp(body.preferred_at) if body.preferred_at else None
        old=one(c,'SELECT * FROM portal_change WHERE patient_id=? AND request_key=?',(pid,body.request_key),False)
        if old:
            if (old['appointment_id'],old['kind'],old['reason'],old['preferred_at'])!=(body.appointment_id,body.kind,body.reason,preferred):
                raise BusinessError('同一提交编号不能对应不同申请。',409)
            return {'id':old['id'],'state':old['state']}
        a=original(c,body.appointment_id)
        if a['patient_id']!=pid:raise BusinessError('预约不存在。',404)
        now=db.settings.stamp();actionable(a,now)
        if preferred and (preferred<=now or datetime.fromisoformat(preferred)>db.settings.now()+timedelta(days=30)):
            raise BusinessError('请选择未来30天内的改约时间。')
        if c.execute("SELECT 1 FROM portal_change WHERE appointment_id=? AND state='PENDING'",(a['id'],)).fetchone():
            raise BusinessError('此预约已有待处理的变更申请，请先等待处理或撤回。',409)
        rid=insert(c,'portal_change',patient_id=pid,clinic_id=a['clinic_id'],appointment_id=a['id'],kind=body.kind,
          reason=body.reason,preferred_at=preferred,request_key=body.request_key,created_at=now,updated_at=now)
        return {'id':rid,'state':'PENDING'}

@router.post('/portal/changes/{rid}/withdraw')
def withdraw(rid:int,request:Request):
    with request.app.state.db.write() as c:
        pid=identity(c,request);r=one(c,'SELECT * FROM portal_change WHERE id=? AND patient_id=?',(rid,pid))
        if r['state']=='WITHDRAWN':return {'id':rid}
        if r['state']!='PENDING':raise BusinessError('申请已经处理，不能再撤回。',409)
        c.execute("UPDATE portal_change SET state='WITHDRAWN',updated_at=? WHERE id=?",(request.app.state.db.settings.stamp(),rid))
    return {'id':rid}

@router.get('/portal-changes')
def staff_list(request:Request,clinic_id:int,user=Depends(current_user)):
    require_role(user,'front');require_clinic(user,clinic_id)
    with request.app.state.db.read() as c:
        result=rows(c,'''SELECT r.*,p.name AS patient_name,p.patient_no,n.starts_at AS replacement_at FROM portal_change r
          JOIN patient p ON p.id=r.patient_id LEFT JOIN appointment n ON n.id=r.replacement_id
          WHERE r.clinic_id=? ORDER BY r.id DESC LIMIT 200''',(clinic_id,))
        for r in result:r['original']=original(c,r['appointment_id'])
        return result

def access(c,u,rid):
    r=one(c,'SELECT * FROM portal_change WHERE id=?',(rid,));require_clinic(u,r['clinic_id'])
    if r['state']!='PENDING':raise BusinessError('申请已处理或撤回，请刷新。',409)
    return r

@router.post('/portal-changes/{rid}/reject')
def reject(rid:int,body:Decline,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        access(c,u,rid)
        c.execute("UPDATE portal_change SET state='REJECTED',reply=?,updated_at=? WHERE id=?",(body.reason,now,rid))
        return {'id':rid}
    return mutate(request,user,f'portal.change.reject:{rid}',body,['front'],action)

@router.post('/portal-changes/{rid}/cancel')
def cancel(rid:int,body:Decline,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        r=access(c,u,rid);a=original(c,r['appointment_id']);actionable(a,now)
        if r['kind']!='CANCEL':raise BusinessError('这不是取消申请。',409)
        insert(c,'appointment_event',appointment_id=a['id'],event_kind='CANCEL',initiator='PATIENT',
          reason=body.reason,occurred_at=now,request_key=body.request_key,operator_id=u['id'])
        c.execute("UPDATE portal_change SET state='DONE',reply=?,updated_at=? WHERE id=?",(body.reason,now,rid))
        return {'id':rid}
    return mutate(request,user,f'portal.change.cancel:{rid}',body,['front'],action)

@router.post('/portal-changes/{rid}/reschedule')
def reschedule(rid:int,body:RescheduleInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        r=access(c,u,rid);a=original(c,r['appointment_id']);actionable(a,now)
        if r['kind']!='RESCHEDULE' or a['patient_id']!=body.patient_id or a['clinic_id']!=body.clinic_id:
            raise BusinessError('申请类型、患者或门店不匹配。',409)
        if stamp(body.starts_at)<=now:raise BusinessError('新时间必须晚于当前时间。')
        new_id=c.execute('SELECT COALESCE(MAX(id),0)+1 FROM appointment').fetchone()[0]
        insert(c,'appointment_event',appointment_id=a['id'],event_kind='RESCHEDULE',replacement_id=new_id,
          initiator='PATIENT',reason=body.reason,occurred_at=now,request_key=body.request_key,operator_id=u['id'])
        create_appointment(c,u,body.model_dump(),now,new_id,body.request_key+':replacement')
        c.execute("UPDATE portal_change SET state='DONE',replacement_id=?,reply=?,updated_at=? WHERE id=?",(new_id,body.reason,now,rid))
        return {'id':rid,'appointment_id':new_id}
    return mutate(request,user,f'portal.change.reschedule:{rid}',body,['front'],action)
