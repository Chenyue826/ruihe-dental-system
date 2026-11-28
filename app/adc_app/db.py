from __future__ import annotations
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass,field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")


@dataclass
class Settings:
    db_path: Path = ROOT / "data" / "adc.sqlite"
    production: bool = False
    seed_demo: bool = True
    admin_password: str = ""
    fixed_now: datetime | None = None
    backup_worker: bool = False
    secure: bool = False
    demo_password: str = ""
    remote_url: str = ''
    remote_token: str = field(default='',repr=False)

    @classmethod
    def from_env(cls):
        production = os.getenv("ADC_ENV", "development") == "production"
        return cls(
            db_path=Path(os.getenv("ADC_DATABASE", str(ROOT / "data" / "adc.sqlite"))),
            production=production,
            secure=production or os.getenv("ADC_SECURE", "0") == "1",
            demo_password=os.getenv("ADC_DEMO_PASSWORD", ""),
            backup_worker=os.getenv("ADC_AUTO_BACKUP_WORKER", "1") == "1",
            seed_demo=os.getenv("ADC_SEED_DEMO", "0" if production else "1") == "1",
            admin_password=os.getenv("ADC_ADMIN_PASSWORD", ""),
            remote_url=os.getenv('ADC_DATABASE_URL',''),
            remote_token=os.getenv('ADC_DATABASE_TOKEN',''),
        )

    def now(self):
        return self.fixed_now or datetime.now(SHANGHAI).replace(tzinfo=None)

    def stamp(self):
        return self.now().strftime("%Y-%m-%d %H:%M:%S")


