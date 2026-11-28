import json
from datetime import date,datetime,timedelta
from fastapi import APIRouter,Depends,Request
from .common import current_user,mutate
from .db import BusinessError,one,rows,insert,audit
from .security import require_role,require_clinic
from .domain import settings_values,price_for,stamp
from .models import CatalogInput,ScheduleInput,DentistInput,QualificationInput,ClinicInput,OperatoryInput,SettingsInput,KeyInput
from .models import ChairInput,ChairBlockInput,ReleaseBlockInput
from .chairs import chair_rows

router=APIRouter(prefix="/api")


def resource_payload(c,u,now):
    clinics=rows(c,"SELECT * FROM clinic WHERE id IN (%s) ORDER BY id"%",".join("?"*len(u["clinic_ids"])),u["clinic_ids"])
    cols="*" if u["role"] in ("executive","admin") else "id,employee_no,name,active"
    dentists=rows(c,"SELECT "+cols+" FROM dentist ORDER BY id")
    holdings=rows(c,"""SELECT dq.dentist_id,q.id,q.name,dq.verified_at,dq.proof_reference,dq.id AS holding_id
           FROM dentist_qualification dq JOIN qualification q ON q.id=dq.qualification_id
           WHERE NOT EXISTS(SELECT 1 FROM dentist_qualification n WHERE n.supersedes_id=dq.id)
           ORDER BY dq.dentist_id,q.id""")
    by_dentist={}
    for holding in holdings:
        dentist_id=holding.pop("dentist_id")
        if u["role"] not in ("executive","admin"):
            holding.pop("proof_reference",None)
        by_dentist.setdefault(dentist_id,[]).append(holding)
    for d in dentists:d["qualifications"]=by_dentist.get(d["id"],[])
    # Fetch effective prices together: one cloud round trip, regardless of catalog size.
    catalog=rows(c,"""SELECT t.*,p.unit_price_cents,p.id AS price_id
        FROM treatment_definition t LEFT JOIN treatment_price p ON p.id=(
            SELECT latest.id FROM treatment_price latest WHERE latest.treatment_id=t.id
            AND latest.clinic_id IS NULL AND latest.effective_at<=?
            ORDER BY latest.effective_at DESC,latest.id DESC LIMIT 1)
        ORDER BY t.id""",(now,))
    rooms=rows(c,"SELECT * FROM operatory WHERE clinic_id IN (%s) ORDER BY clinic_id,id"%",".join("?"*len(u["clinic_ids"])),u["clinic_ids"])
    return {"clinics":clinics,"dentists":dentists,"catalog":catalog,"operatories":rooms,
            "chairs":chair_rows(c,u['clinic_ids']),
            "qualifications":rows(c,"SELECT * FROM qualification ORDER BY id"),"settings":settings_values(c)}


@router.get("/bootstrap")
def bootstrap(request:Request,user=Depends(current_user)):
    db=request.app.state.db
    with db.read() as c:
        payload = {"user":{k:v for k,v in user.items() if k!="csrf_token"},"csrf_token":user["csrf_token"],
                "now":db.settings.stamp(),"demo_seed":one(c,"SELECT value FROM app_meta WHERE key='demo_seed'")["value"]=="1",
                **resource_payload(c,user,db.settings.stamp())}
    course_roles = getattr(request.app.state, "course_roles", None)
    if course_roles is not None:
        payload["course_roles"] = course_roles
    return payload


@router.get("/resources")
def resources(request:Request,user=Depends(current_user)):
    with request.app.state.db.read() as c:return resource_payload(c,user,request.app.state.db.settings.stamp())


