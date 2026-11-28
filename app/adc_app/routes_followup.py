from datetime import date
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from .models import Model, Text, Key
from .common import current_user, mutate
from .security import require_role, require_clinic
from .domain import visit_access
from .db import one, rows, insert, BusinessError

router=APIRouter(prefix='/api')

class FollowupInput(Model):
    visit_id:int
    title:Text
    due_date:date
    note:str=Field(default='',max_length=2000)
    request_key:Key

class LinkInput(Model):
    appointment_id:int
    revision:int
    request_key:Key

class ResolveInput(Model):
    revision:int
    reason:Text
    completed_visit_id:int|None=None
    request_key:Key

def access(c,u,fid):
    task=one(c,'SELECT * FROM treatment_followup WHERE id=?',(fid,))
    require_clinic(u,task['clinic_id'])
    if u['role']=='dentist' and task['dentist_id']!=u['dentist_id']:
        raise BusinessError('只能处理本人负责的治疗与复诊任务。',403)
    return task

def editable(task,revision):
    if task['state']!='OPEN':raise BusinessError('任务已结束，不能再次修改。',409)
    if task['revision']!=revision:raise BusinessError('任务已被其他工作人员更新，请刷新后重试。',409)

@router.get('/followups')
def listing(request:Request,clinic_id:int,state:str='open',user=Depends(current_user)):
    require_role(user,'front','dentist')
    require_clinic(user,clinic_id)
    if state not in ('open','overdue','all'):raise BusinessError('无效任务筛选。')
    with request.app.state.db.read() as c:
        where='f.clinic_id=?';args=[clinic_id]
        if user['role']=='dentist':where+=' AND f.dentist_id=?';args.append(user['dentist_id'])
        if state!='all':where+=" AND f.state='OPEN'"
        if state=='overdue':where+=' AND f.due_date<?';args.append(request.app.state.db.settings.stamp()[:10])
        return rows(c,"""SELECT f.*,p.name AS patient_name,p.patient_no,d.name AS dentist_name,
          a.starts_at AS appointment_at,a.booking_state,a.chair_id,r.name AS operatory_name,h.name AS chair_name
          FROM treatment_followup f JOIN patient p ON p.id=f.patient_id JOIN dentist d ON d.id=f.dentist_id
          LEFT JOIN appointment a ON a.id=f.appointment_id LEFT JOIN operatory r ON r.id=a.operatory_id
          LEFT JOIN dental_chair h ON h.id=a.chair_id WHERE """+where+' ORDER BY f.due_date,f.id',args)

@router.post('/followups')
def create(body:FollowupInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        v=visit_access(c,u,body.visit_id,clinical=True)
        if body.due_date.isoformat()<now[:10]:raise BusinessError('新任务的计划日期不能早于今天。')
        return {'id':insert(c,'treatment_followup',visit_id=v['id'],patient_id=v['patient_id'],clinic_id=v['clinic_id'],
            dentist_id=v['dentist_id'],title=body.title,due_date=body.due_date.isoformat(),note=body.note,created_at=now,updated_at=now)}
    return mutate(request,user,'followup.create',body,['dentist'],action)

@router.post('/followups/{fid}/appointment')
def link(fid:int,body:LinkInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        task=access(c,u,fid);editable(task,body.revision)
        a=one(c,'SELECT a.*,s.clinic_id,s.dentist_id FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id WHERE a.id=?',(body.appointment_id,))
        if (a['patient_id'],a['clinic_id'],a['dentist_id'])!=(task['patient_id'],task['clinic_id'],task['dentist_id']):
            raise BusinessError('预约须对应本任务的患者、门店和负责医生。',409)
        if a['booking_state']!='CONFIRMED' or a['starts_at']<now:raise BusinessError('请选择尚未开始的有效预约。',409)
        if task['appointment_id'] and task['appointment_id']!=a['id']:
            old=one(c,'SELECT booking_state FROM appointment WHERE id=?',(task['appointment_id'],))
            if old['booking_state'] in ('CONFIRMED','ARRIVED'):raise BusinessError('原预约仍然有效，请先办理取消或改约。',409)
        c.execute('UPDATE treatment_followup SET appointment_id=?,revision=revision+1,updated_at=? WHERE id=?',(a['id'],now,fid))
        return {'id':fid}
    return mutate(request,user,f'followup.appointment:{fid}',body,['front'],action)

@router.post('/followups/{fid}/resolve')
def resolve(fid:int,body:ResolveInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        task=access(c,u,fid);editable(task,body.revision)
        state='CANCELLED'
        if body.completed_visit_id:
            v=visit_access(c,u,body.completed_visit_id,clinical=True)
            if v['patient_id']!=task['patient_id'] or v['clinic_id']!=task['clinic_id'] or v['id']==task['visit_id'] or not v['treatment_confirmed_at']:
                raise BusinessError('完成任务须关联该患者后续已确认的本店诊疗记录。',409)
            if v['arrived_at']<task['created_at']:raise BusinessError('不能用任务创建前的就诊记录完成任务。',409)
            state='DONE'
        c.execute('UPDATE treatment_followup SET state=?,completed_visit_id=?,resolution=?,revision=revision+1,updated_at=? WHERE id=?',
            (state,body.completed_visit_id,body.reason,now,fid))
        return {'id':fid}
    return mutate(request,user,f'followup.resolve:{fid}',body,['dentist'],action)
