-- ADC class-to-relational design, 2026-10-13
-- Currency: integer cents; quantity: thousandths of the standard unit.
-- Times: YYYY-MM-DD HH:MM:SS, Asia/Shanghai business time.
PRAGMA foreign_keys = ON;
BEGIN;

-- 经办账号
CREATE TABLE operator_account (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    login_name TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)) CHECK(enabled IS NULL OR typeof(enabled) = 'integer')
);

-- 诊所
CREATE TABLE clinic (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    clinic_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    postal_address TEXT NOT NULL,
    supervisor_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    area_m2 NUMERIC NOT NULL CHECK(area_m2 > 0)
);

-- 牙医
CREATE TABLE dentist (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    employee_no TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    birth_date TEXT NOT NULL,
    home_address TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT
);

-- 专业资质
CREATE TABLE qualification (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    qualification_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE
);

-- 资质持有
CREATE TABLE dentist_qualification (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    dentist_id INTEGER NOT NULL REFERENCES dentist(id) ON DELETE RESTRICT CHECK(dentist_id IS NULL OR typeof(dentist_id) = 'integer'),
    qualification_id INTEGER NOT NULL REFERENCES qualification(id) ON DELETE RESTRICT CHECK(qualification_id IS NULL OR typeof(qualification_id) = 'integer'),
    proof_reference TEXT,
    verified_at TEXT CHECK(verified_at IS NULL OR (length(verified_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', verified_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', verified_at) = verified_at)),
    verified_by INTEGER REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(verified_by IS NULL OR typeof(verified_by) = 'integer'),
    revision_no INTEGER NOT NULL DEFAULT 1 CHECK(revision_no > 0) CHECK(revision_no IS NULL OR typeof(revision_no) = 'integer'),
    supersedes_id INTEGER UNIQUE REFERENCES dentist_qualification(id) ON DELETE RESTRICT CHECK(supersedes_id IS NULL OR typeof(supersedes_id) = 'integer'),
    changed_at TEXT NOT NULL CHECK(changed_at IS NULL OR (length(changed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', changed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', changed_at) = changed_at)),
    change_reason TEXT NOT NULL,
    UNIQUE(dentist_id, qualification_id, revision_no),
    CHECK(verified_at IS NULL OR (proof_reference IS NOT NULL AND length(trim(proof_reference)) > 0 AND verified_by IS NOT NULL))
);

CREATE INDEX ix_dentist_qualification_dentist_id ON dentist_qualification(dentist_id);

CREATE INDEX ix_dentist_qualification_qualification_id ON dentist_qualification(qualification_id);

CREATE INDEX ix_dentist_qualification_verified_by ON dentist_qualification(verified_by);

-- 出诊安排
CREATE TABLE dentist_schedule (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    dentist_id INTEGER NOT NULL REFERENCES dentist(id) ON DELETE RESTRICT CHECK(dentist_id IS NULL OR typeof(dentist_id) = 'integer'),
    clinic_id INTEGER NOT NULL REFERENCES clinic(id) ON DELETE RESTRICT CHECK(clinic_id IS NULL OR typeof(clinic_id) = 'integer'),
    starts_at TEXT NOT NULL CHECK(starts_at IS NULL OR (length(starts_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', starts_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', starts_at) = starts_at)),
    ends_at TEXT NOT NULL CHECK(ends_at IS NULL OR (length(ends_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', ends_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', ends_at) = ends_at)),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)) CHECK(active IS NULL OR typeof(active) = 'integer'),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    changed_at TEXT NOT NULL CHECK(changed_at IS NULL OR (length(changed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', changed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', changed_at) = changed_at)),
    CHECK(starts_at < ends_at)
);

CREATE INDEX ix_dentist_schedule_dentist_id ON dentist_schedule(dentist_id);

CREATE INDEX ix_dentist_schedule_clinic_id ON dentist_schedule(clinic_id);

CREATE INDEX ix_dentist_schedule_operator_id ON dentist_schedule(operator_id);

-- 患者
CREATE TABLE patient (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    patient_no TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    birth_date TEXT NOT NULL,
    billing_address TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    emergency_name TEXT NOT NULL,
    emergency_phone TEXT NOT NULL,
    allergy_reviewed_at TEXT CHECK(allergy_reviewed_at IS NULL OR (length(allergy_reviewed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', allergy_reviewed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', allergy_reviewed_at) = allergy_reviewed_at))
);

-- 过敏类别
CREATE TABLE allergy (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    name TEXT NOT NULL UNIQUE
);

-- 过敏申报
CREATE TABLE patient_allergy (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    patient_id INTEGER NOT NULL REFERENCES patient(id) ON DELETE RESTRICT CHECK(patient_id IS NULL OR typeof(patient_id) = 'integer'),
    allergy_id INTEGER NOT NULL REFERENCES allergy(id) ON DELETE RESTRICT CHECK(allergy_id IS NULL OR typeof(allergy_id) = 'integer'),
    source TEXT NOT NULL,
    verified_at TEXT CHECK(verified_at IS NULL OR (length(verified_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', verified_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', verified_at) = verified_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    UNIQUE(patient_id, allergy_id)
);

CREATE INDEX ix_patient_allergy_patient_id ON patient_allergy(patient_id);

CREATE INDEX ix_patient_allergy_allergy_id ON patient_allergy(allergy_id);

CREATE INDEX ix_patient_allergy_operator_id ON patient_allergy(operator_id);

-- 治疗项目
CREATE TABLE treatment_definition (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    treatment_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    unit_name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)) CHECK(active IS NULL OR typeof(active) = 'integer')
);

-- 预约
CREATE TABLE appointment (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    appointment_no TEXT NOT NULL UNIQUE,
    patient_id INTEGER NOT NULL REFERENCES patient(id) ON DELETE RESTRICT CHECK(patient_id IS NULL OR typeof(patient_id) = 'integer'),
    schedule_id INTEGER NOT NULL REFERENCES dentist_schedule(id) ON DELETE RESTRICT CHECK(schedule_id IS NULL OR typeof(schedule_id) = 'integer'),
    starts_at TEXT NOT NULL CHECK(starts_at IS NULL OR (length(starts_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', starts_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', starts_at) = starts_at)),
    ends_at TEXT NOT NULL CHECK(ends_at IS NULL OR (length(ends_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', ends_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', ends_at) = ends_at)),
    chief_complaint TEXT NOT NULL,
    special_need TEXT,
    booking_state TEXT NOT NULL DEFAULT 'CONFIRMED' CHECK(booking_state IN ('CONFIRMED','CANCELLED','RESCHEDULED','ARRIVED','NO_SHOW')),
    attended INTEGER NOT NULL DEFAULT 0 CHECK(attended IN (0,1)) CHECK(attended IS NULL OR typeof(attended) = 'integer'),
    request_key TEXT NOT NULL UNIQUE,
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    created_at TEXT NOT NULL CHECK(created_at IS NULL OR (length(created_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', created_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', created_at) = created_at)),
    CHECK(starts_at < ends_at)
);

CREATE INDEX ix_appointment_patient_id ON appointment(patient_id);

CREATE INDEX ix_appointment_schedule_id ON appointment(schedule_id);

CREATE INDEX ix_appointment_operator_id ON appointment(operator_id);

