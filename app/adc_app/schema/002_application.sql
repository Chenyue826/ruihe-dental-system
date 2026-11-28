BEGIN;
CREATE TABLE app_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE auth_profile(
 account_id INTEGER PRIMARY KEY REFERENCES operator_account(id),
 password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('front','dentist','finance','manager','admin')),
 dentist_id INTEGER REFERENCES dentist(id),
 CHECK((role='dentist' AND dentist_id IS NOT NULL) OR (role<>'dentist' AND dentist_id IS NULL))
);
CREATE TABLE account_clinic(
 account_id INTEGER NOT NULL REFERENCES operator_account(id),
 clinic_id INTEGER NOT NULL REFERENCES clinic(id),
 PRIMARY KEY(account_id,clinic_id)
);
CREATE TABLE auth_session(
 token_hash TEXT PRIMARY KEY,
 account_id INTEGER NOT NULL REFERENCES operator_account(id),
 csrf_token TEXT NOT NULL,
 expires_at INTEGER NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX ix_session_expiry ON auth_session(expires_at);
CREATE TABLE login_attempt(login_key TEXT NOT NULL,attempt_at INTEGER NOT NULL);
CREATE INDEX ix_login_attempt ON login_attempt(login_key,attempt_at);
CREATE TABLE app_setting(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL,operator_id INTEGER REFERENCES operator_account(id));
CREATE TABLE operatory(
 id INTEGER PRIMARY KEY,clinic_id INTEGER NOT NULL REFERENCES clinic(id),
 name TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)),
 UNIQUE(clinic_id,name)
);
ALTER TABLE appointment ADD COLUMN operatory_id INTEGER REFERENCES operatory(id);
ALTER TABLE patient ADD COLUMN sex TEXT NOT NULL DEFAULT '未说明';
ALTER TABLE patient ADD COLUMN record_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE visit ADD COLUMN started_at TEXT;
ALTER TABLE visit ADD COLUMN clinical_note TEXT NOT NULL DEFAULT '';
ALTER TABLE visit ADD COLUMN clinical_revision INTEGER NOT NULL DEFAULT 0;
ALTER TABLE payment_entry ADD COLUMN memo TEXT NOT NULL DEFAULT '';
ALTER TABLE visit_treatment ADD COLUMN location TEXT NOT NULL DEFAULT '全口';
ALTER TABLE visit_treatment ADD COLUMN is_void INTEGER NOT NULL DEFAULT 0 CHECK(is_void IN(0,1));
ALTER TABLE visit_treatment ADD COLUMN label_snapshot TEXT NOT NULL DEFAULT '';
ALTER TABLE visit_treatment ADD COLUMN unit_snapshot TEXT NOT NULL DEFAULT '';
ALTER TABLE treatment_definition ADD COLUMN category TEXT NOT NULL DEFAULT '综合';
ALTER TABLE treatment_definition ADD COLUMN duration_minutes INTEGER NOT NULL DEFAULT 30 CHECK(duration_minutes BETWEEN 5 AND 240);
ALTER TABLE dentist ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1));
CREATE TABLE treatment_price(
 id INTEGER PRIMARY KEY,treatment_id INTEGER NOT NULL REFERENCES treatment_definition(id),
 clinic_id INTEGER REFERENCES clinic(id),unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents>=0),
 effective_at TEXT NOT NULL,operator_id INTEGER NOT NULL REFERENCES operator_account(id),
 reason TEXT NOT NULL
);
CREATE INDEX ix_price_lookup ON treatment_price(treatment_id,effective_at);
CREATE TABLE patient_clinic(
 patient_id INTEGER NOT NULL REFERENCES patient(id),
 clinic_id INTEGER NOT NULL REFERENCES clinic(id),
 PRIMARY KEY(patient_id,clinic_id)
);
CREATE TABLE visit_draft(
 visit_id INTEGER PRIMARY KEY REFERENCES visit(id),
 revision INTEGER NOT NULL DEFAULT 1,
 items_json TEXT NOT NULL DEFAULT '[]',note TEXT NOT NULL DEFAULT '',
 updated_at TEXT NOT NULL,operator_id INTEGER NOT NULL REFERENCES operator_account(id)
);
CREATE TABLE clinical_amendment(
 id INTEGER PRIMARY KEY,visit_id INTEGER NOT NULL REFERENCES visit(id),
 revision INTEGER NOT NULL,reason TEXT NOT NULL,note TEXT NOT NULL,
 created_at TEXT NOT NULL,operator_id INTEGER NOT NULL REFERENCES operator_account(id),
 UNIQUE(visit_id,revision)
);
CREATE UNIQUE INDEX ix_cost_reference_unique ON cost_source(clinic_id,quarter_start,source_reference);
CREATE TABLE command_receipt(
 request_key TEXT PRIMARY KEY,actor_id INTEGER NOT NULL REFERENCES operator_account(id),
 operation TEXT NOT NULL,body_hash TEXT NOT NULL,result_json TEXT NOT NULL,secret_hash TEXT,
 created_at TEXT NOT NULL
);
CREATE TABLE audit_log(
 id INTEGER PRIMARY KEY,actor_id INTEGER REFERENCES operator_account(id),
 clinic_id INTEGER REFERENCES clinic(id),action TEXT NOT NULL,
 entity_type TEXT NOT NULL,entity_id TEXT NOT NULL,detail_json TEXT NOT NULL,
 created_at TEXT NOT NULL
);
CREATE INDEX ix_audit_created ON audit_log(created_at);
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT,'audit is append only'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_log BEGIN SELECT RAISE(ABORT,'audit is append only'); END;
CREATE TRIGGER price_no_update BEFORE UPDATE ON treatment_price BEGIN SELECT RAISE(ABORT,'price history is append only'); END;
CREATE TRIGGER price_no_delete BEFORE DELETE ON treatment_price BEGIN SELECT RAISE(ABORT,'price history is append only'); END;
CREATE TRIGGER amendment_no_update BEFORE UPDATE ON clinical_amendment BEGIN SELECT RAISE(ABORT,'clinical amendment is append only'); END;
CREATE TRIGGER amendment_no_delete BEFORE DELETE ON clinical_amendment BEGIN SELECT RAISE(ABORT,'clinical amendment is append only'); END;
CREATE TRIGGER invoice_version_forward BEFORE UPDATE OF current_version_id ON invoice
WHEN OLD.current_version_id IS NOT NULL AND NEW.current_version_id<>OLD.current_version_id
AND (SELECT version_no FROM invoice_version WHERE id=NEW.current_version_id)<=(SELECT version_no FROM invoice_version WHERE id=OLD.current_version_id)
BEGIN SELECT RAISE(ABORT,'invoice version must move forward'); END;
CREATE TRIGGER appointment_room_insert BEFORE INSERT ON appointment
WHEN NEW.operatory_id IS NOT NULL AND (
 NOT EXISTS(SELECT 1 FROM operatory r JOIN dentist_schedule s ON s.clinic_id=r.clinic_id WHERE r.id=NEW.operatory_id AND s.id=NEW.schedule_id AND r.active=1)
 OR EXISTS(SELECT 1 FROM appointment a WHERE a.operatory_id=NEW.operatory_id AND a.booking_state IN('CONFIRMED','ARRIVED') AND a.starts_at<NEW.ends_at AND a.ends_at>NEW.starts_at))
