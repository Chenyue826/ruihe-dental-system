import json
import re
from datetime import date,timedelta,datetime
from fastapi import APIRouter,Depends,Request
from .common import current_user,mutate
from .db import BusinessError,one,rows,insert
from .security import require_role,require_clinic
from .domain import visit_access,latest_treatments,price_for,stamp,quarter_of
from .listing import filters,paginate
from .models import KeyInput,DraftInput,ConfirmTreatment,AmendTreatment

router=APIRouter(prefix="/api")


def clinical_revision(c,v):
    if not v["treatment_confirmed_at"]:return 0
    return 1+c.execute("SELECT COALESCE(MAX(revision),0) FROM clinical_amendment WHERE visit_id=?",(v["id"],)).fetchone()[0]


@router.get("/visits")
def visits(request:Request,clinic_id:int,day:date|None=None,q:str="",date_from:date|None=None,
           date_to:date|None=None,state:str="all",page:int|None=None,page_size:int=20,user=Depends(current_user)):
    require_role(user,"dentist")
    require_clinic(user,clinic_id)
    if state not in ("all","pending","confirmed"):raise BusinessError("无效诊疗状态。")
    with request.app.state.db.read() as c:
        where="v.clinic_id=? AND v.dentist_id=?"
        args=[clinic_id,user["dentist_id"]]
        where=filters(where,args,q,["p.name","p.patient_no","v.visit_no"],"v.arrived_at",day or date_from,day or date_to)
        if state!="all":where+=" AND v.treatment_confirmed_at IS "+("NULL" if state=="pending" else "NOT NULL")
        sql="""SELECT v.id,v.visit_no,v.patient_id,v.clinic_id,v.arrived_at,v.started_at,v.treatment_confirmed_at,
          p.name AS patient_name,p.patient_no,v.chief_complaint FROM visit v JOIN patient p ON p.id=v.patient_id
          WHERE """+where
        if page is not None:return paginate(c,sql,args,page,page_size,"v.arrived_at DESC,v.id DESC")
        return rows(c,sql+" ORDER BY v.arrived_at DESC,v.id DESC LIMIT 100",args)


@router.get("/visits/{vid}/tooth-history")
def tooth_history(vid:int,tooth:int,request:Request,user=Depends(current_user)):
    require_role(user,"dentist")
    if tooth//10 not in (1,2,3,4) or not 1<=tooth%10<=8:
        raise BusinessError("请选择有效的恒牙牙位。")
    with request.app.state.db.read() as c:
        current=visit_access(c,user,vid,clinical=True)
        clinics=",".join("?" for _ in user["clinic_ids"])
        return rows(c,f"""SELECT v.visit_no,v.arrived_at,k.name AS clinic_name,t.confirmed_at,
            COALESCE(NULLIF(t.label_snapshot,''),d.name) AS treatment_name,t.is_void,t.revision_no
            FROM visit_treatment t JOIN visit v ON v.id=t.visit_id
            JOIN treatment_definition d ON d.id=t.treatment_id JOIN clinic k ON k.id=v.clinic_id
            WHERE v.clinic_id IN ({clinics}) AND v.patient_id=? AND v.dentist_id=? AND v.id<>? AND trim(t.location)=?
            AND t.confirmed_at IS NOT NULL
            ORDER BY v.arrived_at DESC,t.revision_no DESC,t.id DESC LIMIT 100""",
            (*user["clinic_ids"],current["patient_id"],user["dentist_id"],vid,str(tooth)))