-- 预约意向
CREATE TABLE appointment_intent (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    appointment_id INTEGER NOT NULL REFERENCES appointment(id) ON DELETE RESTRICT CHECK(appointment_id IS NULL OR typeof(appointment_id) = 'integer'),
    description TEXT NOT NULL,
    treatment_id INTEGER REFERENCES treatment_definition(id) ON DELETE RESTRICT CHECK(treatment_id IS NULL OR typeof(treatment_id) = 'integer')
);

CREATE INDEX ix_appointment_intent_appointment_id ON appointment_intent(appointment_id);

CREATE INDEX ix_appointment_intent_treatment_id ON appointment_intent(treatment_id);

-- 预约变更
CREATE TABLE appointment_event (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    appointment_id INTEGER NOT NULL UNIQUE REFERENCES appointment(id) ON DELETE RESTRICT CHECK(appointment_id IS NULL OR typeof(appointment_id) = 'integer'),
    event_kind TEXT NOT NULL CHECK(event_kind IN ('CANCEL','RESCHEDULE','NO_SHOW')),
    replacement_id INTEGER UNIQUE REFERENCES appointment(id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED CHECK(replacement_id IS NULL OR typeof(replacement_id) = 'integer'),
    initiator TEXT NOT NULL CHECK(initiator IN ('PATIENT','CLINIC')),
    reason TEXT NOT NULL,
    occurred_at TEXT NOT NULL CHECK(occurred_at IS NULL OR (length(occurred_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', occurred_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', occurred_at) = occurred_at)),
    request_key TEXT NOT NULL UNIQUE,
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    CHECK((event_kind = 'RESCHEDULE' AND replacement_id IS NOT NULL AND replacement_id <> appointment_id) OR (event_kind <> 'RESCHEDULE' AND replacement_id IS NULL))
);

CREATE INDEX ix_appointment_event_operator_id ON appointment_event(operator_id);

-- 就诊
CREATE TABLE visit (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    visit_no TEXT NOT NULL UNIQUE,
    appointment_id INTEGER UNIQUE REFERENCES appointment(id) ON DELETE RESTRICT CHECK(appointment_id IS NULL OR typeof(appointment_id) = 'integer'),
    patient_id INTEGER NOT NULL REFERENCES patient(id) ON DELETE RESTRICT CHECK(patient_id IS NULL OR typeof(patient_id) = 'integer'),
    dentist_id INTEGER NOT NULL REFERENCES dentist(id) ON DELETE RESTRICT CHECK(dentist_id IS NULL OR typeof(dentist_id) = 'integer'),
    clinic_id INTEGER NOT NULL REFERENCES clinic(id) ON DELETE RESTRICT CHECK(clinic_id IS NULL OR typeof(clinic_id) = 'integer'),
    arrived_at TEXT NOT NULL CHECK(arrived_at IS NULL OR (length(arrived_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', arrived_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', arrived_at) = arrived_at)),
    chief_complaint TEXT NOT NULL,
    special_need TEXT,
    treatment_ended_at TEXT CHECK(treatment_ended_at IS NULL OR (length(treatment_ended_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', treatment_ended_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', treatment_ended_at) = treatment_ended_at)),
    treatment_confirmed_at TEXT CHECK(treatment_confirmed_at IS NULL OR (length(treatment_confirmed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', treatment_confirmed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', treatment_confirmed_at) = treatment_confirmed_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    CHECK(treatment_ended_at IS NULL OR treatment_ended_at >= arrived_at),
    CHECK(treatment_confirmed_at IS NULL OR (treatment_ended_at IS NOT NULL AND treatment_confirmed_at >= treatment_ended_at))
);

CREATE INDEX ix_visit_patient_id ON visit(patient_id);

CREATE INDEX ix_visit_dentist_id ON visit(dentist_id);

CREATE INDEX ix_visit_clinic_id ON visit(clinic_id);

CREATE INDEX ix_visit_operator_id ON visit(operator_id);

-- 实际治疗
CREATE TABLE visit_treatment (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    visit_id INTEGER NOT NULL REFERENCES visit(id) ON DELETE RESTRICT CHECK(visit_id IS NULL OR typeof(visit_id) = 'integer'),
    treatment_id INTEGER NOT NULL REFERENCES treatment_definition(id) ON DELETE RESTRICT CHECK(treatment_id IS NULL OR typeof(treatment_id) = 'integer'),
    quantity_milli INTEGER NOT NULL CHECK(quantity_milli > 0) CHECK(quantity_milli IS NULL OR typeof(quantity_milli) = 'integer'),
    unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents >= 0) CHECK(unit_price_cents IS NULL OR typeof(unit_price_cents) = 'integer'),
    performed_at TEXT NOT NULL CHECK(performed_at IS NULL OR (length(performed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', performed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', performed_at) = performed_at)),
    confirmed_at TEXT CHECK(confirmed_at IS NULL OR (length(confirmed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', confirmed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', confirmed_at) = confirmed_at)),
    source_kind TEXT NOT NULL CHECK(source_kind IN ('PLANNED','ADDED')),
    logical_line_no INTEGER NOT NULL CHECK(logical_line_no > 0) CHECK(logical_line_no IS NULL OR typeof(logical_line_no) = 'integer'),
    revision_no INTEGER NOT NULL DEFAULT 1 CHECK(revision_no > 0) CHECK(revision_no IS NULL OR typeof(revision_no) = 'integer'),
    supersedes_id INTEGER UNIQUE REFERENCES visit_treatment(id) ON DELETE RESTRICT CHECK(supersedes_id IS NULL OR typeof(supersedes_id) = 'integer'),
    change_reason TEXT NOT NULL,
    UNIQUE(visit_id, logical_line_no, revision_no)
);

CREATE INDEX ix_visit_treatment_visit_id ON visit_treatment(visit_id);

CREATE INDEX ix_visit_treatment_treatment_id ON visit_treatment(treatment_id);

-- 结算
CREATE TABLE invoice (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    invoice_no TEXT NOT NULL UNIQUE,
    visit_id INTEGER NOT NULL UNIQUE REFERENCES visit(id) ON DELETE RESTRICT CHECK(visit_id IS NULL OR typeof(visit_id) = 'integer'),
    issued_at TEXT CHECK(issued_at IS NULL OR (length(issued_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', issued_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', issued_at) = issued_at)),
    current_version_id INTEGER CHECK(current_version_id IS NULL OR typeof(current_version_id) = 'integer'),
    voided_at TEXT CHECK(voided_at IS NULL OR (length(voided_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', voided_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', voided_at) = voided_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    FOREIGN KEY (id, current_version_id) REFERENCES invoice_version(invoice_id, id) DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX ix_invoice_operator_id ON invoice(operator_id);

-- 结算版本
CREATE TABLE invoice_version (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    invoice_id INTEGER NOT NULL REFERENCES invoice(id) ON DELETE RESTRICT CHECK(invoice_id IS NULL OR typeof(invoice_id) = 'integer'),
    version_no INTEGER NOT NULL CHECK(version_no > 0) CHECK(version_no IS NULL OR typeof(version_no) = 'integer'),
    reason TEXT NOT NULL,
    total_cents INTEGER NOT NULL CHECK(total_cents >= 0) CHECK(total_cents IS NULL OR typeof(total_cents) = 'integer'),
    confirmed_at TEXT CHECK(confirmed_at IS NULL OR (length(confirmed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', confirmed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', confirmed_at) = confirmed_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    UNIQUE(invoice_id, version_no),
    UNIQUE(invoice_id, id)
);

CREATE INDEX ix_invoice_version_invoice_id ON invoice_version(invoice_id);

CREATE INDEX ix_invoice_version_operator_id ON invoice_version(operator_id);

-- 费用明细
CREATE TABLE invoice_line (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    version_id INTEGER NOT NULL REFERENCES invoice_version(id) ON DELETE RESTRICT CHECK(version_id IS NULL OR typeof(version_id) = 'integer'),
    visit_treatment_id INTEGER NOT NULL REFERENCES visit_treatment(id) ON DELETE RESTRICT CHECK(visit_treatment_id IS NULL OR typeof(visit_treatment_id) = 'integer'),
    line_no INTEGER NOT NULL CHECK(line_no > 0) CHECK(line_no IS NULL OR typeof(line_no) = 'integer'),
    treatment_name TEXT NOT NULL,
    unit_name TEXT NOT NULL,
    quantity_milli INTEGER NOT NULL CHECK(quantity_milli > 0) CHECK(quantity_milli IS NULL OR typeof(quantity_milli) = 'integer'),
    unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents >= 0) CHECK(unit_price_cents IS NULL OR typeof(unit_price_cents) = 'integer'),
    subtotal_cents INTEGER NOT NULL CHECK(subtotal_cents = CAST((quantity_milli * unit_price_cents + 500) / 1000 AS INTEGER)) CHECK(subtotal_cents IS NULL OR typeof(subtotal_cents) = 'integer'),
    UNIQUE(version_id, line_no),
    UNIQUE(version_id, visit_treatment_id)
);

CREATE INDEX ix_invoice_line_version_id ON invoice_line(version_id);

CREATE INDEX ix_invoice_line_visit_treatment_id ON invoice_line(visit_treatment_id);

-- 收付
CREATE TABLE payment_entry (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    invoice_id INTEGER NOT NULL REFERENCES invoice(id) ON DELETE RESTRICT CHECK(invoice_id IS NULL OR typeof(invoice_id) = 'integer'),
    direction TEXT NOT NULL CHECK(direction IN ('RECEIPT','REFUND')),
    original_entry_id INTEGER REFERENCES payment_entry(id) ON DELETE RESTRICT CHECK(original_entry_id IS NULL OR typeof(original_entry_id) = 'integer'),
    amount_cents INTEGER NOT NULL CHECK(amount_cents > 0) CHECK(amount_cents IS NULL OR typeof(amount_cents) = 'integer'),
    channel TEXT NOT NULL,
    evidence_no TEXT NOT NULL,
    occurred_at TEXT NOT NULL CHECK(occurred_at IS NULL OR (length(occurred_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', occurred_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', occurred_at) = occurred_at)),
    verified_at TEXT CHECK(verified_at IS NULL OR (length(verified_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', verified_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', verified_at) = verified_at)),
    verification TEXT NOT NULL DEFAULT 'PENDING' CHECK(verification IN ('PENDING','CONFIRMED','REJECTED')),
    request_key TEXT NOT NULL UNIQUE,
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    UNIQUE(channel, evidence_no),
    CHECK((direction = 'REFUND' AND original_entry_id IS NOT NULL) OR (direction = 'RECEIPT' AND original_entry_id IS NULL)),
    CHECK((verification = 'CONFIRMED' AND verified_at IS NOT NULL) OR (verification <> 'CONFIRMED' AND verified_at IS NULL))
);

CREATE INDEX ix_payment_entry_invoice_id ON payment_entry(invoice_id);

CREATE INDEX ix_payment_entry_original_entry_id ON payment_entry(original_entry_id);

CREATE INDEX ix_payment_entry_operator_id ON payment_entry(operator_id);

-- 成本来源
CREATE TABLE cost_source (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    clinic_id INTEGER NOT NULL REFERENCES clinic(id) ON DELETE RESTRICT CHECK(clinic_id IS NULL OR typeof(clinic_id) = 'integer'),
    cost_kind TEXT NOT NULL CHECK(cost_kind IN ('SUPPLIES','OPERATING')),
    quarter_start TEXT NOT NULL CHECK(substr(quarter_start,6,5) IN ('01-01','04-01','07-01','10-01')),
    occurred_on TEXT NOT NULL,
    source_reference TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0) CHECK(amount_cents IS NULL OR typeof(amount_cents) = 'integer'),
    verified_at TEXT CHECK(verified_at IS NULL OR (length(verified_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', verified_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', verified_at) = verified_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer')
);

CREATE INDEX ix_cost_source_clinic_id ON cost_source(clinic_id);

CREATE INDEX ix_cost_source_operator_id ON cost_source(operator_id);

-- 成本分摊
CREATE TABLE cost_allocation (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    cost_id INTEGER NOT NULL REFERENCES cost_source(id) ON DELETE RESTRICT CHECK(cost_id IS NULL OR typeof(cost_id) = 'integer'),
    dentist_id INTEGER NOT NULL REFERENCES dentist(id) ON DELETE RESTRICT CHECK(dentist_id IS NULL OR typeof(dentist_id) = 'integer'),
    amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0) CHECK(amount_cents IS NULL OR typeof(amount_cents) = 'integer'),
    basis TEXT NOT NULL,
    verified_at TEXT CHECK(verified_at IS NULL OR (length(verified_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', verified_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', verified_at) = verified_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    UNIQUE(cost_id, dentist_id)
);

CREATE INDEX ix_cost_allocation_cost_id ON cost_allocation(cost_id);

CREATE INDEX ix_cost_allocation_dentist_id ON cost_allocation(dentist_id);

CREATE INDEX ix_cost_allocation_operator_id ON cost_allocation(operator_id);

-- 季度核对
CREATE TABLE quarter_confirmation (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    dentist_id INTEGER NOT NULL REFERENCES dentist(id) ON DELETE RESTRICT CHECK(dentist_id IS NULL OR typeof(dentist_id) = 'integer'),
    quarter_start TEXT NOT NULL CHECK(substr(quarter_start,6,5) IN ('01-01','04-01','07-01','10-01')),
    revenue_checked_at TEXT CHECK(revenue_checked_at IS NULL OR (length(revenue_checked_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', revenue_checked_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', revenue_checked_at) = revenue_checked_at)),
    supplies_checked_at TEXT CHECK(supplies_checked_at IS NULL OR (length(supplies_checked_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', supplies_checked_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', supplies_checked_at) = supplies_checked_at)),
    operating_checked_at TEXT CHECK(operating_checked_at IS NULL OR (length(operating_checked_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', operating_checked_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', operating_checked_at) = operating_checked_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    UNIQUE(dentist_id, quarter_start)
);

CREATE INDEX ix_quarter_confirmation_dentist_id ON quarter_confirmation(dentist_id);

CREATE INDEX ix_quarter_confirmation_operator_id ON quarter_confirmation(operator_id);

-- 基础资料变更
CREATE TABLE resource_change (
    id INTEGER PRIMARY KEY CHECK(id IS NULL OR typeof(id) = 'integer'),
    clinic_id INTEGER REFERENCES clinic(id) ON DELETE RESTRICT CHECK(clinic_id IS NULL OR typeof(clinic_id) = 'integer'),
    dentist_id INTEGER REFERENCES dentist(id) ON DELETE RESTRICT CHECK(dentist_id IS NULL OR typeof(dentist_id) = 'integer'),
    field_name TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    changed_at TEXT NOT NULL CHECK(changed_at IS NULL OR (length(changed_at) = 19 AND strftime('%Y-%m-%d %H:%M:%S', changed_at) IS NOT NULL AND strftime('%Y-%m-%d %H:%M:%S', changed_at) = changed_at)),
    operator_id INTEGER NOT NULL REFERENCES operator_account(id) ON DELETE RESTRICT CHECK(operator_id IS NULL OR typeof(operator_id) = 'integer'),
    CHECK((clinic_id IS NULL) <> (dentist_id IS NULL))
);

CREATE INDEX ix_resource_change_clinic_id ON resource_change(clinic_id);

CREATE INDEX ix_resource_change_dentist_id ON resource_change(dentist_id);

CREATE INDEX ix_resource_change_operator_id ON resource_change(operator_id);

CREATE INDEX ix_appointment_window ON appointment(schedule_id, booking_state, starts_at, ends_at);

CREATE INDEX ix_cost_quarter ON cost_source(quarter_start, clinic_id, cost_kind);

CREATE INDEX ix_invoice_issue ON invoice(issued_at);

CREATE TRIGGER schedule_overlap_insert BEFORE INSERT ON dentist_schedule
WHEN NEW.active = 1 AND EXISTS (SELECT 1 FROM dentist_schedule s WHERE s.active = 1 AND s.dentist_id = NEW.dentist_id  AND NEW.starts_at < s.ends_at AND NEW.ends_at > s.starts_at)
BEGIN SELECT RAISE(ABORT, 'dentist schedule overlap'); END;

CREATE TRIGGER appointment_window_insert BEFORE INSERT ON appointment
WHEN NEW.booking_state = 'CONFIRMED' AND NOT EXISTS (SELECT 1 FROM dentist_schedule s WHERE s.id = NEW.schedule_id AND s.active = 1 AND NEW.starts_at >= s.starts_at AND NEW.ends_at <= s.ends_at)
BEGIN SELECT RAISE(ABORT, 'appointment outside active schedule'); END;

CREATE TRIGGER appointment_overlap_insert BEFORE INSERT ON appointment
WHEN NEW.booking_state IN ('CONFIRMED','ARRIVED') AND EXISTS (SELECT 1 FROM appointment a JOIN dentist_schedule old_s ON old_s.id=a.schedule_id JOIN dentist_schedule new_s ON new_s.id=NEW.schedule_id WHERE a.booking_state IN ('CONFIRMED','ARRIVED')  AND (old_s.dentist_id=new_s.dentist_id OR a.patient_id=NEW.patient_id) AND NEW.starts_at<a.ends_at AND NEW.ends_at>a.starts_at)
BEGIN SELECT RAISE(ABORT, 'patient or dentist booking overlap'); END;

CREATE TRIGGER qualification_revision_insert BEFORE INSERT ON dentist_qualification
WHEN (NEW.supersedes_id IS NULL AND NEW.revision_no <> 1) OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dentist_qualification q WHERE q.id=NEW.supersedes_id AND q.dentist_id=NEW.dentist_id AND q.qualification_id=NEW.qualification_id AND NEW.revision_no=q.revision_no+1))
BEGIN SELECT RAISE(ABORT, 'qualification revision chain mismatch'); END;

CREATE TRIGGER treatment_revision_insert BEFORE INSERT ON visit_treatment
WHEN (NEW.supersedes_id IS NULL AND NEW.revision_no <> 1) OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM visit_treatment t WHERE t.id=NEW.supersedes_id AND t.visit_id=NEW.visit_id AND t.logical_line_no=NEW.logical_line_no AND NEW.revision_no=t.revision_no+1))
BEGIN SELECT RAISE(ABORT, 'treatment revision chain mismatch'); END;

CREATE TRIGGER visit_appointment_insert BEFORE INSERT ON visit
WHEN NEW.appointment_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id WHERE a.id=NEW.appointment_id AND a.patient_id=NEW.patient_id AND s.dentist_id=NEW.dentist_id AND s.clinic_id=NEW.clinic_id AND a.booking_state IN ('CONFIRMED','ARRIVED'))
BEGIN SELECT RAISE(ABORT, 'visit differs from active appointment'); END;

CREATE TRIGGER visit_confirm_insert BEFORE INSERT ON visit
WHEN NEW.treatment_confirmed_at IS NOT NULL AND (NOT EXISTS (SELECT 1 FROM visit_treatment t WHERE t.visit_id=NEW.id AND NOT EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id)) OR EXISTS (SELECT 1 FROM visit_treatment t WHERE t.visit_id=NEW.id AND NOT EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id) AND (t.confirmed_at IS NULL OR t.confirmed_at>NEW.treatment_confirmed_at)))
BEGIN SELECT RAISE(ABORT, 'visit includes unconfirmed treatment'); END;

CREATE TRIGGER schedule_overlap_update BEFORE UPDATE ON dentist_schedule
WHEN NEW.active = 1 AND EXISTS (SELECT 1 FROM dentist_schedule s WHERE s.active = 1 AND s.dentist_id = NEW.dentist_id AND s.id <> NEW.id AND NEW.starts_at < s.ends_at AND NEW.ends_at > s.starts_at)
BEGIN SELECT RAISE(ABORT, 'dentist schedule overlap'); END;

CREATE TRIGGER appointment_window_update BEFORE UPDATE ON appointment
WHEN NEW.booking_state = 'CONFIRMED' AND NOT EXISTS (SELECT 1 FROM dentist_schedule s WHERE s.id = NEW.schedule_id AND s.active = 1 AND NEW.starts_at >= s.starts_at AND NEW.ends_at <= s.ends_at)
BEGIN SELECT RAISE(ABORT, 'appointment outside active schedule'); END;

CREATE TRIGGER appointment_overlap_update BEFORE UPDATE ON appointment
WHEN NEW.booking_state IN ('CONFIRMED','ARRIVED') AND EXISTS (SELECT 1 FROM appointment a JOIN dentist_schedule old_s ON old_s.id=a.schedule_id JOIN dentist_schedule new_s ON new_s.id=NEW.schedule_id WHERE a.booking_state IN ('CONFIRMED','ARRIVED') AND a.id <> NEW.id AND (old_s.dentist_id=new_s.dentist_id OR a.patient_id=NEW.patient_id) AND NEW.starts_at<a.ends_at AND NEW.ends_at>a.starts_at)
BEGIN SELECT RAISE(ABORT, 'patient or dentist booking overlap'); END;

CREATE TRIGGER qualification_revision_update BEFORE UPDATE ON dentist_qualification
WHEN (NEW.supersedes_id IS NULL AND NEW.revision_no <> 1) OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM dentist_qualification q WHERE q.id=NEW.supersedes_id AND q.dentist_id=NEW.dentist_id AND q.qualification_id=NEW.qualification_id AND NEW.revision_no=q.revision_no+1))
BEGIN SELECT RAISE(ABORT, 'qualification revision chain mismatch'); END;

CREATE TRIGGER treatment_revision_update BEFORE UPDATE ON visit_treatment
WHEN (NEW.supersedes_id IS NULL AND NEW.revision_no <> 1) OR (NEW.supersedes_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM visit_treatment t WHERE t.id=NEW.supersedes_id AND t.visit_id=NEW.visit_id AND t.logical_line_no=NEW.logical_line_no AND NEW.revision_no=t.revision_no+1))
BEGIN SELECT RAISE(ABORT, 'treatment revision chain mismatch'); END;

