from datetime import date,datetime
from decimal import Decimal
from fastapi import APIRouter, Request, Depends, Response
from .common import current_user
from .db import rows
from .routes_finance import quarter_report
from .xlsx import workbook
from .domain import quarter_bounds

router = APIRouter(prefix="/api")


@router.get("/reports/quarter/export")
def export_quarter(request:Request, quarter:date, user=Depends(current_user)):
    money = lambda x: None if x is None else Decimal(x)/100
    with request.app.state.db.read() as c:
        r = quarter_report(c,user,quarter,request.app.state.db.settings.stamp())
        summary = [["项目", "金额（元） / 说明"], ["季度", r["quarter_start"]], ["核对状态", "已核对" if r["complete"] else "待核对"],
                   ["有效结算收入", money(r["revenue_cents"])], ["已核用品成本", money(r["supplies_cents"])],
                   ["已核运营费用", money(r["operating_cents"])], ["正式净利润", money(r["net_profit_cents"])],
                   ["基金", money(r["fund_cents"])], ["本季出单累计净收款", money(r["net_received_cents"])],
                   ["本季出单未收余额", money(r["outstanding_cents"])], ["待处理收入依据", r["pending_income_records"]],
                   ["待核成本来源", r["pending_cost_sources"]], ["口径", "收入按首次出单季度；收款按该季度结算单累计观察，不等于当季现金流。"],
                   ["基金规则", r["fund_policy"]], ["导出时间（北京时间）",request.app.state.db.settings.stamp()]]
        doctors = [["医生", "结算收入（元）", "用品成本（元）", "运营费用（元）", "净利润（元）", "核对状态"]]
        doctors += [[d["name"],money(d["revenue_cents"]),money(d["supplies_cents"]),money(d["operating_cents"]),money(d["net_profit_cents"]),"已核对" if d["checked"] else "待核对"] for d in r["rows"]]
        costs = [["来源凭据", "门诊", "发生日期", "类别", "来源金额（元）", "医生", "分摊金额（元）", "分摊依据", "来源核实", "分摊核实"]]
        for x in rows(c,"""SELECT s.*,k.name AS clinic_name,d.name AS dentist_name,a.amount_cents AS allocated,a.basis,a.verified_at AS allocation_verified
          FROM cost_source s JOIN clinic k ON k.id=s.clinic_id LEFT JOIN cost_allocation a ON a.cost_id=s.id
          LEFT JOIN dentist d ON d.id=a.dentist_id WHERE s.quarter_start=? ORDER BY s.id,a.id""",(r["quarter_start"],)):
            costs.append([x["source_reference"],x["clinic_name"],x["occurred_on"],"医疗用品" if x["cost_kind"]=="SUPPLIES" else "运营费用",money(x["amount_cents"]),x["dentist_name"] or "未分摊",money(x["allocated"]),x["basis"] or "", "已核" if x["verified_at"] else "待核","已核" if x["allocation_verified"] else "待核"])
        appointments = [["门诊","已到诊","患者取消","门诊取消","已核爽约","待核实","统计分母","患者取消率","爽约率"]]
        for x in r["appointment_stats"]:
            appointments.append([x[k] for k in ("clinic_name","arrived","patient_cancel","clinic_cancel","no_show","unresolved","denominator")]+["—" if x[k] is None else f'{x[k]:.1%}' for k in ("patient_cancel_rate","no_show_rate")])
        start,end=quarter_bounds(quarter)
        detail=[["结算单号","就诊号","门诊","医生","应收（元）","未收（元）","T0治疗结束","T1医生确认","T2首次出单","T3足额核验","M1纳入说明","T3-T0（分钟）"]]
        times=[]
        for x in rows(c,"""SELECT i.invoice_no,v.visit_no,k.name AS clinic_name,d.name AS dentist_name,
          b.total_cents,b.outstanding_cents,b.refunds_cents,v.treatment_ended_at,v.treatment_confirmed_at,i.issued_at,b.fully_verified_at
          FROM invoice i JOIN visit v ON v.id=i.visit_id JOIN clinic k ON k.id=v.clinic_id JOIN dentist d ON d.id=v.dentist_id
          JOIN v_invoice_balance b ON b.invoice_id=i.id WHERE i.issued_at>=? AND i.issued_at<? AND i.voided_at IS NULL ORDER BY i.id""",(start,end)):
            minutes=None
            if x["total_cents"]==0:label="排除：零金额"
            elif x["outstanding_cents"]>0:label="排除：退款后未足额" if x["refunds_cents"] else "排除：未付或部分付款"
            elif not all(x[k] for k in ("treatment_ended_at","treatment_confirmed_at","issued_at","fully_verified_at")):label="排除：时刻不完整"
            else:
                value=(datetime.fromisoformat(x["fully_verified_at"])-datetime.fromisoformat(x["treatment_ended_at"])).total_seconds()/60
                if value<0:label="排除：时刻异常"
                else:label="纳入（含退款后重新足额）" if x["refunds_cents"] else "纳入";minutes=round(value,2);times.append(value)
            detail.append([x["invoice_no"],x["visit_no"],x["clinic_name"],x["dentist_name"],money(x["total_cents"]),money(x["outstanding_cents"]),x["treatment_ended_at"] or "—",x["treatment_confirmed_at"] or "—",x["issued_at"],x["fully_verified_at"] or "—",label,minutes if minutes is not None else "—"])
        summary += [["M1有效样本数",len(times)],["M1平均诊后结算耗时（分钟）",round(sum(times)/len(times),2) if times else "无有效样本"],["M1解释","仅报告当前样本耗时，没有实测基线，不能据此宣称效率改善。"]]
        source=[["预约ID","门诊","医生","预约开始","预约结束","预约状态","事件类型","发起方","发生时间","统计归类"]]
        now=request.app.state.db.settings.stamp()
        for x in rows(c,"""SELECT a.id,a.starts_at,a.ends_at,a.booking_state,k.name AS clinic_name,d.name AS dentist_name,
          e.event_kind,e.initiator,e.occurred_at FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id
          JOIN clinic k ON k.id=s.clinic_id JOIN dentist d ON d.id=s.dentist_id LEFT JOIN appointment_event e ON e.appointment_id=a.id
          WHERE a.starts_at>=? AND a.starts_at<? ORDER BY a.starts_at,a.id""",(start,end)):
            if x["ends_at"]>now:label="排除：未到期"
            elif x["booking_state"]=="ARRIVED":label="分母：已到诊"
            elif x["booking_state"]=="NO_SHOW":label="分母及爽约分子"
            elif x["booking_state"]=="CANCELLED" and x["initiator"]=="PATIENT":label="分母及患者取消分子"
            elif x["booking_state"]=="CANCELLED":label="排除：门诊取消"
            elif x["booking_state"]=="RESCHEDULED":label="排除：改约转出"
            else:label="排除：待核实"
            source.append([x[k] or "—" for k in ("id","clinic_name","dentist_name","starts_at","ends_at","booking_state","event_kind","initiator","occurred_at")]+[label])
        summary.append(["预约口径","存在待核实预约时取消率与爽约率为当前已归类样本口径，不代表全量最终结果。"])
        payload = workbook([("季度汇总",summary),("医生核算",doctors),("成本分摊",costs),("预约处理",appointments),("结算与耗时明细",detail),("预约统计来源",source)])
    return Response(payload,media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":f'attachment; filename="ADC-quarter-{quarter.isoformat()}.xlsx"'})
