from datetime import date,datetime,timedelta
from fastapi import APIRouter,Depends,Request,Query
from .common import current_user,mutate
from .db import BusinessError,one,rows,insert
from .security import require_role,require_clinic
from .domain import create_appointment,settings_values,stamp,patient_access
from .chairs import check_slot
from .models import AppointmentInput,EventInput,RescheduleInput,KeyInput

router=APIRouter(prefix="/api")


def appointment_access(c,u,aid):
    a=one(c,"""SELECT a.*,s.clinic_id,s.dentist_id FROM appointment a
             JOIN dentist_schedule s ON s.id=a.schedule_id WHERE a.id=?""",(aid,))
    require_clinic(u,a["clinic_id"])
    if u["role"]=="dentist" and a["dentist_id"]!=u["dentist_id"]:
        raise BusinessError("该预约不属于当前医生。",403)
    return a


def appointment_list(c,u,cid,start,end):
    require_clinic(u,cid)
    args=[cid,start,end]
    extra=""
    if u["role"]=="dentist":
        extra=" AND s.dentist_id=?";args.append(u["dentist_id"])
    result=rows(c,"""SELECT a.*,s.dentist_id,s.clinic_id,d.name AS dentist_name,p.name AS patient_name,
      p.patient_no,p.phone,p.allergy_reviewed_at,r.name AS operatory_name,h.name AS chair_name,h.cleanup_minutes,
      v.id AS visit_id,v.arrived_at,v.started_at,v.treatment_confirmed_at,i.id AS invoice_id,
      b.total_cents,b.outstanding_cents,e.reason AS event_reason,e.initiator,e.replacement_id
      FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id JOIN dentist d ON d.id=s.dentist_id
      JOIN patient p ON p.id=a.patient_id LEFT JOIN operatory r ON r.id=a.operatory_id
      LEFT JOIN dental_chair h ON h.id=a.chair_id
      LEFT JOIN visit v ON v.appointment_id=a.id LEFT JOIN invoice i ON i.visit_id=v.id
      LEFT JOIN v_invoice_balance b ON b.invoice_id=i.id LEFT JOIN appointment_event e ON e.appointment_id=a.id
      WHERE s.clinic_id=? AND a.starts_at>=? AND a.starts_at<?"""+extra+" ORDER BY a.starts_at,a.id",args)
    for a in result:
        if a["booking_state"]!="ARRIVED":a["status"]=a["booking_state"]
        elif a["treatment_confirmed_at"]:
            a["status"]="COMPLETED" if a["invoice_id"] and a["outstanding_cents"]==0 else "AWAIT_PAYMENT" if a["invoice_id"] else "AWAIT_BILLING"
        else:a["status"]="IN_TREATMENT" if a["started_at"] else "WAITING"
    return result


@router.get('/appointments/availability')
def availability(request:Request,clinic_id:int,patient_id:int,dentist_id:int,operatory_id:int,
                 starts_at:datetime,duration_minutes:int=Query(ge=5,le=240,multiple_of=5),
                 chair_id:int|None=None,exclude_id:int=0,user=Depends(current_user)):
    require_role(user,'front')
    require_clinic(user,clinic_id)
    with request.app.state.db.read() as c:
        patient_access(c,user,patient_id)
        if exclude_id:
            original=appointment_access(c,user,exclude_id)
            if original['patient_id']!=patient_id or original['booking_state']!='CONFIRMED':
                raise BusinessError('只能检查同一患者尚未到诊预约的改约时段。',409)
        try:
            if stamp(starts_at)<request.app.state.db.settings.stamp()[:16]+':00':
                raise BusinessError('新预约不能安排在当前时间之前。')
            slot=check_slot(c,clinic_id=clinic_id,patient_id=patient_id,dentist_id=dentist_id,
                operatory_id=operatory_id,chair_id=chair_id,starts_at=starts_at,
                duration_minutes=duration_minutes,exclude_id=exclude_id)
            return {'available':True,'ends_at':slot['end'],'available_after':slot['available_after'],
                    'chair_id':slot['chair']['id'],'cleanup_minutes':slot['chair']['cleanup_minutes']}
        except BusinessError as exc:
            return {'available':False,'reason':exc.message}