CREATE TRIGGER visit_appointment_update BEFORE UPDATE ON visit
WHEN NEW.appointment_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id WHERE a.id=NEW.appointment_id AND a.patient_id=NEW.patient_id AND s.dentist_id=NEW.dentist_id AND s.clinic_id=NEW.clinic_id AND a.booking_state IN ('CONFIRMED','ARRIVED'))
BEGIN SELECT RAISE(ABORT, 'visit differs from active appointment'); END;

CREATE TRIGGER visit_confirm_update BEFORE UPDATE ON visit
WHEN NEW.treatment_confirmed_at IS NOT NULL AND (NOT EXISTS (SELECT 1 FROM visit_treatment t WHERE t.visit_id=NEW.id AND NOT EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id)) OR EXISTS (SELECT 1 FROM visit_treatment t WHERE t.visit_id=NEW.id AND NOT EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id) AND (t.confirmed_at IS NULL OR t.confirmed_at>NEW.treatment_confirmed_at)))
BEGIN SELECT RAISE(ABORT, 'visit includes unconfirmed treatment'); END;

CREATE TRIGGER schedule_used_identity BEFORE UPDATE ON dentist_schedule
WHEN (NEW.dentist_id<>OLD.dentist_id OR NEW.clinic_id<>OLD.clinic_id) AND EXISTS (SELECT 1 FROM appointment WHERE schedule_id=OLD.id)
BEGIN SELECT RAISE(ABORT, 'used schedule identity is stable'); END;