def save_catalog(c,u,now,body,tid=None):
    values=body.model_dump(exclude={"request_key","reason","unit_price_cents"})
    values["active"]=int(values["active"])
    if tid:
        old=one(c,"SELECT * FROM treatment_definition WHERE id=?",(tid,))
        if old["unit_name"]!=body.unit_name and c.execute("SELECT 1 FROM visit_treatment WHERE treatment_id=? LIMIT 1",(tid,)).fetchone():
            raise BusinessError("已有治疗记录的项目不能直接更换计量单位，请新增项目编码。",409)
        c.execute("UPDATE treatment_definition SET "+",".join(k+"=?" for k in values)+" WHERE id=?",[*values.values(),tid])
        audit(c,u,"catalog.changed","treatment",tid,{"before":old,"after":values},now)
    else:tid=insert(c,"treatment_definition",**values)
    insert(c,"treatment_price",treatment_id=tid,unit_price_cents=body.unit_price_cents,effective_at=now,
           operator_id=u["id"],reason=body.reason)
    return {"id":tid}


@router.post("/catalog")
def add_catalog(body:CatalogInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,"catalog.create",body,["executive"],lambda c,u,n:save_catalog(c,u,n,body))


@router.put("/catalog/{tid}")
def edit_catalog(tid:int,body:CatalogInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,f"catalog.update:{tid}",body,["executive"],lambda c,u,n:save_catalog(c,u,n,body,tid))


@router.get("/catalog/{tid}/prices")
def price_history(tid:int,request:Request,user=Depends(current_user)):
    require_role(user,"manager","executive","finance")
    with request.app.state.db.read() as c:
        return rows(c,"""SELECT p.*,a.display_name AS operator_name FROM treatment_price p
                         JOIN operator_account a ON a.id=p.operator_id WHERE p.treatment_id=? ORDER BY p.id DESC""",(tid,))


@router.get("/schedules")
def schedules(request:Request,clinic_id:int,date_from:date,date_to:date,user=Depends(current_user)):
    require_clinic(user,clinic_id)
    if date_to<date_from or (date_to-date_from).days>62:raise BusinessError("一次最多查询63天出诊安排。")
    with request.app.state.db.read() as c:
        return rows(c,"""SELECT s.*,d.name AS dentist_name,c.name AS clinic_name FROM dentist_schedule s
             JOIN dentist d ON d.id=s.dentist_id JOIN clinic c ON c.id=s.clinic_id
             WHERE s.clinic_id=? AND s.starts_at>=? AND s.starts_at<? ORDER BY s.starts_at,s.dentist_id""",
             (clinic_id,date_from.isoformat(),(date_to+timedelta(days=1)).isoformat()))