BEGIN SELECT RAISE(ABORT,'operatory unavailable or overlapping'); END;
CREATE TRIGGER appointment_room_update BEFORE UPDATE OF operatory_id ON appointment
WHEN NEW.operatory_id IS NOT NULL AND (
 NOT EXISTS(SELECT 1 FROM operatory r JOIN dentist_schedule s ON s.clinic_id=r.clinic_id WHERE r.id=NEW.operatory_id AND s.id=NEW.schedule_id AND r.active=1)
 OR EXISTS(SELECT 1 FROM appointment a WHERE a.id<>NEW.id AND a.operatory_id=NEW.operatory_id AND a.booking_state IN('CONFIRMED','ARRIVED') AND a.starts_at<NEW.ends_at AND a.ends_at>NEW.starts_at))
BEGIN SELECT RAISE(ABORT,'operatory unavailable or overlapping'); END;
CREATE TRIGGER treatment_time_insert BEFORE INSERT ON visit_treatment
WHEN (NEW.confirmed_at IS NOT NULL AND NEW.confirmed_at<NEW.performed_at)
 OR NEW.performed_at<(SELECT arrived_at FROM visit WHERE id=NEW.visit_id)
BEGIN SELECT RAISE(ABORT,'treatment times are out of order'); END;
CREATE TRIGGER treatment_time_update BEFORE UPDATE ON visit_treatment
WHEN (NEW.confirmed_at IS NOT NULL AND NEW.confirmed_at<NEW.performed_at)
 OR NEW.performed_at<(SELECT arrived_at FROM visit WHERE id=NEW.visit_id)
BEGIN SELECT RAISE(ABORT,'treatment times are out of order'); END;
INSERT INTO app_meta VALUES('schema_version','2');
COMMIT;