CREATE TRIGGER schedule_used_window BEFORE UPDATE ON dentist_schedule
WHEN EXISTS (SELECT 1 FROM appointment a WHERE a.schedule_id=OLD.id AND a.booking_state='CONFIRMED' AND (NEW.active<>1 OR a.starts_at<NEW.starts_at OR a.ends_at>NEW.ends_at))
BEGIN SELECT RAISE(ABORT, 'reschedule existing bookings before reducing schedule'); END;

CREATE TRIGGER appointment_insert_plan BEFORE INSERT ON appointment
WHEN NEW.booking_state<>'CONFIRMED' OR NEW.attended<>0
BEGIN SELECT RAISE(ABORT, 'new appointment starts as confirmed and not attended'); END;

CREATE TRIGGER appointment_stable_identity BEFORE UPDATE ON appointment
WHEN NEW.patient_id<>OLD.patient_id OR NEW.schedule_id<>OLD.schedule_id OR NEW.starts_at<>OLD.starts_at OR NEW.ends_at<>OLD.ends_at
BEGIN SELECT RAISE(ABORT, 'reschedule through a linked replacement appointment'); END;

CREATE TRIGGER appointment_arrival_fact BEFORE UPDATE ON appointment
WHEN (NEW.attended=1 OR NEW.booking_state='ARRIVED') AND NOT EXISTS (SELECT 1 FROM visit WHERE appointment_id=NEW.id)
BEGIN SELECT RAISE(ABORT, 'arrival requires an actual visit'); END;