@router.get("/visits/{vid}")
def visit_detail(vid:int,request:Request,user=Depends(current_user)):
    with request.app.state.db.read() as c:
        v=visit_access(c,user,vid,clinical=True)
        p=one(c,"SELECT * FROM patient WHERE id=?",(v["patient_id"],))
        p["allergies"]=rows(c,"""SELECT a.name,pa.source FROM patient_allergy pa JOIN allergy a ON a.id=pa.allergy_id
                                WHERE pa.patient_id=?""",(p["id"],))
        draft=one(c,"SELECT * FROM visit_draft WHERE visit_id=?",(vid,),False)
        v["patient"]=p
        v["dentist_name"]=one(c,"SELECT name FROM dentist WHERE id=?",(v["dentist_id"],))["name"]
        v["draft"]={"revision":draft["revision"],"items":json.loads(draft["items_json"]),"note":draft["note"]} if draft else {"revision":0,"items":[],"note":""}
        v["treatments"]=latest_treatments(c,vid)
        v["amendments"]=rows(c,"""SELECT a.*,u.display_name FROM clinical_amendment a JOIN operator_account u ON u.id=a.operator_id
                                 WHERE visit_id=? ORDER BY revision DESC""",(vid,))
        v["clinical_revision"]=clinical_revision(c,v)
        v["invoice"]=one(c,"SELECT id,invoice_no,issued_at FROM invoice WHERE visit_id=?",(vid,),False)
        return v


