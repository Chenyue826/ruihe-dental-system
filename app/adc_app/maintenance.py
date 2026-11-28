"""Automatic snapshots while the server is running; manual snapshots are never pruned."""
import json
import sqlite3
import logging
import secrets
import threading
from datetime import datetime, timedelta
from .backup import snapshot_database
from .db import audit

DEFAULT_POLICY = {"enabled": True, "interval_hours": 24, "keep_count": 14}


def read_json(c, key, fallback):
    r = c.execute("SELECT value FROM app_meta WHERE key=?",(key,)).fetchone()
    return json.loads(r[0]) if r else fallback


def put_json(c, key, value):
    c.execute("INSERT INTO app_meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
              (key,json.dumps(value,ensure_ascii=False)))


def status(db):
    with db.read() as c:
        policy=read_json(c,"backup_policy",DEFAULT_POLICY)
        state=read_json(c,"backup_state",{})
    last=state.get("last_success_at")
    next_at=(datetime.fromisoformat(last)+timedelta(hours=policy["interval_hours"])).strftime("%Y-%m-%d %H:%M:%S") if last else None
    return {**policy,**state,"next_run_at":next_at,"worker_enabled":db.settings.backup_worker}


def run_due(db):
    info=status(db)
    if not info["enabled"] or (info["next_run_at"] and info["next_run_at"]>db.settings.stamp()):return False
    directory=db.settings.db_path.parent/"backups"
    name="adc-auto-"+db.settings.now().strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(4)+".sqlite"
    try:
        result=snapshot_database(db,directory/name)
        with db.write() as c:
            put_json(c,"backup_state",{"last_success_at":db.settings.stamp(),"last_file":name,"error":""})
            audit(c,{"id":None},"database.auto_backup","backup",name,result,db.settings.stamp())
        # Only verified successful automatic snapshots count toward automatic retention.
        valid=[]
        for p in sorted(directory.glob("adc-auto-????????-??????-????????.sqlite"),reverse=True):
            c=None
            try:
                c=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)
                if c.execute("PRAGMA integrity_check").fetchone()[0]=="ok" and not list(c.execute("PRAGMA foreign_key_check")) and c.execute("SELECT 1 FROM sqlite_master WHERE name='auth_profile'").fetchone():valid.append(p)
            except sqlite3.Error:
                logging.getLogger("adc").warning("Ignoring incomplete automatic snapshot: %s",p.name)
            finally:
                if c:c.close()
        for p in valid[info["keep_count"]:]:p.unlink()
        return True
    except Exception as exc:
        logging.getLogger("adc").exception("Automatic backup failed")
        with db.write() as c:
            state=read_json(c,"backup_state",{})
            put_json(c,"backup_state",{**state,"error":"备份未完成，请检查服务日志与存储空间。","last_attempt_at":db.settings.stamp()})
        return False


class BackupWorker:
    def __init__(self, db):
        self.db=db
        self.stop_event=threading.Event()
        self.thread=threading.Thread(target=self.run,name="adc-backups",daemon=True)

    def run(self):
        while not self.stop_event.is_set():
            try:run_due(self.db)
            except Exception:logging.getLogger("adc").exception("Backup scheduler check failed")
            if self.stop_event.wait(60):break

    def start(self):self.thread.start()
    def stop(self):self.stop_event.set();self.thread.join(timeout=20)