CREATE TRIGGER appointment_terminal_fact BEFORE UPDATE ON appointment
WHEN NEW.booking_state IN ('CANCELLED','RESCHEDULED','NO_SHOW') AND NOT EXISTS (SELECT 1 FROM appointment_event e WHERE e.appointment_id=NEW.id AND e.event_kind=CASE NEW.booking_state WHEN 'CANCELLED' THEN 'CANCEL' WHEN 'RESCHEDULED' THEN 'RESCHEDULE' ELSE 'NO_SHOW' END)
BEGIN SELECT RAISE(ABORT, 'terminal booking requires a change event'); END;

CREATE TRIGGER appointment_no_reopen BEFORE UPDATE ON appointment
WHEN OLD.booking_state IN ('CANCELLED','RESCHEDULED','NO_SHOW','ARRIVED') AND NEW.booking_state<>OLD.booking_state
BEGIN SELECT RAISE(ABORT, 'completed booking cannot be reopened'); END;

CREATE TRIGGER appointment_event_valid BEFORE INSERT ON appointment_event
WHEN NOT EXISTS (SELECT 1 FROM appointment a WHERE a.id=NEW.appointment_id AND a.booking_state='CONFIRMED') OR (NEW.event_kind='RESCHEDULE' AND EXISTS (SELECT 1 FROM appointment b WHERE b.id=NEW.replacement_id) AND NOT EXISTS (SELECT 1 FROM appointment a JOIN appointment b ON b.id=NEW.replacement_id WHERE a.id=NEW.appointment_id AND a.patient_id=b.patient_id AND b.booking_state='CONFIRMED')) OR (NEW.event_kind='NO_SHOW' AND NEW.occurred_at < (SELECT ends_at FROM appointment WHERE id=NEW.appointment_id))
BEGIN SELECT RAISE(ABORT, 'invalid cancellation or reschedule event'); END;

CREATE TRIGGER appointment_replacement_patient BEFORE INSERT ON appointment
WHEN EXISTS (SELECT 1 FROM appointment_event e JOIN appointment a ON a.id=e.appointment_id WHERE e.replacement_id=NEW.id AND a.patient_id<>NEW.patient_id)
BEGIN SELECT RAISE(ABORT, 'replacement appointment patient mismatch'); END;

CREATE TRIGGER appointment_event_apply AFTER INSERT ON appointment_event
WHEN 1
BEGIN
UPDATE appointment SET booking_state=CASE NEW.event_kind WHEN 'CANCEL' THEN 'CANCELLED' WHEN 'RESCHEDULE' THEN 'RESCHEDULED' ELSE 'NO_SHOW' END WHERE id=NEW.appointment_id;
END;

CREATE TRIGGER visit_arrival_insert AFTER INSERT ON visit
WHEN NEW.appointment_id IS NOT NULL
BEGIN
UPDATE appointment SET attended=1, booking_state='ARRIVED' WHERE id=NEW.appointment_id;
END;

CREATE TRIGGER visit_arrival_update AFTER UPDATE ON visit
WHEN NEW.appointment_id IS NOT NULL
BEGIN
UPDATE appointment SET attended=1, booking_state='ARRIVED' WHERE id=NEW.appointment_id;
END;

CREATE TRIGGER dentist_qualification_confirmed_readonly BEFORE UPDATE ON dentist_qualification
WHEN OLD.verified_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'confirmed business version is read only; append a successor'); END;

CREATE TRIGGER dentist_qualification_keep_history BEFORE DELETE ON dentist_qualification
WHEN 1
BEGIN SELECT RAISE(ABORT, 'business history cannot be deleted'); END;

CREATE TRIGGER visit_treatment_confirmed_readonly BEFORE UPDATE ON visit_treatment
WHEN OLD.confirmed_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'confirmed business version is read only; append a successor'); END;

CREATE TRIGGER visit_treatment_keep_history BEFORE DELETE ON visit_treatment
WHEN 1
BEGIN SELECT RAISE(ABORT, 'business history cannot be deleted'); END;

CREATE TRIGGER appointment_event_readonly_update BEFORE UPDATE ON appointment_event
WHEN 1
BEGIN SELECT RAISE(ABORT, 'business change history is append only'); END;

CREATE TRIGGER appointment_event_readonly_delete BEFORE DELETE ON appointment_event
WHEN 1
BEGIN SELECT RAISE(ABORT, 'business change history is append only'); END;

CREATE TRIGGER resource_change_readonly_update BEFORE UPDATE ON resource_change
WHEN 1
BEGIN SELECT RAISE(ABORT, 'business change history is append only'); END;