@router.post("/visits/{vid}/start")
def start_visit(vid:int,body:KeyInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        v=visit_access(c,u,vid,clinical=True)
        if v["treatment_confirmed_at"]:raise BusinessError("本次治疗已确认，不能重新接诊。",409)
        if v["started_at"]:return {"id":vid}
        c.execute("UPDATE visit SET started_at=? WHERE id=?",(now,vid))
        return {"id":vid}
    return mutate(request,user,f"visit.start:{vid}",body,["dentist"],action)


@router.put("/visits/{vid}/draft")
def save_draft(vid:int,body:DraftInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        v=visit_access(c,u,vid,clinical=True)
        if v["treatment_confirmed_at"]:raise BusinessError("已确认的治疗不能覆盖，请使用更正流程。",409)
        if not v["started_at"]:raise BusinessError("请先开始接诊。",409)
        previous=one(c,"SELECT * FROM visit_draft WHERE visit_id=?",(vid,),False)
        revision=previous["revision"] if previous else 0
        if body.expected_revision!=revision:raise BusinessError("治疗草稿已在另一页面更新，请重新载入。",409)
        items=[]
        for item in body.items:
            t=price_for(c,item.treatment_id,v["clinic_id"],now)
            if item.quantity_milli%1000:raise BusinessError("当前目录项目按整数计量，请核对数量。")
            if not re.fullmatch(r"全口|[1-4][1-8]|[5-8][1-5]",item.location):
                raise BusinessError("部位请填写“全口”或有效FDI牙位。")
            items.append({"treatment_id":t["id"],"quantity_milli":item.quantity_milli,
                          "location":item.location,"unit_price_cents":t["unit_price_cents"],
                          "price_id":t["price_id"],"name":t["name"],"unit_name":t["unit_name"]})
        c.execute("""INSERT INTO visit_draft(visit_id,revision,items_json,note,updated_at,operator_id)
            VALUES(?,?,?,?,?,?) ON CONFLICT(visit_id) DO UPDATE SET revision=excluded.revision,
            items_json=excluded.items_json,note=excluded.note,updated_at=excluded.updated_at,operator_id=excluded.operator_id""",
            (vid,revision+1,json.dumps(items,ensure_ascii=False),body.note,now,u["id"]))
        return {"id":vid,"revision":revision+1}
    return mutate(request,user,f"visit.draft:{vid}",body,["dentist"],action)


@router.post("/visits/{vid}/confirm")
def confirm(vid:int,body:ConfirmTreatment,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        v=visit_access(c,u,vid,clinical=True)
        if v["treatment_confirmed_at"]:raise BusinessError("治疗已确认，请刷新查看；更正需保留原版本。",409)
        if not v["started_at"]:raise BusinessError("请先开始接诊。",409)
        p=one(c,"SELECT allergy_reviewed_at FROM patient WHERE id=?",(v["patient_id"],))
        if not p["allergy_reviewed_at"]:raise BusinessError("过敏信息尚未核实，请先完成核对。",409)
        draft=one(c,"SELECT * FROM visit_draft WHERE visit_id=?",(vid,),False)
        if not draft or draft["revision"]!=body.expected_revision:raise BusinessError("请先保存当前草稿；草稿版本可能已变化。",409)
        items=json.loads(draft["items_json"])
        if not items:raise BusinessError("至少确认一项实际实施的治疗。")
        ended=stamp(body.ended_at)
        if ended<v["started_at"] or ended>now:raise BusinessError("治疗结束时间应介于本次开始接诊与当前时间之间。")
        for n,item in enumerate(items,1):
            insert(c,"visit_treatment",visit_id=vid,treatment_id=item["treatment_id"],
                   quantity_milli=item["quantity_milli"],unit_price_cents=item["unit_price_cents"],
                   location=item["location"],performed_at=ended,confirmed_at=now,
                   source_kind="ADDED",logical_line_no=n,change_reason="医生首次确认实际治疗",
                   label_snapshot=item["name"],unit_snapshot=item["unit_name"])
        c.execute("""UPDATE visit SET treatment_ended_at=?,treatment_confirmed_at=?,clinical_note=?,
                     clinical_revision=1 WHERE id=?""",(ended,now,draft["note"],vid))
        return {"id":vid,"clinical_revision":1}
    return mutate(request,user,f"visit.confirm:{vid}",body,["dentist"],action)


@router.post("/visits/{vid}/amend")
def amend(vid:int,body:AmendTreatment,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        v=visit_access(c,u,vid,clinical=True)
        if not v["treatment_confirmed_at"]:raise BusinessError("尚未确认的治疗请修改草稿。",409)
        revision=clinical_revision(c,v)
        if revision!=body.expected_revision:raise BusinessError("该诊疗记录已有新修订，请刷新。",409)
        old=latest_treatments(c,vid)
        if len(body.items)!=len(old) or {x.line_id for x in body.items}!={x["id"] for x in old}:
            raise BusinessError("更正必须基于完整的当前治疗版本，请刷新。",409)
        by_id={x["id"]:x for x in old}
        for item in body.items:
            t=by_id[item.line_id]
            if item.quantity_milli%1000:raise BusinessError("当前项目按整数计量。")
            if item.quantity_milli==t["quantity_milli"] and bool(item.void)==bool(t["is_void"]):continue
            price=t["unit_price_cents"]
            if t["is_void"] and not item.void:
                restored=one(c,"""SELECT unit_price_cents FROM visit_treatment WHERE visit_id=? AND logical_line_no=?
                      AND is_void=0 ORDER BY revision_no DESC LIMIT 1""",(vid,t["logical_line_no"]))
                price=restored["unit_price_cents"]
            insert(c,"visit_treatment",visit_id=vid,treatment_id=t["treatment_id"],
                   quantity_milli=item.quantity_milli,unit_price_cents=0 if item.void else price,
                   performed_at=t["performed_at"],confirmed_at=now,source_kind=t["source_kind"],
                   logical_line_no=t["logical_line_no"],revision_no=t["revision_no"]+1,supersedes_id=t["id"],
                   change_reason=body.reason,location=t["location"],is_void=int(item.void),
                   label_snapshot=t["treatment_name"],unit_snapshot=t["unit_name"])
        # Do not update the original visit's confirmation timestamps: they anchor first issuance.
        insert(c,"clinical_amendment",visit_id=vid,revision=revision,reason=body.reason,note=body.note,
               created_at=now,operator_id=u["id"])
        invoice=one(c,"SELECT issued_at FROM invoice WHERE visit_id=?",(vid,),False)
        if invoice and invoice["issued_at"]:
            c.execute("UPDATE quarter_confirmation SET revenue_checked_at=NULL WHERE quarter_start=?",
                      (quarter_of(invoice["issued_at"]),))
        return {"id":vid,"clinical_revision":revision+1}
    return mutate(request,user,f"visit.amend:{vid}",body,["dentist"],action)
