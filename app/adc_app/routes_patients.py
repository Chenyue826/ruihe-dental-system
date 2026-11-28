from datetime import timedelta
from fastapi import APIRouter, Depends, Request
from .common import current_user, mutate
from .db import BusinessError, one, rows, insert, audit
from .security import require_role, require_clinic
from .domain import patient_access
from .models import PatientInput, AllergyInput, KeyInput, Text

router=APIRouter(prefix="/api")


class ReferralInput(KeyInput):
    patient_no: str
    from_clinic_id: int
    to_clinic_id: int
    reason: Text


class ReferralDecision(KeyInput):
    accept: bool
    resolution: Text


@router.get("/referrals")
def referrals(clinic_id:int,request:Request,user=Depends(current_user)):
    require_role(user,"front")
    require_clinic(user,clinic_id)
    with request.app.state.db.read() as c:
        return {"destinations":rows(c,"SELECT id,name FROM clinic WHERE id<>? ORDER BY id",(clinic_id,)),
                "records":rows(c,"""SELECT r.id,r.from_clinic_id,r.to_clinic_id,r.created_at,r.state,r.reason,r.resolution,
                    s.name AS source,d.name AS destination,
                    CASE WHEN r.from_clinic_id=? OR r.state='ACCEPTED' THEN p.patient_no END AS patient_no
                    FROM patient_referral r JOIN patient p ON p.id=r.patient_id
                    JOIN clinic s ON s.id=r.from_clinic_id JOIN clinic d ON d.id=r.to_clinic_id
                    WHERE r.from_clinic_id=? OR r.to_clinic_id=?
                    ORDER BY r.state='PENDING' DESC,r.id DESC LIMIT 100""",(clinic_id,clinic_id,clinic_id))}


