import json
from datetime import timedelta
from .db import insert, one
from .security import DEMO_PASSWORD, hash_password
from .domain import create_appointment, issue_invoice, ensure_quarter, quarter_of


def seed(c, cfg):
    now = cfg.stamp()
    today = cfg.now().date()
    sample = today if cfg.now().hour >= 13 else today-timedelta(days=1)
    old_day = sample-timedelta(days=1)
    c.execute("INSERT INTO app_meta VALUES('demo_seed',?)", ("1" if cfg.seed_demo else "0",))
    for key, value in {"cross_clinic_buffer_minutes": 30, "no_show_grace_minutes": 15,
                       "loss_fund_policy": "亏损季度不提取基金；个人奖金不自动分配"}.items():
        insert(c, "app_setting", key=key, value=json.dumps(value, ensure_ascii=False), updated_at=now)
    insert(c, "operator_account", id=1, login_name="admin", display_name="系统管理员")
    insert(c, "auth_profile", account_id=1, role="admin",
           password_hash=hash_password((cfg.demo_password or DEMO_PASSWORD) if cfg.seed_demo else cfg.admin_password))
    clinic_names = ["门店一", "门店二"] if cfg.seed_demo else ["ADC 总部"]
    for i, name in enumerate(clinic_names, 1):
        insert(c, "clinic", id=i, clinic_code=f"GZ{i:02}", name=name,
               postal_address="广东省广州市（课程示例地址）", supervisor_name="示例负责人",
               phone=f"020-0000000{i}", email="", area_m2=180)
        insert(c, "account_clinic", account_id=1, clinic_id=i)
        for j in range(1, 4):
            insert(c, "operatory", id=(i-1)*3+j, clinic_id=i, name=f"{j:02} 诊室")
    for i, name in enumerate(["口腔医学", "牙体牙髓专业"], 1):
        insert(c, "qualification", id=i, qualification_code=f"Q{i:02}", name=name)
    if not cfg.seed_demo:
        return
    for i, name in enumerate(["林知衡", "许静澜", "周启明"], 1):
        insert(c, "dentist", id=i, employee_no=f"D{i:03}", name=name,
               birth_date=f"198{i+3}-05-10", home_address="课程示例地址", phone=f"1380000000{i}", email="")
    for i in (1, 2, 3):
        insert(c, "dentist_qualification", dentist_id=i, qualification_id=1,
               proof_reference=f"DEMO-资格资料-{i}", verified_at=now, verified_by=1,
               changed_at=now, change_reason="课程演示资质")
    accounts = [
        (2, "frontdesk", "李珊", "front", None, [1, 2]),
        (3, "dentist_lin", "林知衡", "dentist", 1, [1, 2]),
        (4, "dentist_xu", "许静澜", "dentist", 2, [1]),
        (5, "finance", "陈宁", "finance", None, [1, 2]),
        (6, "manager", "周婉", "manager", None, [1]),
        (7, "frontdesk_yuexiu", "何悦", "front", None, [2]),
        (8, "executive", "集团总经理", "executive", None, [1, 2]),
    ]
    for i, login, name, role, dentist, clinics in accounts:
        insert(c, "operator_account", id=i, login_name=login, display_name=name)
        insert(c, "auth_profile", account_id=i, role=role, dentist_id=dentist, password_hash=hash_password(cfg.demo_password or DEMO_PASSWORD))
        for cid in clinics:
            insert(c, "account_clinic", account_id=i, clinic_id=cid)
    definitions = [
        ("T001", "口腔检查", "检查", "标准单位", 8000, 20),
        ("T002", "超声洁牙", "预防", "标准单位", 20000, 40),
        ("T003", "牙面抛光", "预防", "标准单位", 8000, 10),
        ("T004", "树脂充填", "修复", "牙", 30000, 45),
        ("T005", "窝沟封闭", "预防", "牙", 12000, 20),
        ("T006", "根管治疗", "牙体牙髓", "标准单位", 60000, 60),
        ("T007", "数字牙片", "检查", "张", 5000, 10),
        ("T008", "修复复查", "复诊", "标准单位", 6000, 20),
    ]
    for i, (code, name, category, unit, price, duration) in enumerate(definitions, 1):
        insert(c, "treatment_definition", id=i, treatment_code=code, name=name, category=category,
               unit_name=unit, duration_minutes=duration)
        insert(c, "treatment_price", treatment_id=i, unit_price_cents=price,
               effective_at=f"{today.year}-01-01 00:00:00", operator_id=1, reason="课程演示价目，可配置")
    for i, name in enumerate(["乳胶", "青霉素", "树脂"], 1):
        insert(c, "allergy", id=i, name=name)
    names = ["林予安", "沈知夏", "秦知远", "陆清和", "许南乔", "陈以宁", "江望舒", "唐初晴"]
    for i, name in enumerate(names, 1):
        insert(c, "patient", id=i, patient_no=f"P2026-{i:04}", name=name, birth_date=f"199{i%7}-05-18",
               billing_address="课程示例账单地址", phone=f"1380000{i:04}", emergency_name="示例联系人",
               emergency_phone=f"1390000{i:04}", sex="男" if i in (3, 4) else "女",
               allergy_reviewed_at=None if i in (2, 6) else now)
        insert(c, "patient_clinic", patient_id=i, clinic_id=2 if i==7 else 1)
    insert(c, "patient_allergy", patient_id=1, allergy_id=1, source="患者自述（演示）", operator_id=2)
    insert(c, "patient_allergy", patient_id=5, allergy_id=2, source="患者自述（演示）", operator_id=2)
    for offset in range(-2, 15):
        day = today+timedelta(days=offset)
        for dentist, clinic, begin, end in [(1,1,"09:00","12:30"),(1,2,"14:00","18:00"),
                                          (2,1,"09:00","12:30"),(2,1,"14:00","18:00"),
                                          (3,2,"09:00","12:30"),(3,1,"14:00","18:00")]:
            insert(c, "dentist_schedule", dentist_id=dentist, clinic_id=clinic,
                   starts_at=f"{day} {begin}:00", ends_at=f"{day} {end}:00",
                   operator_id=6, changed_at=now)
    from .chairs import upgrade_chairs
    upgrade_chairs(c)
    user = {"id":2,"clinic_ids":[1,2],"role":"front"}
    bookings = [
        (1,1,1,sample,"10:00",45,1,"洁牙与抛光"),
        (2,2,1,sample,"10:30",45,2,"龋齿检查"),
        (3,2,1,sample,"11:30",45,2,"洁牙与抛光"),
        (4,1,1,old_day,"09:00",45,1,"树脂充填"),
        (5,2,1,today,"16:00",30,2,"口腔检查"),
        (6,2,1,today,"17:00",30,2,"复诊咨询"),
        (7,1,2,today,"16:00",60,4,"跨店复诊"),
        (8,1,1,today+timedelta(days=1),"11:00",30,1,"常规检查"),
    ]
    import datetime
    appts = {}
    for pid, dentist, cid, day, begin, duration, room, chief in bookings:
        payload = dict(patient_id=pid,dentist_id=dentist,clinic_id=cid,
                       starts_at=datetime.datetime.fromisoformat(f"{day} {begin}"),
                       duration_minutes=duration,operatory_id=room,chief_complaint=chief,
                       special_need="",request_key=f"seed-appointment-{pid}")
        appts[pid]=create_appointment(c,user,payload,now)["id"]
    for pid, dentist, day, arrived, started in [(1,1,sample,"09:55","10:00"),(2,2,sample,"10:20",None),
                                               (3,2,sample,"11:20","11:30"),(4,1,old_day,"08:55","09:00")]:
        vid=insert(c,"visit",visit_no=f"V{day:%Y%m%d}-{pid:04}",appointment_id=appts[pid],
                   patient_id=pid,dentist_id=dentist,clinic_id=1,arrived_at=f"{day} {arrived}:00",
                   chief_complaint="常规就诊（课程演示）",operator_id=2,
                   started_at=f"{day} {started}:00" if started else None)
        if pid==1:
            items=[{"treatment_id":t,"quantity_milli":1000,"unit_price_cents":20000 if t==2 else 8000,
                    "location":"全口","name":"超声洁牙" if t==2 else "牙面抛光","unit_name":"标准单位"} for t in (2,3)]
            insert(c,"visit_draft",visit_id=vid,items_json=json.dumps(items,ensure_ascii=False),
                   note="已核对过敏信息；本次计划完成洁牙与抛光。",updated_at=now,operator_id=3)
        elif pid in (3,4):
            ended=f"{day} {'12:05' if pid==3 else '09:40'}:00"
            confirmed=f"{day} {'12:08' if pid==3 else '09:42'}:00"
            for n, tid in enumerate((2,3) if pid==3 else (4,),1):
                price=20000 if tid==2 else 8000 if tid==3 else 30000
                insert(c,"visit_treatment",visit_id=vid,treatment_id=tid,quantity_milli=1000,
                       unit_price_cents=price,performed_at=ended,confirmed_at=confirmed,
                       source_kind="PLANNED",logical_line_no=n,change_reason="演示初次确认",location="全口" if pid==3 else "16")
            c.execute("UPDATE visit SET treatment_ended_at=?,treatment_confirmed_at=?,clinical_revision=1 WHERE id=?",(ended,confirmed,vid))
            issued=f"{day} {'12:10' if pid==3 else '09:45'}:00"
            invoice=issue_invoice(c,vid,2,issued,"演示初次出单")
            if pid==4:
                insert(c,"payment_entry",invoice_id=invoice["id"],direction="RECEIPT",amount_cents=30000,
                       channel="银行卡",evidence_no="DEMO-PAID-001",occurred_at=f"{day} 09:46:00",
                       verified_at=f"{day} 09:46:00",verification="CONFIRMED",request_key="seed-payment-4",operator_id=2)
    quarter=quarter_of(sample)
    for kind,amount,allocs in [("SUPPLIES",10000,[(1,4000),(2,6000)]),("OPERATING",5000,[(1,2000),(2,2000),(3,1000)])]:
        cost=insert(c,"cost_source",clinic_id=1,cost_kind=kind,quarter_start=quarter,
                    occurred_on=sample.isoformat(),source_reference=f"DEMO-{kind}-{quarter}",amount_cents=amount,
                    verified_at=now,operator_id=5)
        for dentist,allocation in allocs:
            insert(c,"cost_allocation",cost_id=cost,dentist_id=dentist,amount_cents=allocation,
                   basis="课程示例分摊数据",verified_at=now,operator_id=5)
    ensure_quarter(c,quarter,5)