CREATE TRIGGER resource_change_readonly_delete BEFORE DELETE ON resource_change
WHEN 1
BEGIN SELECT RAISE(ABORT, 'business change history is append only'); END;

CREATE TRIGGER invoice_line_source_insert BEFORE INSERT ON invoice_line
WHEN NOT EXISTS (SELECT 1 FROM invoice_version v JOIN invoice i ON i.id=v.invoice_id JOIN visit_treatment t ON t.visit_id=i.visit_id WHERE v.id=NEW.version_id AND t.id=NEW.visit_treatment_id AND t.confirmed_at IS NOT NULL AND t.quantity_milli=NEW.quantity_milli AND t.unit_price_cents=NEW.unit_price_cents)
BEGIN SELECT RAISE(ABORT, 'invoice line must match confirmed treatment of this visit'); END;

CREATE TRIGGER invoice_line_frozen_insert BEFORE INSERT ON invoice_line
WHEN EXISTS (SELECT 1 FROM invoice_version v WHERE v.id=NEW.version_id AND v.confirmed_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'confirmed invoice lines are read only'); END;

CREATE TRIGGER invoice_version_confirm_insert BEFORE INSERT ON invoice_version
WHEN NEW.confirmed_at IS NOT NULL AND (NOT EXISTS (SELECT 1 FROM invoice_line l WHERE l.version_id=NEW.id) OR NEW.total_cents<>(SELECT COALESCE(SUM(l.subtotal_cents),0) FROM invoice_line l WHERE l.version_id=NEW.id) OR EXISTS (SELECT 1 FROM invoice i JOIN visit_treatment t ON t.visit_id=i.visit_id WHERE i.id=NEW.invoice_id AND NOT EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id) AND NOT EXISTS (SELECT 1 FROM invoice_line l WHERE l.version_id=NEW.id AND l.visit_treatment_id=t.id)) OR EXISTS (SELECT 1 FROM invoice_line l JOIN visit_treatment t ON t.id=l.visit_treatment_id WHERE l.version_id=NEW.id AND EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id)) OR NOT EXISTS (SELECT 1 FROM invoice i JOIN visit v ON v.id=i.visit_id WHERE i.id=NEW.invoice_id AND v.treatment_confirmed_at IS NOT NULL AND NEW.confirmed_at>=v.treatment_confirmed_at))
BEGIN SELECT RAISE(ABORT, 'invoice confirmation needs complete lines and matching total'); END;

CREATE TRIGGER invoice_issue_insert BEFORE INSERT ON invoice
WHEN NEW.issued_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM invoice_version r JOIN visit v ON v.id=NEW.visit_id WHERE r.id=NEW.current_version_id AND r.invoice_id=NEW.id AND r.confirmed_at IS NOT NULL AND v.treatment_confirmed_at IS NOT NULL AND NEW.issued_at>=v.treatment_confirmed_at)
BEGIN SELECT RAISE(ABORT, 'issue requires a confirmed version and treatment'); END;

CREATE TRIGGER invoice_line_source_update BEFORE UPDATE ON invoice_line
WHEN NOT EXISTS (SELECT 1 FROM invoice_version v JOIN invoice i ON i.id=v.invoice_id JOIN visit_treatment t ON t.visit_id=i.visit_id WHERE v.id=NEW.version_id AND t.id=NEW.visit_treatment_id AND t.confirmed_at IS NOT NULL AND t.quantity_milli=NEW.quantity_milli AND t.unit_price_cents=NEW.unit_price_cents)
BEGIN SELECT RAISE(ABORT, 'invoice line must match confirmed treatment of this visit'); END;

CREATE TRIGGER invoice_line_frozen_update BEFORE UPDATE ON invoice_line
WHEN EXISTS (SELECT 1 FROM invoice_version v WHERE v.id=NEW.version_id AND v.confirmed_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'confirmed invoice lines are read only'); END;

CREATE TRIGGER invoice_version_confirm_update BEFORE UPDATE ON invoice_version
WHEN NEW.confirmed_at IS NOT NULL AND (NOT EXISTS (SELECT 1 FROM invoice_line l WHERE l.version_id=NEW.id) OR NEW.total_cents<>(SELECT COALESCE(SUM(l.subtotal_cents),0) FROM invoice_line l WHERE l.version_id=NEW.id) OR EXISTS (SELECT 1 FROM invoice i JOIN visit_treatment t ON t.visit_id=i.visit_id WHERE i.id=NEW.invoice_id AND NOT EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id) AND NOT EXISTS (SELECT 1 FROM invoice_line l WHERE l.version_id=NEW.id AND l.visit_treatment_id=t.id)) OR EXISTS (SELECT 1 FROM invoice_line l JOIN visit_treatment t ON t.id=l.visit_treatment_id WHERE l.version_id=NEW.id AND EXISTS (SELECT 1 FROM visit_treatment n WHERE n.supersedes_id=t.id)) OR NOT EXISTS (SELECT 1 FROM invoice i JOIN visit v ON v.id=i.visit_id WHERE i.id=NEW.invoice_id AND v.treatment_confirmed_at IS NOT NULL AND NEW.confirmed_at>=v.treatment_confirmed_at))
BEGIN SELECT RAISE(ABORT, 'invoice confirmation needs complete lines and matching total'); END;

CREATE TRIGGER invoice_issue_update BEFORE UPDATE ON invoice
WHEN NEW.issued_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM invoice_version r JOIN visit v ON v.id=NEW.visit_id WHERE r.id=NEW.current_version_id AND r.invoice_id=NEW.id AND r.confirmed_at IS NOT NULL AND v.treatment_confirmed_at IS NOT NULL AND NEW.issued_at>=v.treatment_confirmed_at)
BEGIN SELECT RAISE(ABORT, 'issue requires a confirmed version and treatment'); END;

CREATE TRIGGER invoice_line_old_frozen BEFORE UPDATE ON invoice_line
WHEN EXISTS (SELECT 1 FROM invoice_version WHERE id=OLD.version_id AND confirmed_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'cannot move a frozen invoice line'); END;

CREATE TRIGGER invoice_line_delete_frozen BEFORE DELETE ON invoice_line
WHEN EXISTS (SELECT 1 FROM invoice_version WHERE id=OLD.version_id AND confirmed_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'cannot delete a frozen invoice line'); END;

CREATE TRIGGER invoice_version_readonly BEFORE UPDATE ON invoice_version
WHEN OLD.confirmed_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'confirmed invoice version is read only'); END;

CREATE TRIGGER invoice_stable_number BEFORE UPDATE ON invoice
WHEN NEW.invoice_no<>OLD.invoice_no OR NEW.visit_id<>OLD.visit_id OR (OLD.issued_at IS NOT NULL AND NEW.issued_at IS NOT OLD.issued_at)
BEGIN SELECT RAISE(ABORT, 'invoice identity and first issue time are stable'); END;

CREATE TRIGGER visit_issued_identity BEFORE UPDATE ON visit
WHEN (NEW.patient_id<>OLD.patient_id OR NEW.dentist_id<>OLD.dentist_id OR NEW.clinic_id<>OLD.clinic_id OR NEW.appointment_id IS NOT OLD.appointment_id) AND EXISTS (SELECT 1 FROM invoice i WHERE i.visit_id=OLD.id AND i.issued_at IS NOT NULL)
BEGIN SELECT RAISE(ABORT, 'issued visit attribution is stable'); END;

