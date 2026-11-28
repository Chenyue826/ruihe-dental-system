import json
from datetime import datetime, timedelta, date
from .db import BusinessError, one, rows, insert
from .security import require_clinic, require_role


def stamp(value):
    if value.tzinfo:
        raise BusinessError("请使用门诊北京时间，不要附加其他时区。")
    return value.strftime("%Y-%m-%d %H:%M:%S")


def quarter_of(value):
    d = date.fromisoformat(str(value)[:10])
    return date(d.year, (d.month - 1) // 3 * 3 + 1, 1).isoformat()


def quarter_bounds(value):
    d = date.fromisoformat(str(value))
    if d.day != 1 or d.month not in (1, 4, 7, 10):
        raise BusinessError("季度起始日须为1、4、7、10月的1日。")
    end = date(d.year + 1, 1, 1) if d.month == 10 else date(d.year, d.month + 3, 1)
    return d.isoformat(), end.isoformat()


def settings_values(c):
    return {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key,value FROM app_setting")}


def price_for(c, treatment_id, clinic_id, at):
    t = one(c, "SELECT * FROM treatment_definition WHERE id=? AND active=1", (treatment_id,))
    p = one(c, """SELECT * FROM treatment_price WHERE treatment_id=? AND (clinic_id=? OR clinic_id IS NULL)
        AND effective_at<=? ORDER BY (clinic_id IS NOT NULL) DESC,effective_at DESC,id DESC LIMIT 1""",
            (treatment_id, clinic_id, at))
    return {**t, "unit_price_cents": p["unit_price_cents"], "price_id": p["id"]}


def patient_access(c, user, patient_id):
    require_role(user, "front", "dentist")
    p = one(c, "SELECT * FROM patient WHERE id=?", (patient_id,))
    if user["role"] == "dentist":
        marks = ",".join("?" * len(user["clinic_ids"]))
        allowed = c.execute("""SELECT 1 FROM visit WHERE patient_id=? AND dentist_id=? AND clinic_id IN ("""+marks+""")
             UNION SELECT 1 FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id
             WHERE a.patient_id=? AND s.dentist_id=? AND s.clinic_id IN ("""+marks+""") LIMIT 1""",
             [patient_id, user["dentist_id"], *user["clinic_ids"], patient_id, user["dentist_id"], *user["clinic_ids"]]).fetchone()
    else:
        allowed = c.execute("SELECT 1 FROM patient_clinic WHERE patient_id=? AND clinic_id IN (%s)" %
                            ",".join("?" * len(user["clinic_ids"])), [patient_id, *user["clinic_ids"]]).fetchone()
    if not allowed:
        raise BusinessError("该患者不在当前接诊或门诊授权范围内。", 404)
    return p


def visit_access(c, user, visit_id, clinical=False, write=False):
    v = one(c, "SELECT * FROM visit WHERE id=?", (visit_id,))
    require_clinic(user, v["clinic_id"])
    if clinical:
        require_role(user, "dentist")
        if v["dentist_id"] != user["dentist_id"]:
            raise BusinessError("仅本次接诊医生可查看或处理该诊疗记录。", 403)
    else:
        require_role(user, "front", "finance", "dentist")
        if user["role"] == "dentist" and v["dentist_id"] != user["dentist_id"]:
            raise BusinessError("该就诊不属于当前医生。", 403)
    return v


def invoice_access(c, user, invoice_id):
    require_role(user, "front", "finance")
    i = one(c, """SELECT i.*,v.clinic_id,v.dentist_id,v.patient_id FROM invoice i
                  JOIN visit v ON v.id=i.visit_id WHERE i.id=?""", (invoice_id,))
    require_clinic(user, i["clinic_id"])
    return i


def latest_treatments(c, visit_id):
    return rows(c, """SELECT t.*,COALESCE(NULLIF(t.label_snapshot,''),d.name) AS treatment_name,
        COALESCE(NULLIF(t.unit_snapshot,''),d.unit_name) AS unit_name,
        CAST((t.quantity_milli*t.unit_price_cents+500)/1000 AS INTEGER) AS subtotal_cents
        FROM visit_treatment t JOIN treatment_definition d ON d.id=t.treatment_id
        WHERE t.visit_id=? AND NOT EXISTS(SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id)
        ORDER BY t.logical_line_no""", (visit_id,))


def issue_invoice(c, visit_id, operator_id, now, reason):
    v = one(c, "SELECT * FROM visit WHERE id=?", (visit_id,))
    if not v["treatment_confirmed_at"]:
        raise BusinessError("医生尚未确认治疗，不能出单。", 409)
    treatments = latest_treatments(c, visit_id)
    if not treatments:
        raise BusinessError("没有可结算的治疗明细。", 409)
    old = one(c, "SELECT * FROM invoice WHERE visit_id=?", (visit_id,), False)
    total = sum(t["subtotal_cents"] for t in treatments)
    if old and old["current_version_id"]:
        balance = one(c, "SELECT * FROM v_invoice_balance WHERE invoice_id=?", (old["id"],))
        if total < balance["net_received_cents"]:
            diff = (balance["net_received_cents"] - total) / 100
            raise BusinessError(f"更正后应收低于已核净收款，请财务先退差额 {diff:.2f} 元，再确认更正。", 409)
        previous = {r["visit_treatment_id"] for r in c.execute("SELECT visit_treatment_id FROM invoice_line WHERE version_id=?", (old["current_version_id"],))}
        if previous == {t["id"] for t in treatments}:
            return {"id": old["id"], "message": "该治疗版本已出单。"}
    invoice_id = old["id"] if old else insert(c, "invoice", invoice_no="I" + now[:10].replace("-", "") + "-" + str(visit_id).zfill(5),
                                               visit_id=visit_id, operator_id=operator_id)
    version_no = c.execute("SELECT COALESCE(MAX(version_no),0)+1 FROM invoice_version WHERE invoice_id=?", (invoice_id,)).fetchone()[0]
    version_id = insert(c, "invoice_version", invoice_id=invoice_id, version_no=version_no,
                        reason=reason, total_cents=total, operator_id=operator_id)
    for n, t in enumerate(treatments, 1):
        label = ("[已撤销] " if t["is_void"] else "") + t["treatment_name"]
        insert(c, "invoice_line", version_id=version_id, visit_treatment_id=t["id"], line_no=n,
               treatment_name=label, unit_name=t["unit_name"], quantity_milli=t["quantity_milli"],
               unit_price_cents=t["unit_price_cents"], subtotal_cents=t["subtotal_cents"])
    c.execute("UPDATE invoice_version SET confirmed_at=? WHERE id=?", (now, version_id))
    c.execute("UPDATE invoice SET current_version_id=?,issued_at=COALESCE(issued_at,?) WHERE id=?", (version_id, now, invoice_id))
    return {"id": invoice_id, "version_no": version_no, "total_cents": total}


def schedule_for(c, dentist_id, clinic_id, start, end):
    return one(c, """SELECT s.* FROM dentist_schedule s JOIN dentist d ON d.id=s.dentist_id
       WHERE s.dentist_id=? AND s.clinic_id=? AND s.active=1 AND d.active=1
       AND s.starts_at<=? AND s.ends_at>=? ORDER BY s.starts_at LIMIT 1""",
       (dentist_id, clinic_id, start, end), False)


def create_appointment(c, user, payload, now, appointment_id=None, request_key=None):
    clinic_id = payload["clinic_id"]
    require_clinic(user, clinic_id)
    p = patient_access(c, user, payload["patient_id"])
    from .chairs import check_slot
    slot = check_slot(c, clinic_id=clinic_id, dentist_id=payload["dentist_id"],
                      patient_id=p["id"], operatory_id=payload["operatory_id"],
                      chair_id=payload.get("chair_id"), starts_at=payload["starts_at"],
                      duration_minutes=payload["duration_minutes"])
    s, room = slot["schedule"], slot["room"]
    start, end = slot["start"], slot["end"]
    next_id = appointment_id or c.execute("SELECT COALESCE(MAX(id),0)+1 FROM appointment").fetchone()[0]
    insert(c, "appointment", id=next_id, appointment_no="A"+now[:10].replace("-", "")+"-"+str(next_id).zfill(5),
           patient_id=p["id"], schedule_id=s["id"], starts_at=start, ends_at=end,
           chief_complaint=payload["chief_complaint"], special_need=payload.get("special_need", ""),
           request_key=request_key or payload["request_key"], operator_id=user["id"], created_at=now,
           operatory_id=room["id"], chair_id=slot["chair"]["id"])
    c.execute("INSERT OR IGNORE INTO patient_clinic VALUES(?,?)", (p["id"], clinic_id))
    return {"id": next_id}


def expected_dentists(c, quarter):
    start, end = quarter_bounds(quarter)
    return rows(c, """SELECT d.id,d.name FROM dentist d WHERE d.active=1
       OR EXISTS(SELECT 1 FROM visit v WHERE v.dentist_id=d.id AND v.arrived_at>=? AND v.arrived_at<?)
       OR EXISTS(SELECT 1 FROM cost_allocation a JOIN cost_source s ON s.id=a.cost_id WHERE a.dentist_id=d.id AND s.quarter_start=?)
       OR EXISTS(SELECT 1 FROM quarter_confirmation q WHERE q.dentist_id=d.id AND q.quarter_start=?)
       ORDER BY d.id""", (start, end, start, start))


def ensure_quarter(c, quarter, operator_id):
    for d in expected_dentists(c, quarter):
        c.execute("""INSERT OR IGNORE INTO quarter_confirmation(dentist_id,quarter_start,operator_id) VALUES(?,?,?)""",
                  (d["id"], quarter, operator_id))