@router.post("/referrals")
def create_referral(body:ReferralInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        require_clinic(u,body.from_clinic_id)
        if body.from_clinic_id==body.to_clinic_id:
            raise BusinessError("接收门店须与发起门店不同。")
        patient=one(c,"""SELECT p.id FROM patient p JOIN patient_clinic pc ON pc.patient_id=p.id
            WHERE p.patient_no=? AND pc.clinic_id=?""",(body.patient_no,body.from_clinic_id))
        one(c,"SELECT id FROM clinic WHERE id=?",(body.to_clinic_id,))
        if c.execute("""SELECT 1 FROM patient_referral WHERE patient_id=? AND from_clinic_id=?
            AND to_clinic_id=? AND state='PENDING'""",(patient["id"],body.from_clinic_id,body.to_clinic_id)).fetchone():
            raise BusinessError("已有待接收的转诊记录。",409)
        identifier=insert(c,"patient_referral",patient_id=patient["id"],from_clinic_id=body.from_clinic_id,
            to_clinic_id=body.to_clinic_id,reason=body.reason,created_at=now,created_by=u["id"])
        return {"id":identifier}
    return mutate(request,user,"referral.create",body,["front"],action)


@router.post("/referrals/{identifier}/resolve")
def resolve_referral(identifier:int,body:ReferralDecision,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        referral=one(c,"SELECT * FROM patient_referral WHERE id=?",(identifier,))
        require_clinic(u,referral["to_clinic_id"])
        if referral["state"]!="PENDING":
            raise BusinessError("这条转诊已经处理。",409)
        state="ACCEPTED" if body.accept else "DECLINED"
        c.execute("""UPDATE patient_referral SET state=?,resolution=?,resolved_at=?,resolved_by=?
            WHERE id=?""",(state,body.resolution,now,u["id"],identifier))
        if body.accept:
            c.execute("INSERT OR IGNORE INTO patient_clinic VALUES(?,?)",
                      (referral["patient_id"],referral["to_clinic_id"]))
        return {"id":identifier,"state":state}
    return mutate(request,user,f"referral.resolve:{identifier}",body,["front"],action)


def allergies(c,pid):
    return rows(c,"""SELECT a.name,pa.source FROM patient_allergy pa JOIN allergy a ON a.id=pa.allergy_id
                    WHERE pa.patient_id=? ORDER BY pa.id""",(pid,))


def set_allergies(c,pid,names,reviewed,operator,now):
    c.execute("DELETE FROM patient_allergy WHERE patient_id=?",(pid,))
    for name in sorted(set(names)):
        found=one(c,"SELECT id FROM allergy WHERE name=?",(name,),False)
        aid=found["id"] if found else insert(c,"allergy",name=name)
        insert(c,"patient_allergy",patient_id=pid,allergy_id=aid,source="患者自述，经办人核对",operator_id=operator)
    c.execute("UPDATE patient SET allergy_reviewed_at=? WHERE id=?",(now if reviewed else None,pid))


@router.get("/patients")
def list_patients(request:Request,clinic_id:int,q:str="",limit:int=100,offset:int=0,user=Depends(current_user)):
    require_role(user,"front","dentist")
    require_clinic(user,clinic_id)
    if len(q)>100:raise BusinessError("检索内容过长。")
    with request.app.state.db.read() as c:
        where="EXISTS(SELECT 1 FROM patient_clinic pc WHERE pc.patient_id=p.id AND pc.clinic_id=?)"
        args=[clinic_id]
        if user["role"]=="dentist":
            where+=" AND (EXISTS(SELECT 1 FROM visit v WHERE v.patient_id=p.id AND v.dentist_id=? AND v.clinic_id=?) OR EXISTS(SELECT 1 FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id WHERE a.patient_id=p.id AND s.dentist_id=? AND s.clinic_id=?))"
            args += [user["dentist_id"],clinic_id,user["dentist_id"],clinic_id]
        if q:
            where+=" AND (p.name LIKE ? OR p.patient_no LIKE ? OR p.phone LIKE ?)"
            args += ["%"+q+"%"]*3
        total=c.execute("SELECT COUNT(*) FROM patient p WHERE "+where,args).fetchone()[0]
        result=rows(c,"SELECT p.* FROM patient p WHERE "+where+" ORDER BY p.id DESC LIMIT ? OFFSET ?",[*args,min(max(limit,1),200),max(offset,0)])
        for p in result:p["allergies"]=allergies(c,p["id"])
        return {"items":result,"total":total}


@router.get("/patients/{pid}")
def get_patient(pid:int,request:Request,user=Depends(current_user)):
    with request.app.state.db.read() as c:
        p=patient_access(c,user,pid)
        p["allergies"]=allergies(c,pid)
        where="v.patient_id=? AND v.clinic_id IN (%s)" % ",".join("?"*len(user["clinic_ids"]))
        args=[pid,*user["clinic_ids"]]
        if user["role"]=="dentist":
            where+=" AND v.dentist_id=?";args.append(user["dentist_id"])
        p["visits"]=rows(c,"""SELECT v.id,v.visit_no,v.arrived_at,v.started_at,v.treatment_confirmed_at,
             v.chief_complaint,v.dentist_id,v.clinic_id,d.name AS dentist_name,c.name AS clinic_name,
             i.id AS invoice_id,b.total_cents,b.outstanding_cents
             FROM visit v JOIN dentist d ON d.id=v.dentist_id JOIN clinic c ON c.id=v.clinic_id
             LEFT JOIN invoice i ON i.visit_id=v.id LEFT JOIN v_invoice_balance b ON b.invoice_id=i.id
             WHERE """+where+" ORDER BY v.arrived_at DESC",args)
        return p


def validate_patient(body,db):
    today=db.settings.now().date()
    if body.birth_date>today or body.birth_date<today-timedelta(days=365*121):
        raise BusinessError("出生日期不合理，请核对。")
    if body.email and ("@" not in body.email or " " in body.email):
        raise BusinessError("电子邮箱格式不正确。")


@router.post("/patients")
def create_patient(body:PatientInput,request:Request,confirm_distinct:bool=False,user=Depends(current_user)):
    validate_patient(body,request.app.state.db)
    def action(c,u,now):
        require_clinic(u,body.clinic_id)
        possible_duplicate=c.execute("""SELECT 1 FROM patient
            WHERE trim(name)=trim(?) AND birth_date=? LIMIT 1""",
            (body.name,body.birth_date.isoformat())).fetchone() is not None
        if possible_duplicate and not confirm_distinct:
            raise BusinessError("发现同姓名、同出生日期的档案。请先核对身份，确认是不同患者后再建档。",409)
        pid=c.execute("SELECT COALESCE(MAX(id),0)+1 FROM patient").fetchone()[0]
        fields=body.model_dump(exclude={"clinic_id","allergy_reviewed","allergies","record_version","request_key"})
        fields["birth_date"]=body.birth_date.isoformat()
        insert(c,"patient",id=pid,patient_no="P"+now[:4]+"-"+str(pid).zfill(6),**fields)
        insert(c,"patient_clinic",patient_id=pid,clinic_id=body.clinic_id)
        set_allergies(c,pid,body.allergies,body.allergy_reviewed,u["id"],now)
        if possible_duplicate:
            audit(c,u,"patient.duplicate_reviewed","patient",pid,{"decision":"distinct_patient"},now,body.clinic_id)
        return {"id":pid,"record_version":1}
    return mutate(request,user,"patient.create",body,["front"],action)


@router.put("/patients/{pid}")
def update_patient(pid:int,body:PatientInput,request:Request,user=Depends(current_user)):
    validate_patient(body,request.app.state.db)
    def action(c,u,now):
        require_clinic(u,body.clinic_id)
        old=patient_access(c,u,pid)
        if body.record_version!=old["record_version"]:
            raise BusinessError("患者资料已被另一位工作人员更新，请刷新后再修改。",409)
        fields=body.model_dump(exclude={"clinic_id","allergy_reviewed","allergies","record_version","request_key"})
        fields["birth_date"]=body.birth_date.isoformat()
        c.execute("UPDATE patient SET "+",".join(k+"=?" for k in fields)+",record_version=record_version+1 WHERE id=?",[*fields.values(),pid])
        set_allergies(c,pid,body.allergies,body.allergy_reviewed,u["id"],now)
        audit(c,u,"patient.fields_changed","patient",pid,{"fields":list(fields)},now,body.clinic_id)
        return {"id":pid,"record_version":old["record_version"]+1}
    return mutate(request,user,f"patient.update:{pid}",body,["front"],action)


@router.put("/patients/{pid}/allergies")
def update_allergies(pid:int,body:AllergyInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        p=patient_access(c,u,pid)
        if body.record_version!=p["record_version"]:
            raise BusinessError("过敏资料已更新，请刷新后重新核对。",409)
        set_allergies(c,pid,body.allergies,body.reviewed,u["id"],now)
        c.execute("UPDATE patient SET record_version=record_version+1 WHERE id=?",(pid,))
        return {"id":pid,"record_version":p["record_version"]+1}
    return mutate(request,user,f"patient.allergies:{pid}",body,["front","dentist"],action)