class BusinessError(Exception):
    def __init__(self, message: str, status: int = 400):
        self.message, self.status = message, status


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings

    def connect(self):
        if self.settings.remote_url or self.settings.remote_token:
            from .remote_sqlite import RemoteConnection
            c=RemoteConnection(self.settings.remote_url,self.settings.remote_token,
                transport=getattr(self,'_remote_transport',getattr(self.settings,'_remote_transport',None)))
            try:c.execute('PRAGMA foreign_keys=ON')
            except Exception:
                c.close();raise
            return c
        c = sqlite3.connect(self.settings.db_path, timeout=15, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=15000")
        return c

    @contextmanager
    def read(self):
        c = self.connect()
        try:
            c.execute("BEGIN")
            yield c
        finally:
            c.rollback()
            c.close()

    @contextmanager
    def write(self):
        c = self.connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    def initialize(self):
        cfg = self.settings
        if cfg.secure and cfg.seed_demo and len(cfg.demo_password) < 16:
            raise RuntimeError("HTTPS演示环境必须设置至少16位的 ADC_DEMO_PASSWORD。")
        cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
        c = self.connect()
        try:
            if not cfg.remote_url:c.execute("PRAGMA journal_mode=WAL")
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='operator_account'").fetchone():
                c.executescript((Path(__file__).parent / "schema/001_baseline.sql").read_text(encoding="utf-8"))
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_meta'").fetchone():
                c.executescript((Path(__file__).parent / "schema/002_application.sql").read_text(encoding="utf-8"))
        finally:
            c.close()
        from .seed import seed
        with self.write() as c:
            from .routes_portal import initialize as initialize_portal
            initialize_portal(c)
            from .routes_portal_changes import initialize as initialize_portal_changes
            initialize_portal_changes(c)
            from .routes_patient_services import initialize as initialize_patient_services
            initialize_patient_services(c)
            from .routes_family import initialize as initialize_family
            initialize_family(c)
            from .routes_patient_files import initialize as initialize_files
            initialize_files(c)
            # Upgrade the first development databases without removing existing records.
            additions = {
                "auth_profile": {"must_change_password": "INTEGER NOT NULL DEFAULT 0 CHECK(must_change_password IN(0,1))"},
                "command_receipt": {"secret_hash": "TEXT"},
                "visit_treatment": {"label_snapshot": "TEXT NOT NULL DEFAULT ''", "unit_snapshot": "TEXT NOT NULL DEFAULT ''"},
                "payment_entry": {"memo": "TEXT NOT NULL DEFAULT ''"},
            }
            for table, columns in additions.items():
                existing = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                for name, definition in columns.items():
                    if name not in existing:
                        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            profile_schema = c.execute("SELECT sql FROM sqlite_master WHERE name='auth_profile'").fetchone()[0]
            if "'executive'" not in profile_schema:
                c.execute("""CREATE TABLE auth_profile_next(
                    account_id INTEGER PRIMARY KEY REFERENCES operator_account(id),
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('front','dentist','finance','manager','executive','admin')),
                    dentist_id INTEGER REFERENCES dentist(id),
                    must_change_password INTEGER NOT NULL DEFAULT 0 CHECK(must_change_password IN (0,1)),
                    CHECK((role='dentist' AND dentist_id IS NOT NULL) OR (role<>'dentist' AND dentist_id IS NULL))
                )""")
                c.execute("""INSERT INTO auth_profile_next
                    SELECT account_id,password_hash,role,dentist_id,must_change_password FROM auth_profile""")
                c.execute("DROP TABLE auth_profile")
                c.execute("ALTER TABLE auth_profile_next RENAME TO auth_profile")
                demo = c.execute("SELECT value FROM app_meta WHERE key='demo_seed'").fetchone()
                if demo and demo[0] == "1" and not (cfg.production or cfg.secure):
                    from .security import DEMO_PASSWORD, hash_password
                    if not c.execute("SELECT 1 FROM operator_account WHERE login_name='executive'").fetchone():
                        executive_id = insert(c, "operator_account", login_name="executive", display_name="集团总经理")
                        insert(c, "auth_profile", account_id=executive_id, role="executive",
                               password_hash=hash_password(cfg.demo_password or DEMO_PASSWORD))
                        c.execute("INSERT INTO account_clinic SELECT ?,id FROM clinic", (executive_id,))
                    demo_manager = c.execute("""SELECT a.id FROM operator_account a JOIN auth_profile p ON p.account_id=a.id
                        WHERE a.id=6 AND a.login_name='manager' AND a.display_name='周婉' AND p.role='manager'""").fetchone()
                    if demo_manager:
                        scope = [row[0] for row in c.execute(
                            "SELECT clinic_id FROM account_clinic WHERE account_id=? ORDER BY clinic_id", (demo_manager[0],))]
                        if scope == [1, 2]:
                            c.execute("DELETE FROM account_clinic WHERE account_id=? AND clinic_id=2", (demo_manager[0],))
                            c.execute("DELETE FROM auth_session WHERE account_id=?", (demo_manager[0],))
            c.execute("UPDATE app_meta SET value='5' WHERE key='schema_version'")
            c.execute("""CREATE TABLE IF NOT EXISTS patient_referral(
                id INTEGER PRIMARY KEY,
                patient_id INTEGER NOT NULL REFERENCES patient(id),
                from_clinic_id INTEGER NOT NULL REFERENCES clinic(id),
                to_clinic_id INTEGER NOT NULL REFERENCES clinic(id),
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL,
                created_by INTEGER NOT NULL REFERENCES operator_account(id),
                state TEXT NOT NULL DEFAULT 'PENDING' CHECK(state IN('PENDING','ACCEPTED','DECLINED')),
                resolved_at TEXT,
                resolved_by INTEGER REFERENCES operator_account(id),
                resolution TEXT NOT NULL DEFAULT '',
                CHECK(from_clinic_id<>to_clinic_id)
            )""")
            c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS pending_patient_referral
                ON patient_referral(patient_id,from_clinic_id,to_clinic_id) WHERE state='PENDING'""")
            c.execute("""CREATE TABLE IF NOT EXISTS temporary_clinic_access(
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES operator_account(id),
                clinic_id INTEGER NOT NULL REFERENCES clinic(id),
                expires_at TEXT NOT NULL,
                reason TEXT NOT NULL,
                revoked_at TEXT
            )""")
            c.execute("""CREATE TABLE IF NOT EXISTS store_month_target(
                clinic_id INTEGER NOT NULL REFERENCES clinic(id),
                month_start TEXT NOT NULL,
                receipt_cents INTEGER NOT NULL CHECK(receipt_cents>0),
                PRIMARY KEY(clinic_id,month_start)
            )""")
            c.execute("""CREATE TABLE IF NOT EXISTS cash_handoff(
                id INTEGER PRIMARY KEY,
                clinic_id INTEGER NOT NULL REFERENCES clinic(id),
                business_day TEXT NOT NULL,
                channel TEXT NOT NULL,
                expected_cents INTEGER NOT NULL,
                counted_cents INTEGER NOT NULL,
                note TEXT NOT NULL,
                operator_id INTEGER NOT NULL REFERENCES operator_account(id),
                created_at TEXT NOT NULL
            )""")
            c.execute("""CREATE TABLE IF NOT EXISTS quarter_report_archive(
                id INTEGER PRIMARY KEY,
                quarter_start TEXT NOT NULL,
                confirmed_at TEXT NOT NULL,
                operator_id INTEGER NOT NULL REFERENCES operator_account(id),
                snapshot_json TEXT NOT NULL
            )""")
            from .chairs import upgrade_chairs
            upgrade_chairs(c)
            if not c.execute("SELECT 1 FROM auth_profile").fetchone():
                if cfg.production and (cfg.seed_demo or len(cfg.admin_password) < 12):
                    raise RuntimeError("生产模式须关闭演示种子，并通过 ADC_ADMIN_PASSWORD 设置至少12位的初始密码。")
                seed(c, cfg)
            if cfg.production and c.execute("SELECT value FROM app_meta WHERE key='demo_seed'").fetchone()[0] == "1":
                raise RuntimeError("演示数据库不能直接以生产模式启动，请为正式部署使用独立数据库。")
            if c.execute("SELECT value FROM app_meta WHERE key='demo_seed'").fetchone()[0] == "1":
                c.executemany("UPDATE clinic SET name=? WHERE clinic_code=? AND name=?", [
                    ("门店一", "GZ01", "ADC 天河门诊"),
                    ("门店二", "GZ02", "ADC 越秀门诊"),
                ])
            if cfg.secure or cfg.production:
                from .security import verify_password, DEMO_PASSWORD
                if any(verify_password(DEMO_PASSWORD, r[0]) for r in c.execute("SELECT p.password_hash FROM auth_profile p JOIN operator_account a ON a.id=p.account_id WHERE a.enabled=1")):
                    raise RuntimeError("公网启动被阻止：仍有账号使用本地默认演示密码。请使用独立数据库或先更换密码。")
            for code, name in (("Q01", "口腔医学"), ("Q02", "牙体牙髓专业")):
                c.execute("INSERT OR IGNORE INTO qualification(qualification_code,name) VALUES(?,?)", (code, name))
            from .chairs import upgrade_chairs
            upgrade_chairs(c)
            c.execute("""CREATE TABLE IF NOT EXISTS treatment_followup(
              id INTEGER PRIMARY KEY, visit_id INTEGER NOT NULL REFERENCES visit(id),
              patient_id INTEGER NOT NULL REFERENCES patient(id), clinic_id INTEGER NOT NULL REFERENCES clinic(id),
              dentist_id INTEGER NOT NULL REFERENCES dentist(id), title TEXT NOT NULL, due_date TEXT NOT NULL,
              note TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'OPEN' CHECK(state IN('OPEN','DONE','CANCELLED')),
              appointment_id INTEGER REFERENCES appointment(id), completed_visit_id INTEGER REFERENCES visit(id),
              revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
              resolution TEXT NOT NULL DEFAULT '')""")


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(c, sql, args=(), required=True):
    r = c.execute(sql, args).fetchone()
    if not r and required:
        raise BusinessError("未找到记录，或该记录不在当前授权范围内。", 404)
    return dict(r) if r else None


def insert(c, table, **values):
    keys = list(values)
    return c.execute(
        f"INSERT INTO {table} ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})",
        list(values.values()),
    ).lastrowid


def audit(c, user, action, entity, entity_id, detail, stamp, clinic_id=None):
    insert(c, "audit_log", actor_id=user["id"], clinic_id=clinic_id, action=action,
           entity_type=entity, entity_id=str(entity_id),
           detail_json=json.dumps(detail, ensure_ascii=False), created_at=stamp)


def command(c, user, operation, request_key, body, stamp, execute: Callable, secret=None):
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    old = one(c, "SELECT * FROM command_receipt WHERE request_key=?", (request_key,), False)
    if old:
        if old["actor_id"] != user["id"] or old["operation"] != operation or old["body_hash"] != digest:
            raise BusinessError("该请求编号已用于不同操作，请刷新后重试。", 409)
        if secret is not None:
            from .security import verify_password
            if not old["secret_hash"] or not verify_password(secret, old["secret_hash"]):
                raise BusinessError("同一请求编号不能更换账号初始密码。", 409)
        return {**json.loads(old["result_json"]), "replayed": True}
    result = execute()
    secret_hash = None
    if secret is not None:
        from .security import hash_password
        secret_hash = hash_password(secret)
    insert(c, "command_receipt", request_key=request_key, actor_id=user["id"],
           operation=operation, body_hash=digest, result_json=json.dumps(result, ensure_ascii=False),
           created_at=stamp, secret_hash=secret_hash)
    return result