CREATE TRIGGER payment_valid_invoice_insert BEFORE INSERT ON payment_entry
WHEN NOT EXISTS (SELECT 1 FROM invoice i WHERE i.id=NEW.invoice_id AND i.issued_at IS NOT NULL AND i.voided_at IS NULL AND NEW.occurred_at>=i.issued_at AND (NEW.verified_at IS NULL OR (NEW.verified_at>=NEW.occurred_at)))
BEGIN SELECT RAISE(ABORT, 'payment requires an issued valid invoice'); END;

CREATE TRIGGER refund_original_insert BEFORE INSERT ON payment_entry
WHEN NEW.direction='REFUND' AND NOT EXISTS (SELECT 1 FROM payment_entry p WHERE p.id=NEW.original_entry_id AND p.direction='RECEIPT' AND p.verification='CONFIRMED' AND p.invoice_id=NEW.invoice_id)
BEGIN SELECT RAISE(ABORT, 'refund must refer to a confirmed receipt of this invoice'); END;

CREATE TRIGGER refund_limit_insert BEFORE INSERT ON payment_entry
WHEN NEW.direction='REFUND' AND NEW.verification='CONFIRMED' AND NEW.amount_cents+(SELECT COALESCE(SUM(p.amount_cents),0) FROM payment_entry p WHERE p.original_entry_id=NEW.original_entry_id AND p.direction='REFUND' AND p.verification='CONFIRMED' )>(SELECT amount_cents FROM payment_entry WHERE id=NEW.original_entry_id)
BEGIN SELECT RAISE(ABORT, 'refund exceeds original receipt'); END;

CREATE TRIGGER receipt_limit_insert BEFORE INSERT ON payment_entry
WHEN NEW.direction='RECEIPT' AND NEW.verification='CONFIRMED' AND NEW.amount_cents+(SELECT COALESCE(SUM(CASE p.direction WHEN 'RECEIPT' THEN p.amount_cents ELSE -p.amount_cents END),0) FROM payment_entry p WHERE p.invoice_id=NEW.invoice_id AND p.verification='CONFIRMED' )>(SELECT r.total_cents FROM invoice i JOIN invoice_version r ON r.id=i.current_version_id WHERE i.id=NEW.invoice_id)
BEGIN SELECT RAISE(ABORT, 'confirmed receipt exceeds current invoice balance'); END;

CREATE TRIGGER payment_valid_invoice_update BEFORE UPDATE ON payment_entry
WHEN NOT EXISTS (SELECT 1 FROM invoice i WHERE i.id=NEW.invoice_id AND i.issued_at IS NOT NULL AND i.voided_at IS NULL AND NEW.occurred_at>=i.issued_at AND (NEW.verified_at IS NULL OR (NEW.verified_at>=NEW.occurred_at)))
BEGIN SELECT RAISE(ABORT, 'payment requires an issued valid invoice'); END;

CREATE TRIGGER refund_original_update BEFORE UPDATE ON payment_entry
WHEN NEW.direction='REFUND' AND NOT EXISTS (SELECT 1 FROM payment_entry p WHERE p.id=NEW.original_entry_id AND p.direction='RECEIPT' AND p.verification='CONFIRMED' AND p.invoice_id=NEW.invoice_id)
BEGIN SELECT RAISE(ABORT, 'refund must refer to a confirmed receipt of this invoice'); END;

CREATE TRIGGER refund_limit_update BEFORE UPDATE ON payment_entry
WHEN NEW.direction='REFUND' AND NEW.verification='CONFIRMED' AND NEW.amount_cents+(SELECT COALESCE(SUM(p.amount_cents),0) FROM payment_entry p WHERE p.original_entry_id=NEW.original_entry_id AND p.direction='REFUND' AND p.verification='CONFIRMED' AND p.id<>NEW.id)>(SELECT amount_cents FROM payment_entry WHERE id=NEW.original_entry_id)
BEGIN SELECT RAISE(ABORT, 'refund exceeds original receipt'); END;

CREATE TRIGGER receipt_limit_update BEFORE UPDATE ON payment_entry
WHEN NEW.direction='RECEIPT' AND NEW.verification='CONFIRMED' AND NEW.amount_cents+(SELECT COALESCE(SUM(CASE p.direction WHEN 'RECEIPT' THEN p.amount_cents ELSE -p.amount_cents END),0) FROM payment_entry p WHERE p.invoice_id=NEW.invoice_id AND p.verification='CONFIRMED' AND p.id<>NEW.id)>(SELECT r.total_cents FROM invoice i JOIN invoice_version r ON r.id=i.current_version_id WHERE i.id=NEW.invoice_id)
BEGIN SELECT RAISE(ABORT, 'confirmed receipt exceeds current invoice balance'); END;

CREATE TRIGGER payment_confirmed_readonly BEFORE UPDATE ON payment_entry
WHEN OLD.verification='CONFIRMED'
BEGIN SELECT RAISE(ABORT, 'confirmed cash movement is read only'); END;

CREATE TRIGGER payment_keep_history BEFORE DELETE ON payment_entry
WHEN 1
BEGIN SELECT RAISE(ABORT, 'cash movements cannot be deleted'); END;

CREATE TRIGGER allocation_limit_insert BEFORE INSERT ON cost_allocation
WHEN NEW.amount_cents+(SELECT COALESCE(SUM(a.amount_cents),0) FROM cost_allocation a WHERE a.cost_id=NEW.cost_id )>(SELECT amount_cents FROM cost_source WHERE id=NEW.cost_id)
BEGIN SELECT RAISE(ABORT, 'allocation exceeds original cost'); END;

CREATE TRIGGER allocation_verified_insert BEFORE INSERT ON cost_allocation
WHEN NEW.verified_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM cost_source c WHERE c.id=NEW.cost_id AND c.verified_at IS NOT NULL AND NEW.verified_at>=c.verified_at)
BEGIN SELECT RAISE(ABORT, 'allocation needs verified source'); END;

CREATE TRIGGER allocation_limit_update BEFORE UPDATE ON cost_allocation
WHEN NEW.amount_cents+(SELECT COALESCE(SUM(a.amount_cents),0) FROM cost_allocation a WHERE a.cost_id=NEW.cost_id AND a.id<>NEW.id)>(SELECT amount_cents FROM cost_source WHERE id=NEW.cost_id)
BEGIN SELECT RAISE(ABORT, 'allocation exceeds original cost'); END;

CREATE TRIGGER allocation_verified_update BEFORE UPDATE ON cost_allocation
WHEN NEW.verified_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM cost_source c WHERE c.id=NEW.cost_id AND c.verified_at IS NOT NULL AND NEW.verified_at>=c.verified_at)
BEGIN SELECT RAISE(ABORT, 'allocation needs verified source'); END;

CREATE TRIGGER cost_shrink_guard BEFORE UPDATE ON cost_source
WHEN NEW.amount_cents < (SELECT COALESCE(SUM(amount_cents),0) FROM cost_allocation WHERE cost_id=OLD.id)
BEGIN SELECT RAISE(ABORT, 'source amount is below allocations'); END;

CREATE TRIGGER quarter_income_invalidate AFTER UPDATE ON invoice
WHEN NEW.issued_at IS NOT NULL AND (NEW.current_version_id IS NOT OLD.current_version_id OR NEW.issued_at IS NOT OLD.issued_at OR NEW.voided_at IS NOT OLD.voided_at)
BEGIN
UPDATE quarter_confirmation SET revenue_checked_at=NULL WHERE dentist_id=(SELECT dentist_id FROM visit WHERE id=NEW.visit_id) AND quarter_start=substr(NEW.issued_at,1,4)||'-'||CASE WHEN substr(NEW.issued_at,6,2)<='03' THEN '01' WHEN substr(NEW.issued_at,6,2)<='06' THEN '04' WHEN substr(NEW.issued_at,6,2)<='09' THEN '07' ELSE '10' END||'-01';
END;