@router.post("/schedules")
def create_schedule(body:ScheduleInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        require_clinic(u,body.clinic_id)
        start,end=stamp(body.starts_at),stamp(body.ends_at)
        if body.starts_at.date()!=body.ends_at.date() or body.ends_at<=body.starts_at:
            raise BusinessError("出诊须为同一天内有效的起止时间。")
        if (body.ends_at-body.starts_at).total_seconds()>12*3600:raise BusinessError("单段出诊不能超过12小时。")
        if start[:10]<now[:10]:raise BusinessError("新增出诊安排不能早于今天。")
        one(c,"SELECT id FROM dentist WHERE id=? AND active=1",(body.dentist_id,))
        qualified=c.execute("""SELECT 1 FROM dentist_qualification q WHERE q.dentist_id=? AND q.verified_at IS NOT NULL
                  AND NOT EXISTS(SELECT 1 FROM dentist_qualification n WHERE n.supersedes_id=q.id) LIMIT 1""",(body.dentist_id,)).fetchone()
        if not qualified:raise BusinessError("该医生尚无已核实的专业资质，请先完成资质维护。",409)
        buffer=settings_values(c)["cross_clinic_buffer_minutes"]
        near=c.execute("""SELECT 1 FROM dentist_schedule s WHERE s.dentist_id=? AND s.active=1 AND s.clinic_id<>?
            AND s.starts_at<? AND s.ends_at>? LIMIT 1""",(body.dentist_id,body.clinic_id,
            stamp(body.ends_at+timedelta(minutes=buffer)),stamp(body.starts_at-timedelta(minutes=buffer)))).fetchone()
        if near:raise BusinessError(f"跨店出诊须保留 {buffer} 分钟移动缓冲。",409)
        sid=insert(c,"dentist_schedule",dentist_id=body.dentist_id,clinic_id=body.clinic_id,starts_at=start,ends_at=end,
                   operator_id=u["id"],changed_at=now)
        return {"id":sid}
    return mutate(request,user,"schedule.create",body,["manager"],action)


@router.post("/schedules/{sid}/deactivate")
def deactivate(sid:int,body:KeyInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        s=one(c,"SELECT * FROM dentist_schedule WHERE id=?",(sid,));require_clinic(u,s["clinic_id"])
        c.execute("UPDATE dentist_schedule SET active=0,operator_id=?,changed_at=? WHERE id=?",(u["id"],now,sid))
        return {"id":sid}
    return mutate(request,user,f"schedule.deactivate:{sid}",body,["manager"],action)


def change_resource(c,u,now,table,rid,values):
    old=one(c,f"SELECT * FROM {table} WHERE id=?",(rid,))
    if table=="clinic":require_clinic(u,rid)
    c.execute("UPDATE "+table+" SET "+",".join(k+"=?" for k in values)+" WHERE id=?",[*values.values(),rid])
    for key,value in values.items():
        if str(old[key])!=str(value):
            insert(c,"resource_change",clinic_id=rid if table=="clinic" else None,dentist_id=rid if table=="dentist" else None,
                   field_name=key,old_value=str(old[key]),new_value=str(value),changed_at=now,operator_id=u["id"])
    return {"id":rid}


@router.post("/dentists")
def add_dentist(body:DentistInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        if body.birth_date.isoformat()>now[:10]:raise BusinessError("出生日期不能晚于今天。")
        v=body.model_dump(mode="json",exclude={"request_key"})
        return {"id":insert(c,"dentist",**v)}
    return mutate(request,user,"dentist.create",body,["executive"],action)


@router.put("/dentists/{did}")
def edit_dentist(did:int,body:DentistInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,f"dentist.update:{did}",body,["executive"],
                  lambda c,u,n:change_resource(c,u,n,"dentist",did,body.model_dump(mode="json",exclude={"request_key"})))


@router.post("/dentists/{did}/qualifications")
def add_qualification(did:int,body:QualificationInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        one(c,"SELECT id FROM dentist WHERE id=?",(did,))
        one(c,"SELECT id FROM qualification WHERE id=?",(body.qualification_id,))
        old=one(c,"""SELECT * FROM dentist_qualification q WHERE dentist_id=? AND qualification_id=?
                AND NOT EXISTS(SELECT 1 FROM dentist_qualification n WHERE n.supersedes_id=q.id)""",(did,body.qualification_id),False)
        qid=insert(c,"dentist_qualification",dentist_id=did,qualification_id=body.qualification_id,
                   proof_reference=body.proof_reference,verified_at=now,verified_by=u["id"],
                   revision_no=old["revision_no"]+1 if old else 1,supersedes_id=old["id"] if old else None,
                   changed_at=now,change_reason=body.reason)
        return {"id":qid}
    return mutate(request,user,f"qualification.confirm:{did}",body,["executive"],action)


@router.post("/clinics")
def add_clinic(body:ClinicInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        cid=insert(c,"clinic",**body.model_dump(exclude={"request_key"}))
        c.execute("INSERT INTO account_clinic VALUES(?,?)",(u["id"],cid))
        for a in c.execute("SELECT account_id FROM auth_profile WHERE role='admin'"):
            c.execute("INSERT OR IGNORE INTO account_clinic VALUES(?,?)",(a[0],cid))
        return {"id":cid}
    return mutate(request,user,"clinic.create",body,["executive"],action)


@router.put("/clinics/{cid}")
def edit_clinic(cid:int,body:ClinicInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,f"clinic.update:{cid}",body,["manager"],
                  lambda c,u,n:change_resource(c,u,n,"clinic",cid,body.model_dump(exclude={"request_key"})))


def save_room(c,u,now,body,rid=None):
    require_clinic(u,body.clinic_id)
    if rid:
        old=one(c,"SELECT * FROM operatory WHERE id=?",(rid,));require_clinic(u,old["clinic_id"])
        if old["clinic_id"]!=body.clinic_id:raise BusinessError("已有诊室不能转移所属门诊。")
        if not body.active and c.execute("SELECT 1 FROM appointment WHERE operatory_id=? AND booking_state IN('CONFIRMED','ARRIVED') AND ends_at>? LIMIT 1",(rid,now)).fetchone():
            raise BusinessError("该诊室仍有有效预约，请先办理改约。",409)
        c.execute("UPDATE operatory SET name=?,active=? WHERE id=?",(body.name,int(body.active),rid))
    else:
        rid=insert(c,"operatory",clinic_id=body.clinic_id,name=body.name,active=int(body.active))
        insert(c,'dental_chair',operatory_id=rid,name='01号牙椅',active=int(body.active))
    return {"id":rid}


@router.post("/operatories")
def add_room(body:OperatoryInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,"operatory.create",body,["manager"],lambda c,u,n:save_room(c,u,n,body))


@router.put("/operatories/{rid}")
def edit_room(rid:int,body:OperatoryInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,f"operatory.update:{rid}",body,["manager"],lambda c,u,n:save_room(c,u,n,body,rid))


def chair_access(c,u,cid):
    chair=one(c,'SELECT h.*,r.clinic_id FROM dental_chair h JOIN operatory r ON r.id=h.operatory_id WHERE h.id=?',(cid,))
    require_clinic(u,chair['clinic_id'])
    return chair


def save_chair(c,u,now,body,cid=None):
    room=one(c,'SELECT * FROM operatory WHERE id=?',(body.operatory_id,))
    require_clinic(u,room['clinic_id'])
    if body.active and not room['active']:raise BusinessError('请先启用所属诊室。',409)
    if cid:
        old=chair_access(c,u,cid)
        if old['operatory_id']!=body.operatory_id:raise BusinessError('已有牙椅不能直接转移诊室，请停用后在目标诊室新建。',409)
        if not body.active and one(c,"SELECT 1 FROM appointment WHERE chair_id=? AND booking_state IN('CONFIRMED','ARRIVED') AND ends_at>? LIMIT 1",(cid,now),False):
            raise BusinessError('牙椅仍有未结束的预约，请先改约后停用。',409)
        if body.cleanup_minutes>old['cleanup_minutes']:
            n=f'+{body.cleanup_minutes} minutes'
            collision=one(c,"""SELECT 1 FROM appointment a JOIN appointment b ON a.chair_id=b.chair_id AND a.id<b.id
                WHERE a.chair_id=? AND a.booking_state IN('CONFIRMED','ARRIVED') AND b.booking_state IN('CONFIRMED','ARRIVED')
                AND (a.ends_at>? OR b.ends_at>?) AND a.starts_at<datetime(b.ends_at,?) AND datetime(a.ends_at,?)>b.starts_at LIMIT 1""",(cid,now,now,n,n),False)
            blocked=one(c,"""SELECT 1 FROM appointment a JOIN chair_block b ON b.chair_id=a.chair_id
                WHERE a.chair_id=? AND a.booking_state IN('CONFIRMED','ARRIVED') AND a.ends_at>?
                AND b.released_at IS NULL AND b.starts_at<datetime(a.ends_at,?) AND b.ends_at>a.starts_at LIMIT 1""",(cid,now,n),False)
            if collision or blocked:raise BusinessError('新的消毒准备间隔与已有预约或停用时段冲突，请先调整安排。',409)
        c.execute('UPDATE dental_chair SET name=?,active=?,cleanup_minutes=? WHERE id=?',(body.name,int(body.active),body.cleanup_minutes,cid))
        audit(c,u,'chair.changed','dental_chair',cid,{'before':old,'after':body.model_dump(exclude={'request_key'})},now)
    else:cid=insert(c,'dental_chair',operatory_id=body.operatory_id,name=body.name,active=int(body.active),cleanup_minutes=body.cleanup_minutes)
    return {'id':cid}


@router.post('/chairs')
def add_chair(body:ChairInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,'chair.create',body,['manager'],lambda c,u,n:save_chair(c,u,n,body))


@router.put('/chairs/{cid}')
def edit_chair(cid:int,body:ChairInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,f'chair.update:{cid}',body,['manager'],lambda c,u,n:save_chair(c,u,n,body,cid))


@router.get('/chair-blocks')
def chair_blocks(request:Request,clinic_id:int,day:date,user=Depends(current_user)):
    require_role(user,'front','dentist','manager','executive')
    require_clinic(user,clinic_id)
    with request.app.state.db.read() as c:
        return rows(c,"""SELECT b.*,h.name AS chair_name,r.name AS operatory_name FROM chair_block b
            JOIN dental_chair h ON h.id=b.chair_id JOIN operatory r ON r.id=h.operatory_id
            WHERE r.clinic_id=? AND b.starts_at<? AND b.ends_at>? ORDER BY b.starts_at,b.id""",
            (clinic_id,(day+timedelta(days=1)).isoformat(),day.isoformat()))


@router.post('/chairs/{cid}/blocks')
def block_chair(cid:int,body:ChairBlockInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        h=chair_access(c,u,cid)
        start,end=stamp(body.starts_at),stamp(body.ends_at)
        if end<=start or start<now[:16]+':00':raise BusinessError('停用须从当前或未来时间开始，结束时间须晚于开始时间。')
        if (body.ends_at-body.starts_at).days>31:raise BusinessError('单次停用最多31天。')
        if one(c,"""SELECT 1 FROM appointment WHERE chair_id=? AND booking_state IN('CONFIRMED','ARRIVED')
            AND starts_at<? AND datetime(ends_at,?)>? LIMIT 1""",(cid,end,f'+{h["cleanup_minutes"]} minutes',start),False):
            raise BusinessError('停用时段与预约或消毒准备间隔冲突，请先改约。',409)
        if one(c,'SELECT 1 FROM chair_block WHERE chair_id=? AND released_at IS NULL AND starts_at<? AND ends_at>? LIMIT 1',(cid,end,start),False):
            raise BusinessError('该牙椅已有重叠的停用时段。',409)
        return {'id':insert(c,'chair_block',chair_id=cid,starts_at=start,ends_at=end,reason=body.reason,created_by=u['id'],created_at=now)}
    return mutate(request,user,f'chair.block:{cid}',body,['manager'],action)


@router.post('/chair-blocks/{bid}/release')
def release_chair_block(bid:int,body:ReleaseBlockInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        block=one(c,'SELECT * FROM chair_block WHERE id=?',(bid,))
        chair_access(c,u,block['chair_id'])
        if block['released_at']:raise BusinessError('该停用安排已解除，请刷新。',409)
        c.execute('UPDATE chair_block SET released_at=?,released_by=?,release_reason=? WHERE id=?',(now,u['id'],body.reason,bid))
        return {'id':bid}
    return mutate(request,user,f'chair.release:{bid}',body,['manager'],action)


@router.put("/settings")
def update_settings(body:SettingsInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        n=body.cross_clinic_buffer_minutes
        overlap=c.execute("""SELECT 1 FROM dentist_schedule a JOIN dentist_schedule b
            ON a.dentist_id=b.dentist_id AND a.id<b.id AND a.clinic_id<>b.clinic_id
            WHERE a.active=1 AND b.active=1 AND a.ends_at>=?
            AND datetime(a.starts_at,?)<b.ends_at AND datetime(a.ends_at,?)>b.starts_at LIMIT 1""",
            (now,f"-{n} minutes",f"+{n} minutes")).fetchone()
        if overlap:raise BusinessError("新缓冲时长与已有出诊安排冲突，请先调整排班。",409)
        for key in ("cross_clinic_buffer_minutes","no_show_grace_minutes"):
            c.execute("UPDATE app_setting SET value=?,updated_at=?,operator_id=? WHERE key=?",
                      (json.dumps(getattr(body,key)),now,u["id"],key))
        return {"id":"settings"}
    return mutate(request,user,"settings.update",body,["admin"],action)