@router.get("/appointments")
def appointments(request:Request,clinic_id:int,day:date,user=Depends(current_user)):
    require_role(user,"front","dentist")
    with request.app.state.db.read() as c:
        return appointment_list(c,user,clinic_id,day.isoformat(),(day+timedelta(days=1)).isoformat())


@router.post("/appointments")
def book(body:AppointmentInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        if stamp(body.starts_at)<now[:16]+":00":raise BusinessError("新预约不能安排在当前时间之前。")
        return create_appointment(c,u,body.model_dump(),now)
    return mutate(request,user,"appointment.create",body,["front"],action)


@router.post("/appointments/{aid}/cancel")
def cancel(aid:int,body:EventInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        a=appointment_access(c,u,aid)
        if a["booking_state"]!="CONFIRMED":raise BusinessError("仅未到诊的有效预约可以取消。",409)
        insert(c,"appointment_event",appointment_id=aid,event_kind="CANCEL",initiator=body.initiator,
               reason=body.reason,occurred_at=now,request_key=body.request_key,operator_id=u["id"])
        return {"id":aid}
    return mutate(request,user,f"appointment.cancel:{aid}",body,["front"],action)


@router.post("/appointments/{aid}/no-show")
def no_show(aid:int,body:EventInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        a=appointment_access(c,u,aid)
        if a["booking_state"]!="CONFIRMED":raise BusinessError("该预约已到诊或已处理，不能标记爽约。",409)
        threshold=datetime.fromisoformat(a["ends_at"])+timedelta(minutes=settings_values(c)["no_show_grace_minutes"])
        if datetime.fromisoformat(now)<threshold:raise BusinessError("尚未超过预约结束后的爽约核实宽限时间。",409)
        insert(c,"appointment_event",appointment_id=aid,event_kind="NO_SHOW",initiator="PATIENT",
               reason=body.reason,occurred_at=now,request_key=body.request_key,operator_id=u["id"])
        return {"id":aid}
    return mutate(request,user,f"appointment.no_show:{aid}",body,["front"],action)


@router.post("/appointments/{aid}/reschedule")
def reschedule(aid:int,body:RescheduleInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        a=appointment_access(c,u,aid)
        if a["booking_state"]!="CONFIRMED":raise BusinessError("仅未到诊的有效预约可以改约。",409)
        if a["patient_id"]!=body.patient_id:raise BusinessError("改约不能更换患者。")
        if stamp(body.starts_at)<now[:16]+":00":raise BusinessError("新时段不能早于当前时间。")
        new_id=c.execute("SELECT COALESCE(MAX(id),0)+1 FROM appointment").fetchone()[0]
        insert(c,"appointment_event",appointment_id=aid,event_kind="RESCHEDULE",replacement_id=new_id,
               initiator=body.initiator,reason=body.reason,occurred_at=now,
               request_key=body.request_key,operator_id=u["id"])
        result=create_appointment(c,u,body.model_dump(),now,new_id,body.request_key+":replacement")
        return {**result,"original_id":aid}
    return mutate(request,user,f"appointment.reschedule:{aid}",body,["front"],action)


@router.post("/appointments/{aid}/arrive")
def arrive(aid:int,body:KeyInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        a=appointment_access(c,u,aid)
        old=one(c,"SELECT id FROM visit WHERE appointment_id=?",(aid,),False)
        if old:return {"id":old["id"],"appointment_id":aid}
        if a["booking_state"]!="CONFIRMED":raise BusinessError("预约已取消、改约或记为爽约，不能登记到诊。",409)
        if a["starts_at"][:10]!=now[:10]:raise BusinessError("请为预约当天登记实际到诊；跨日就诊应先办理改约。")
        vid=insert(c,"visit",visit_no="V"+now[:10].replace("-","")+"-"+str(aid).zfill(5),
                   appointment_id=aid,patient_id=a["patient_id"],dentist_id=a["dentist_id"],clinic_id=a["clinic_id"],
                   arrived_at=now,chief_complaint=a["chief_complaint"],special_need=a["special_need"],operator_id=u["id"])
        return {"id":vid,"appointment_id":aid}
    return mutate(request,user,f"appointment.arrive:{aid}",body,["front"],action)