CREATE TRIGGER quarter_allocation_invalidate_insert AFTER INSERT ON cost_allocation
WHEN 1
BEGIN
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=NEW.cost_id)='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=NEW.cost_id)='OPERATING' THEN NULL ELSE operating_checked_at END WHERE dentist_id=NEW.dentist_id AND quarter_start=(SELECT quarter_start FROM cost_source WHERE id=NEW.cost_id);
END;

CREATE TRIGGER quarter_allocation_invalidate_update AFTER UPDATE ON cost_allocation
WHEN 1
BEGIN
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=OLD.cost_id)='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=OLD.cost_id)='OPERATING' THEN NULL ELSE operating_checked_at END WHERE dentist_id=OLD.dentist_id AND quarter_start=(SELECT quarter_start FROM cost_source WHERE id=OLD.cost_id);
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=NEW.cost_id)='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=NEW.cost_id)='OPERATING' THEN NULL ELSE operating_checked_at END WHERE dentist_id=NEW.dentist_id AND quarter_start=(SELECT quarter_start FROM cost_source WHERE id=NEW.cost_id);
END;

CREATE TRIGGER quarter_allocation_invalidate_delete AFTER DELETE ON cost_allocation
WHEN 1
BEGIN
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=OLD.cost_id)='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN (SELECT cost_kind FROM cost_source WHERE id=OLD.cost_id)='OPERATING' THEN NULL ELSE operating_checked_at END WHERE dentist_id=OLD.dentist_id AND quarter_start=(SELECT quarter_start FROM cost_source WHERE id=OLD.cost_id);
END;

CREATE TRIGGER quarter_cost_invalidate_insert AFTER INSERT ON cost_source
WHEN 1
BEGIN
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN NEW.cost_kind='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN NEW.cost_kind='OPERATING' THEN NULL ELSE operating_checked_at END WHERE quarter_start=NEW.quarter_start;
END;

CREATE TRIGGER quarter_cost_invalidate_update AFTER UPDATE ON cost_source
WHEN 1
BEGIN
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN OLD.cost_kind='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN OLD.cost_kind='OPERATING' THEN NULL ELSE operating_checked_at END WHERE quarter_start=OLD.quarter_start;
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN NEW.cost_kind='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN NEW.cost_kind='OPERATING' THEN NULL ELSE operating_checked_at END WHERE quarter_start=NEW.quarter_start;
END;

CREATE TRIGGER quarter_cost_invalidate_delete AFTER DELETE ON cost_source
WHEN 1
BEGIN
UPDATE quarter_confirmation SET supplies_checked_at=CASE WHEN OLD.cost_kind='SUPPLIES' THEN NULL ELSE supplies_checked_at END, operating_checked_at=CASE WHEN OLD.cost_kind='OPERATING' THEN NULL ELSE operating_checked_at END WHERE quarter_start=OLD.quarter_start;
END;

CREATE VIEW v_invoice_balance AS
WITH cash AS (
 SELECT invoice_id,
  SUM(CASE WHEN direction='RECEIPT' THEN amount_cents ELSE 0 END) AS receipts_cents,
  SUM(CASE WHEN direction='REFUND' THEN amount_cents ELSE 0 END) AS refunds_cents,
  MAX(verified_at) AS latest_verified_at
 FROM payment_entry WHERE verification='CONFIRMED' GROUP BY invoice_id
)
SELECT i.id AS invoice_id, i.visit_id, r.total_cents,
 COALESCE(c.receipts_cents,0) AS receipts_cents, COALESCE(c.refunds_cents,0) AS refunds_cents,
 COALESCE(c.receipts_cents,0)-COALESCE(c.refunds_cents,0) AS net_received_cents,
 r.total_cents-COALESCE(c.receipts_cents,0)+COALESCE(c.refunds_cents,0) AS outstanding_cents,
 CASE WHEN r.total_cents>0 AND COALESCE(c.receipts_cents,0)-COALESCE(c.refunds_cents,0)=r.total_cents
 THEN c.latest_verified_at END AS fully_verified_at
FROM invoice i JOIN invoice_version r ON r.id=i.current_version_id
LEFT JOIN cash c ON c.invoice_id=i.id
WHERE i.issued_at IS NOT NULL AND i.voided_at IS NULL;

CREATE VIEW v_dentist_quarter AS
WITH revenue AS (
 SELECT v.dentist_id, substr(i.issued_at,1,4)||'-'||CASE WHEN substr(i.issued_at,6,2)<='03' THEN '01' WHEN substr(i.issued_at,6,2)<='06' THEN '04' WHEN substr(i.issued_at,6,2)<='09' THEN '07' ELSE '10' END||'-01' AS quarter_start, SUM(r.total_cents) AS amount_cents
 FROM invoice i JOIN invoice_version r ON r.id=i.current_version_id JOIN visit v ON v.id=i.visit_id
 WHERE i.issued_at IS NOT NULL AND i.voided_at IS NULL GROUP BY v.dentist_id, quarter_start
), costs AS (
 SELECT a.dentist_id, c.quarter_start,
 SUM(CASE WHEN c.cost_kind='SUPPLIES' THEN a.amount_cents ELSE 0 END) AS supplies_cents,
 SUM(CASE WHEN c.cost_kind='OPERATING' THEN a.amount_cents ELSE 0 END) AS operating_cents
 FROM cost_allocation a JOIN cost_source c ON c.id=a.cost_id
 WHERE a.verified_at IS NOT NULL AND c.verified_at IS NOT NULL GROUP BY a.dentist_id, c.quarter_start
), checked AS (
 SELECT q.dentist_id, q.quarter_start,
 CASE WHEN q.revenue_checked_at IS NOT NULL THEN COALESCE(r.amount_cents,0) END AS revenue_cents,
 CASE WHEN q.supplies_checked_at IS NOT NULL THEN COALESCE(c.supplies_cents,0) END AS supplies_cents,
 CASE WHEN q.operating_checked_at IS NOT NULL THEN COALESCE(c.operating_cents,0) END AS operating_cents
 FROM quarter_confirmation q LEFT JOIN revenue r ON r.dentist_id=q.dentist_id AND r.quarter_start=q.quarter_start
 LEFT JOIN costs c ON c.dentist_id=q.dentist_id AND c.quarter_start=q.quarter_start
)
SELECT *, revenue_cents-supplies_cents-operating_cents AS net_profit_cents FROM checked;

CREATE VIEW v_quarter_fund AS
SELECT quarter_start, COUNT(*) AS dentist_count,
 CASE WHEN COUNT(net_profit_cents)=COUNT(*) THEN SUM(net_profit_cents) END AS net_profit_cents,
 CASE WHEN COUNT(net_profit_cents)=COUNT(*) THEN
 CASE WHEN SUM(net_profit_cents)>=0 THEN CAST((SUM(net_profit_cents)+5)/10 AS INTEGER)
 ELSE -CAST((-SUM(net_profit_cents)+5)/10 AS INTEGER) END END AS calculated_fund_cents
FROM v_dentist_quarter GROUP BY quarter_start;

COMMIT;
