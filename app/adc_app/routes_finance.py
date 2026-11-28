import json
from datetime import date,datetime,timedelta
from fastapi import APIRouter,Depends,Request
from pydantic import Field
from .common import current_user,mutate
from .db import BusinessError,one,rows,insert,audit
from .security import require_role,require_clinic
from .domain import invoice_access,visit_access,issue_invoice,latest_treatments,quarter_bounds,quarter_of,expected_dentists,ensure_quarter,settings_values,stamp
from .listing import filters,paginate
from .models import InvoiceInput,PaymentInput,RefundInput,VerifyPayment,CostInput,QuarterConfirm,KeyInput,Short

router=APIRouter(prefix="/api")


class StoreTarget(KeyInput):
    receipt_cents: int = Field(gt=0, le=10**12)


class CashHandoff(KeyInput):
    channel: Short
    expected_cents: int
    counted_cents: int = Field(ge=-10**12, le=10**12)
    note: str = Field(default="", max_length=500)


@router.put("/reports/store/target/{clinic_id}/{month}")
def set_store_target(clinic_id:int,month:date,body:StoreTarget,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        require_clinic(u,clinic_id)
        if month.day!=1:
            raise BusinessError("月份请使用当月首日。")
        old=one(c,"SELECT receipt_cents FROM store_month_target WHERE clinic_id=? AND month_start=?",
                (clinic_id,month.isoformat()),False)
        c.execute("""INSERT INTO store_month_target VALUES(?,?,?)
            ON CONFLICT(clinic_id,month_start) DO UPDATE SET receipt_cents=excluded.receipt_cents""",
            (clinic_id,month.isoformat(),body.receipt_cents))
        return {"id":clinic_id,"month":month.isoformat(),"previous":old,"receipt_cents":body.receipt_cents}
    return mutate(request,user,f"store.target:{clinic_id}:{month}",body,["executive"],action)


def handoff_channels(c,clinic_id,day):
    end=day+timedelta(days=1)
    return rows(c,"""SELECT p.channel,
        SUM(CASE WHEN p.direction='RECEIPT' THEN p.amount_cents ELSE 0 END) AS receipt_cents,
        SUM(CASE WHEN p.direction='REFUND' THEN p.amount_cents ELSE 0 END) AS refund_cents
        FROM payment_entry p JOIN invoice i ON i.id=p.invoice_id JOIN visit v ON v.id=i.visit_id
        WHERE v.clinic_id=? AND p.verification='CONFIRMED' AND p.verified_at>=? AND p.verified_at<?
        GROUP BY p.channel ORDER BY p.channel""",(clinic_id,day.isoformat(),end.isoformat()))


@router.get("/cash-handoff/{clinic_id}/{day}")
def cash_handoff(clinic_id:int,day:date,request:Request,user=Depends(current_user)):
    require_role(user,"front","finance","manager")
    require_clinic(user,clinic_id)
    with request.app.state.db.read() as c:
        history=rows(c,"""SELECT h.*,a.display_name FROM cash_handoff h
            JOIN operator_account a ON a.id=h.operator_id
            WHERE h.clinic_id=? AND h.business_day=? ORDER BY h.id DESC""",(clinic_id,day.isoformat()))
        return {"channels":handoff_channels(c,clinic_id,day),"history":history}


@router.post("/cash-handoff/{clinic_id}/{day}")
def save_cash_handoff(clinic_id:int,day:date,body:CashHandoff,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        require_clinic(u,clinic_id)
        if day.isoformat()>now[:10]:
            raise BusinessError("不能对未来日期交班。")
        channel=next((row for row in handoff_channels(c,clinic_id,day) if row["channel"]==body.channel),None)
        if channel is None:
            raise BusinessError("当前日期没有该支付方式的已核资金流水。")
        expected=channel["receipt_cents"]-channel["refund_cents"]
        if expected!=body.expected_cents:
            raise BusinessError("账面金额已变化，请刷新后重新核对。",409)
        if expected!=body.counted_cents and not body.note:
            raise BusinessError("请填写差额原因。")
        identifier=insert(c,"cash_handoff",clinic_id=clinic_id,business_day=day.isoformat(),channel=body.channel,
                          expected_cents=expected,counted_cents=body.counted_cents,note=body.note,
                          operator_id=u["id"],created_at=now)
        return {"id":identifier}
    return mutate(request,user,f"cash.handoff:{clinic_id}:{day}",body,["front","finance"],action)


def needs_reissue(c,invoice):
    current={r["visit_treatment_id"] for r in c.execute("SELECT visit_treatment_id FROM invoice_line WHERE version_id=?",(invoice["current_version_id"],))}
    actual={r["id"] for r in latest_treatments(c,invoice["visit_id"])}
    return current!=actual


@router.get("/billing")
def billing_queue(request:Request,clinic_id:int,q:str="",date_from:date|None=None,date_to:date|None=None,
                  state:str="all",page:int|None=None,page_size:int=20,user=Depends(current_user)):
    require_role(user,"front","finance")
    require_clinic(user,clinic_id)
    if state not in ("all","unissued","unpaid","paid","reissue"):raise BusinessError("无效结算状态。")
    with request.app.state.db.read() as c:
        where="v.clinic_id=? AND v.treatment_confirmed_at IS NOT NULL"
        args=[clinic_id]
        where=filters(where,args,q,["p.name","p.patient_no","v.visit_no","i.invoice_no"],"v.treatment_confirmed_at",date_from,date_to)
        reissue="""EXISTS(SELECT 1 FROM visit_treatment t WHERE t.visit_id=v.id AND t.confirmed_at IS NOT NULL
          AND NOT EXISTS(SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id)
          AND NOT EXISTS(SELECT 1 FROM invoice_line l WHERE l.version_id=i.current_version_id AND l.visit_treatment_id=t.id))"""
        if state=="unissued":where+=" AND i.id IS NULL"
        if state=="reissue":where+=" AND i.id IS NOT NULL AND "+reissue
        if state in ("unpaid","paid"):
            where+=" AND i.id IS NOT NULL AND NOT "+reissue+" AND b.outstanding_cents"+(">0" if state=="unpaid" else "=0")
        sql="""SELECT v.id AS visit_id,v.visit_no,v.patient_id,v.dentist_id,v.treatment_confirmed_at,
           p.name AS patient_name,p.patient_no,d.name AS dentist_name,i.id AS invoice_id,i.invoice_no,
           i.current_version_id,b.total_cents,b.outstanding_cents,b.net_received_cents
           FROM visit v JOIN patient p ON p.id=v.patient_id JOIN dentist d ON d.id=v.dentist_id
           LEFT JOIN invoice i ON i.visit_id=v.id LEFT JOIN v_invoice_balance b ON b.invoice_id=i.id WHERE """+where
        data=paginate(c,sql,args,page,page_size,"v.treatment_confirmed_at DESC,v.id DESC") if page is not None else None
        result=data["items"] if data else rows(c,sql+" ORDER BY v.treatment_confirmed_at DESC,v.id DESC LIMIT 200",args)
        for x in result:
            x["latest_treatment_total_cents"]=sum(t["subtotal_cents"] for t in latest_treatments(c,x["visit_id"]))
            x["needs_reissue"]=bool(x["invoice_id"]) and needs_reissue(c,{"visit_id":x["visit_id"],"current_version_id":x["current_version_id"]})
        return data if data is not None else result


@router.post("/visits/{vid}/invoice")
def issue(vid:int,body:InvoiceInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        visit_access(c,u,vid)
        return issue_invoice(c,vid,u["id"],now,body.reason)
    return mutate(request,user,f"invoice.issue:{vid}",body,["front","finance"],action)


@router.get("/billing/visits/{vid}")
def preview_invoice(vid:int,request:Request,user=Depends(current_user)):
    require_role(user,"front","finance")
    with request.app.state.db.read() as c:
        v=visit_access(c,user,vid)
        if not v["treatment_confirmed_at"]:raise BusinessError("治疗尚未确认，不能生成结算预览。",409)
        existing=one(c,"SELECT id FROM invoice WHERE visit_id=?",(vid,),False)
        lines=latest_treatments(c,vid)
        total=sum(t["subtotal_cents"] for t in lines)
        return {"id":existing["id"] if existing else None,"visit_id":vid,"invoice_no":"待正式出单",
                "patient":one(c,"SELECT id,patient_no,name,phone,billing_address FROM patient WHERE id=?",(v["patient_id"],)),
                "dentist_name":one(c,"SELECT name FROM dentist WHERE id=?",(v["dentist_id"],))["name"],
                "clinic_name":one(c,"SELECT name FROM clinic WHERE id=?",(v["clinic_id"],))["name"],
                "lines":lines,"versions":[],"payments":[],"needs_reissue":False,
                "balance":{"total_cents":total,"receipts_cents":0,"refunds_cents":0,"net_received_cents":0,"outstanding_cents":total},
                "treatment_confirmed_at":v["treatment_confirmed_at"],"latest_treatment_total_cents":total}


@router.get("/invoices/{iid}")
def invoice_detail(iid:int,request:Request,user=Depends(current_user)):
    with request.app.state.db.read() as c:
        i=invoice_access(c,user,iid)
        i["balance"]=one(c,"SELECT * FROM v_invoice_balance WHERE invoice_id=?",(iid,))
        i["patient"]=one(c,"SELECT id,patient_no,name,phone,billing_address FROM patient WHERE id=?",(i["patient_id"],))
        i["dentist_name"]=one(c,"SELECT name FROM dentist WHERE id=?",(i["dentist_id"],))["name"]
        i["clinic_name"]=one(c,"SELECT name FROM clinic WHERE id=?",(i["clinic_id"],))["name"]
        i["lines"]=rows(c,"SELECT * FROM invoice_line WHERE version_id=? ORDER BY line_no",(i["current_version_id"],))
        i["payments"]=rows(c,"""SELECT p.*,a.display_name AS operator_name,
             COALESCE((SELECT SUM(r.amount_cents) FROM payment_entry r WHERE r.original_entry_id=p.id AND r.verification='CONFIRMED'),0) AS refunded_cents
             FROM payment_entry p JOIN operator_account a ON a.id=p.operator_id WHERE p.invoice_id=? ORDER BY p.id DESC""",(iid,))
        i["versions"]=rows(c,"""SELECT v.*,a.display_name AS operator_name FROM invoice_version v
               JOIN operator_account a ON a.id=v.operator_id WHERE invoice_id=? ORDER BY version_no DESC""",(iid,))
        for v in i["versions"]:
            v["lines"]=rows(c,"SELECT * FROM invoice_line WHERE version_id=? ORDER BY line_no",(v["id"],))
        i["needs_reissue"]=needs_reissue(c,i)
        i["latest_treatment_total_cents"]=sum(t["subtotal_cents"] for t in latest_treatments(c,i["visit_id"]))
        return i


@router.post("/invoices/{iid}/payments")
def payment(iid:int,body:PaymentInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        i=invoice_access(c,u,iid)
        if needs_reissue(c,i):raise BusinessError("治疗已有更正，请先更新结算版本后收款。",409)
        balance=one(c,"SELECT * FROM v_invoice_balance WHERE invoice_id=?",(iid,))
        if body.amount_cents>balance["outstanding_cents"]:raise BusinessError("收款金额超过当前未收余额。",409)
        pid=insert(c,"payment_entry",invoice_id=iid,direction="RECEIPT",amount_cents=body.amount_cents,
               channel=body.channel,evidence_no=body.evidence_no,occurred_at=now,
               verified_at=now if body.confirmed else None,verification="CONFIRMED" if body.confirmed else "PENDING",
               request_key=body.request_key,operator_id=u["id"])
        return {"id":pid,"invoice_id":iid}
    return mutate(request,user,f"payment.receipt:{iid}",body,["front","finance"],action)


@router.post("/invoices/{iid}/refunds")
def refund(iid:int,body:RefundInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        invoice_access(c,u,iid)
        original=one(c,"SELECT * FROM payment_entry WHERE id=? AND invoice_id=?",(body.original_entry_id,iid))
        if original["direction"]!="RECEIPT" or original["verification"]!="CONFIRMED":
            raise BusinessError("退款必须关联同一结算单的已核收款。",409)
        pid=insert(c,"payment_entry",invoice_id=iid,direction="REFUND",original_entry_id=body.original_entry_id,
               amount_cents=body.amount_cents,channel=body.channel,evidence_no=body.evidence_no,occurred_at=now,
               verified_at=now if body.confirmed else None,verification="CONFIRMED" if body.confirmed else "PENDING",
               request_key=body.request_key,operator_id=u["id"],memo=body.reason)
        return {"id":pid,"invoice_id":iid}
    return mutate(request,user,f"payment.refund:{iid}",body,["finance"],action)


@router.post("/payments/{pid}/verify")
def verify(pid:int,body:VerifyPayment,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        p=one(c,"SELECT * FROM payment_entry WHERE id=?",(pid,))
        i=invoice_access(c,u,p["invoice_id"])
        if p["direction"]=="REFUND":require_role(u,"finance")
        if p["verification"]!="PENDING":raise BusinessError("该资金记录已完成核验，不能再次覆盖。",409)
        if body.outcome=="CONFIRMED" and p["direction"]=="RECEIPT" and needs_reissue(c,i):
            raise BusinessError("治疗已更正，请先更新结算后核验收款。",409)
        c.execute("UPDATE payment_entry SET verification=?,verified_at=?,memo=? WHERE id=?",
                  (body.outcome,now if body.outcome=="CONFIRMED" else None,p["memo"]+"\n核验："+body.reason,pid))
        return {"id":pid,"invoice_id":p["invoice_id"]}
    return mutate(request,user,f"payment.verify:{pid}",body,["front","finance"],action)


def full_chain_access(c,user):
    require_role(user,"finance","executive")
    all_ids={r[0] for r in c.execute("SELECT id FROM clinic")}
    if not all_ids.issubset(set(user["clinic_ids"])):
        raise BusinessError("全链季度核算需要全部门诊的授权。",403)


def pending_income(c,start,end):
    unissued=c.execute("""SELECT COUNT(*) FROM visit v WHERE v.treatment_confirmed_at>=? AND v.treatment_confirmed_at<?
        AND NOT EXISTS(SELECT 1 FROM invoice i WHERE i.visit_id=v.id AND i.issued_at IS NOT NULL)""",(start,end)).fetchone()[0]
    revisions=c.execute("""SELECT COUNT(*) FROM invoice i WHERE i.issued_at>=? AND i.issued_at<? AND i.voided_at IS NULL
        AND EXISTS(SELECT 1 FROM visit_treatment t WHERE t.visit_id=i.visit_id
        AND NOT EXISTS(SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id)
        AND NOT EXISTS(SELECT 1 FROM invoice_line l WHERE l.version_id=i.current_version_id AND l.visit_treatment_id=t.id))""",
        (start,end)).fetchone()[0]
    return unissued+revisions


@router.get("/costs")
def costs(request:Request,quarter:date,user=Depends(current_user)):
    require_role(user,"finance","executive")
    start,_=quarter_bounds(quarter)
    with request.app.state.db.read() as c:
        data=rows(c,"""SELECT c.*,k.name AS clinic_name FROM cost_source c JOIN clinic k ON k.id=c.clinic_id
             WHERE c.quarter_start=? AND c.clinic_id IN (%s) ORDER BY c.id DESC""" %
             ",".join("?"*len(user["clinic_ids"])),[start,*user["clinic_ids"]])
        for item in data:
            item["allocations"]=rows(c,"""SELECT a.*,d.name AS dentist_name FROM cost_allocation a
                                          JOIN dentist d ON d.id=a.dentist_id WHERE a.cost_id=?""",(item["id"],))
        return data


def write_cost(c,u,now,body,cost_id=None):
    require_clinic(u,body.clinic_id)
    start,end=quarter_bounds(body.quarter_start)
    if not start<=body.occurred_on.isoformat()<end:raise BusinessError("成本发生日期不属于所选季度。")
    if body.occurred_on.isoformat()>now[:10]:raise BusinessError("不能把未来费用登记为已发生成本。")
    if len({a.dentist_id for a in body.allocations})!=len(body.allocations):
        raise BusinessError("同一来源不能重复列出同一位医生。")
    if sum(a.amount_cents for a in body.allocations)!=body.amount_cents:
        raise BusinessError("各医生分摊金额合计必须等于成本来源金额。")
    for a in body.allocations:one(c,"SELECT id FROM dentist WHERE id=?",(a.dentist_id,))
    values=dict(clinic_id=body.clinic_id,cost_kind=body.cost_kind,quarter_start=start,
                occurred_on=body.occurred_on.isoformat(),source_reference=body.source_reference,
                amount_cents=body.amount_cents,verified_at=now if body.verified else None,operator_id=u["id"])
    if cost_id:
        old=one(c,"SELECT * FROM cost_source WHERE id=?",(cost_id,))
        require_clinic(u,old["clinic_id"])
        old["allocations"]=rows(c,"SELECT * FROM cost_allocation WHERE cost_id=?",(cost_id,))
        c.execute("DELETE FROM cost_allocation WHERE cost_id=?",(cost_id,))
        c.execute("UPDATE cost_source SET "+",".join(k+"=?" for k in values)+" WHERE id=?",[*values.values(),cost_id])
        audit(c,u,"cost.changed","cost",cost_id,{"before":old,"after":body.model_dump(mode="json",exclude={"request_key"})},now,body.clinic_id)
    else:cost_id=insert(c,"cost_source",**values)
    for a in body.allocations:
        insert(c,"cost_allocation",cost_id=cost_id,dentist_id=a.dentist_id,amount_cents=a.amount_cents,basis=a.basis,
               verified_at=now if body.verified else None,operator_id=u["id"])
    return {"id":cost_id}


@router.post("/costs")
def add_cost(body:CostInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,"cost.create",body,["finance"],lambda c,u,n:write_cost(c,u,n,body))


@router.put("/costs/{cid}")
def edit_cost(cid:int,body:CostInput,request:Request,user=Depends(current_user)):
    return mutate(request,user,f"cost.update:{cid}",body,["finance"],lambda c,u,n:write_cost(c,u,n,body,cid))


@router.get("/reports/store")
def store_report(request:Request,clinic_id:int,user=Depends(current_user)):
    require_role(user,"manager")
    require_clinic(user,clinic_id)
    db=request.app.state.db
    with db.read() as c:
        return store_metrics(c,clinic_id,db.settings.stamp())


@router.get("/reports/group")
def group_report(request:Request,user=Depends(current_user)):
    require_role(user,"executive")
    db=request.app.state.db
    with db.read() as c:
        clinics=rows(c,"SELECT id,name FROM clinic ORDER BY id")
        now=db.settings.stamp()
        stores=[{"id":clinic["id"],"name":clinic["name"],**store_metrics(c,clinic["id"],now)}
                for clinic in clinics if clinic["id"] in user["clinic_ids"]]
    return {"as_of":now,"stores":stores}


@router.get("/reports/store/follow-up")
def store_follow_up(request:Request,clinic_id:int,user=Depends(current_user)):
    require_role(user,"manager","executive")
    require_clinic(user,clinic_id)
    db=request.app.state.db
    with db.read() as c:
        now=db.settings.now()
        cutoff=stamp(now-timedelta(minutes=settings_values(c)["no_show_grace_minutes"]))
        return rows(c,"""SELECT 'overdue' AS kind, '预约 #'||a.id AS reference, a.ends_at AS since
            FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id
            WHERE s.clinic_id=? AND a.booking_state='CONFIRMED' AND a.ends_at<=?
            UNION ALL
            SELECT 'unbilled',v.visit_no,v.treatment_confirmed_at FROM visit v
            WHERE v.clinic_id=? AND v.treatment_confirmed_at IS NOT NULL
            AND NOT EXISTS(SELECT 1 FROM invoice i WHERE i.visit_id=v.id AND i.issued_at IS NOT NULL AND i.voided_at IS NULL)
            UNION ALL
            SELECT 'pending_payments',i.invoice_no||' / 流水 #'||p.id,p.occurred_at
            FROM payment_entry p JOIN invoice i ON i.id=p.invoice_id JOIN visit v ON v.id=i.visit_id
            WHERE v.clinic_id=? AND p.verification='PENDING'
            ORDER BY since LIMIT 100""",(clinic_id,cutoff,clinic_id,clinic_id))


def store_metrics(c,clinic_id,now):
    start=now[:7]+"-01"
    today=date.fromisoformat(now[:10])
    days=[(today-timedelta(days=offset)).isoformat() for offset in range(13,-1,-1)]
    billed=one(c,"""SELECT COUNT(*) AS invoice_count, COALESCE(SUM(b.total_cents),0) AS billed_cents
        FROM v_invoice_balance b JOIN invoice i ON i.id=b.invoice_id JOIN visit v ON v.id=i.visit_id
        WHERE v.clinic_id=? AND i.issued_at>=? AND i.issued_at<=?""",(clinic_id,start,now))
    cash=one(c,"""SELECT
        COALESCE(SUM(CASE WHEN p.direction='RECEIPT' THEN p.amount_cents ELSE 0 END),0) AS receipt_cents,
        COALESCE(SUM(CASE WHEN p.direction='REFUND' THEN p.amount_cents ELSE 0 END),0) AS refund_cents
        FROM payment_entry p JOIN invoice i ON i.id=p.invoice_id JOIN visit v ON v.id=i.visit_id
        WHERE v.clinic_id=? AND p.verification='CONFIRMED' AND p.verified_at>=? AND p.verified_at<=?""",
        (clinic_id,start,now))
    visits=c.execute("SELECT COUNT(*) FROM visit WHERE clinic_id=? AND arrived_at>=? AND arrived_at<=?",
                     (clinic_id,start,now)).fetchone()[0]
    outstanding=c.execute("""SELECT COALESCE(SUM(b.outstanding_cents),0) FROM v_invoice_balance b
        JOIN visit v ON v.id=b.visit_id WHERE v.clinic_id=? AND b.outstanding_cents>0""",(clinic_id,)).fetchone()[0]
    daily_visits=dict(c.execute("""SELECT substr(arrived_at,1,10),COUNT(*) FROM visit
        WHERE clinic_id=? AND arrived_at BETWEEN ? AND ? GROUP BY substr(arrived_at,1,10)""",
        (clinic_id,days[0],now)).fetchall())
    daily_cash=dict(c.execute("""SELECT substr(p.verified_at,1,10),SUM(p.amount_cents)
        FROM payment_entry p JOIN invoice i ON i.id=p.invoice_id JOIN visit v ON v.id=i.visit_id
        WHERE v.clinic_id=? AND p.direction='RECEIPT' AND p.verification='CONFIRMED'
        AND p.verified_at BETWEEN ? AND ? GROUP BY substr(p.verified_at,1,10)""",
        (clinic_id,days[0],now)).fetchall())
    cutoff=stamp(datetime.fromisoformat(now)-timedelta(minutes=settings_values(c)["no_show_grace_minutes"]))
    overdue=c.execute("""SELECT COUNT(*) FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id
        WHERE s.clinic_id=? AND a.booking_state='CONFIRMED' AND a.ends_at<=?""",(clinic_id,cutoff)).fetchone()[0]
    pending_payments=c.execute("""SELECT COUNT(*) FROM payment_entry p JOIN invoice i ON i.id=p.invoice_id
        JOIN visit v ON v.id=i.visit_id WHERE v.clinic_id=? AND p.verification='PENDING'""",(clinic_id,)).fetchone()[0]
    unbilled=c.execute("""SELECT COUNT(*) FROM visit v WHERE v.clinic_id=? AND v.treatment_confirmed_at IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM invoice i WHERE i.visit_id=v.id AND i.issued_at IS NOT NULL AND i.voided_at IS NULL)""",
        (clinic_id,)).fetchone()[0]
    previous_end=today.replace(day=1)
    previous_start=(previous_end-timedelta(days=1)).replace(day=1)
    comparison_end=min(previous_start+timedelta(days=today.day-1),previous_end)
    previous_cutoff=comparison_end.isoformat()+now[10:] if comparison_end<previous_end else previous_end.isoformat()
    previous_visits=c.execute("""SELECT COUNT(*) FROM visit WHERE clinic_id=? AND arrived_at>=? AND arrived_at<?""",
        (clinic_id,previous_start.isoformat(),previous_cutoff)).fetchone()[0]
    previous_receipts=c.execute("""SELECT COALESCE(SUM(p.amount_cents),0) FROM payment_entry p
        JOIN invoice i ON i.id=p.invoice_id JOIN visit v ON v.id=i.visit_id
        WHERE v.clinic_id=? AND p.verification='CONFIRMED' AND p.direction='RECEIPT'
        AND p.verified_at>=? AND p.verified_at<?""",(clinic_id,previous_start.isoformat(),previous_cutoff)).fetchone()[0]
    trend=[{"day":day,"visits":daily_visits.get(day,0),"receipt_cents":daily_cash.get(day,0)} for day in days]
    target=one(c,"SELECT receipt_cents FROM store_month_target WHERE clinic_id=? AND month_start=?",(clinic_id,start),False)
    return {"as_of":now,"month_start":start,"visits":visits,"outstanding_cents":outstanding,**billed,**cash,
            "target_receipt_cents":target["receipt_cents"] if target else None,
            "trend":trend,"comparison":{"visits":previous_visits,"receipt_cents":previous_receipts},"follow_up":{"overdue":overdue,"pending_payments":pending_payments,"unbilled":unbilled}}


@router.get("/reports/quarter")
def report(request:Request,quarter:date,user=Depends(current_user)):
    with request.app.state.db.read() as c:
        result=quarter_report(c,user,quarter,request.app.state.db.settings.stamp())
        archives=rows(c,"""SELECT r.id,r.confirmed_at,a.display_name,r.snapshot_json
            FROM quarter_report_archive r JOIN operator_account a ON a.id=r.operator_id
            WHERE r.quarter_start=? ORDER BY r.id DESC LIMIT 20""",(result["quarter_start"],))
        for archive in archives:
            snapshot=json.loads(archive.pop("snapshot_json"))
            for field in ("revenue_cents","net_profit_cents","fund_cents"):
                archive[field]=snapshot[field]
        return {**result,"archives":archives}


def quarter_report(c,user,quarter,now):
    start,end=quarter_bounds(quarter)
    full_chain_access(c,user)
    expected=expected_dentists(c,start)
    result=[]
    for d in expected:
        revenue=c.execute("""SELECT COALESCE(SUM(r.total_cents),0) FROM invoice i JOIN invoice_version r ON r.id=i.current_version_id
              JOIN visit v ON v.id=i.visit_id WHERE v.dentist_id=? AND i.issued_at>=? AND i.issued_at<? AND i.voided_at IS NULL""",(d["id"],start,end)).fetchone()[0]
        cost=one(c,"""SELECT COALESCE(SUM(CASE WHEN s.cost_kind='SUPPLIES' THEN a.amount_cents ELSE 0 END),0) AS supplies_cents,
           COALESCE(SUM(CASE WHEN s.cost_kind='OPERATING' THEN a.amount_cents ELSE 0 END),0) AS operating_cents
           FROM cost_allocation a JOIN cost_source s ON s.id=a.cost_id
           WHERE a.dentist_id=? AND s.quarter_start=? AND a.verified_at IS NOT NULL AND s.verified_at IS NOT NULL""",(d["id"],start))
        q=one(c,"SELECT * FROM quarter_confirmation WHERE dentist_id=? AND quarter_start=?",(d["id"],start),False)
        complete=bool(q and q["revenue_checked_at"] and q["supplies_checked_at"] and q["operating_checked_at"])
        result.append({**d,"revenue_cents":revenue,**cost,"checked":complete,
                       "net_profit_cents":revenue-cost["supplies_cents"]-cost["operating_cents"] if complete else None})
    pending=c.execute("""SELECT COUNT(*) FROM cost_source s WHERE s.quarter_start=? AND
       (s.verified_at IS NULL OR EXISTS(SELECT 1 FROM cost_allocation a WHERE a.cost_id=s.id AND a.verified_at IS NULL)
       OR s.amount_cents<>(SELECT COALESCE(SUM(a.amount_cents),0) FROM cost_allocation a WHERE a.cost_id=s.id))""",(start,)).fetchone()[0]
    unsettled=pending_income(c,start,end)
    complete=bool(result) and not pending and not unsettled and all(r["checked"] for r in result)
    net=sum(r["net_profit_cents"] for r in result) if complete else None
    fund=(max(net,0)+5)//10 if complete else None
    receipts=one(c,"""SELECT COALESCE(SUM(b.net_received_cents),0) AS net_received_cents,
           COALESCE(SUM(b.outstanding_cents),0) AS outstanding_cents FROM v_invoice_balance b
           JOIN invoice i ON i.id=b.invoice_id WHERE i.issued_at>=? AND i.issued_at<?""",(start,end))
    booking_stats=rows(c,"""SELECT k.id AS clinic_id,k.name AS clinic_name,
       SUM(CASE WHEN a.booking_state='ARRIVED' THEN 1 ELSE 0 END) AS arrived,
       SUM(CASE WHEN a.booking_state='NO_SHOW' THEN 1 ELSE 0 END) AS no_show,
       SUM(CASE WHEN a.booking_state='CANCELLED' AND e.initiator='PATIENT' THEN 1 ELSE 0 END) AS patient_cancel,
       SUM(CASE WHEN a.booking_state='CANCELLED' AND e.initiator='CLINIC' THEN 1 ELSE 0 END) AS clinic_cancel,
       SUM(CASE WHEN a.booking_state='CONFIRMED' THEN 1 ELSE 0 END) AS unresolved
       FROM clinic k LEFT JOIN dentist_schedule s ON s.clinic_id=k.id LEFT JOIN appointment a
       ON a.schedule_id=s.id AND a.starts_at>=? AND a.starts_at<? AND a.ends_at<=?
       LEFT JOIN appointment_event e ON e.appointment_id=a.id GROUP BY k.id ORDER BY k.id""",
       (start,end,now))
    for x in booking_stats:
        x["denominator"]=x["arrived"]+x["no_show"]+x["patient_cancel"]
        x["patient_cancel_rate"]=x["patient_cancel"]/x["denominator"] if x["denominator"] else None
        x["no_show_rate"]=x["no_show"]/x["denominator"] if x["denominator"] else None
    adjustments=rows(c,"""WITH versions AS (
        SELECT i.invoice_no,k.name AS clinic_name,i.issued_at,r.confirmed_at AS changed_at,
               r.version_no,r.reason,r.total_cents AS after_cents,
               LAG(r.total_cents) OVER (PARTITION BY i.id ORDER BY r.version_no) AS before_cents
        FROM invoice i JOIN invoice_version r ON r.invoice_id=i.id AND r.confirmed_at IS NOT NULL
        JOIN visit v ON v.id=i.visit_id JOIN clinic k ON k.id=v.clinic_id
        WHERE i.issued_at>=? AND i.issued_at<?
    )
    SELECT invoice_no,clinic_name,issued_at,changed_at,reason,before_cents,after_cents
      FROM versions WHERE before_cents IS NOT NULL AND changed_at>=?
    UNION ALL
    SELECT i.invoice_no,k.name,i.issued_at,i.voided_at,'账单作废',r.total_cents,0
      FROM invoice i JOIN invoice_version r ON r.id=i.current_version_id
      JOIN visit v ON v.id=i.visit_id JOIN clinic k ON k.id=v.clinic_id
      WHERE i.issued_at>=? AND i.issued_at<? AND i.voided_at>=?
    ORDER BY changed_at,invoice_no""",(start,end,end,start,end,end))
    for adjustment in adjustments:
        adjustment["delta_cents"]=adjustment["after_cents"]-adjustment["before_cents"]
    revenue=sum(x["revenue_cents"] for x in result)
    delta=sum(x["delta_cents"] for x in adjustments)
    return {"quarter_start":start,"rows":result,"complete":complete,"pending_cost_sources":pending,"pending_income_records":unsettled,
            "revenue_cents":revenue,"supplies_cents":sum(x["supplies_cents"] for x in result),
            "quarter_end_revenue_cents":revenue-delta if now>=end else None,
            "post_quarter_adjustments":adjustments,"post_quarter_delta_cents":delta,
            "operating_cents":sum(x["operating_cents"] for x in result),"net_profit_cents":net,
            "fund_cents":fund,**receipts,"appointment_stats":booking_stats,
            "fund_policy":"净利润为负时本期不提取基金；个人分配另行办理。"}

@router.post("/reports/quarter/{quarter}/confirm")
def confirm_quarter(quarter:date,body:QuarterConfirm,request:Request,user=Depends(current_user)):
    start,end=quarter_bounds(quarter)
    def action(c,u,now):
        full_chain_access(c,u)
        if start>now[:10]:raise BusinessError("该季度尚未开始，不能办理来源核对。")
        ensure_quarter(c,start,u["id"])
        if pending_income(c,start,end):
            raise BusinessError("仍有已确认治疗未出单，或治疗更正尚未更新结算，请先处理收入依据。",409)
        incomplete=c.execute("""SELECT COUNT(*) FROM cost_source s WHERE s.quarter_start=? AND
           (s.verified_at IS NULL OR EXISTS(SELECT 1 FROM cost_allocation a WHERE a.cost_id=s.id AND a.verified_at IS NULL)
           OR s.amount_cents<>(SELECT COALESCE(SUM(a.amount_cents),0) FROM cost_allocation a WHERE a.cost_id=s.id))""",(start,)).fetchone()[0]
        if incomplete:raise BusinessError("仍有未核实或未完整分摊的成本来源，不能完成季度核对。",409)
        c.execute("""UPDATE quarter_confirmation SET revenue_checked_at=?,supplies_checked_at=?,operating_checked_at=?,operator_id=?
                     WHERE quarter_start=?""",(now,now,now,u["id"],start))
        if now>=end:
            snapshot=quarter_report(c,u,quarter,now)
            if snapshot["complete"]:
                insert(c,"quarter_report_archive",quarter_start=start,confirmed_at=now,operator_id=u["id"],
                       snapshot_json=json.dumps(snapshot,ensure_ascii=False))
        return {"id":start,"dentist_count":len(expected_dentists(c,start))}
    return mutate(request,user,f"quarter.confirm:{start}",body,["finance"],action)
