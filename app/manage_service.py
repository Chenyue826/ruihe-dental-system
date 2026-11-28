"""Local Linux/WSL background service control. Never signals an unrelated process."""
import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT=Path(__file__).resolve().parent
RUNTIME=Path(os.getenv("ADC_RUNTIME_DIR",str(ROOT/"data"/"runtime")))
STATE=RUNTIME/"server.json"
CONFIG=RUNTIME/"config.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def save(path, value):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
    temp.replace(path)


def owns(s):
    if not s.get("pid") or not s.get("instance"):return False
    try:
        env=Path(f'/proc/{s["pid"]}/environ').read_bytes().split(b"\0")
        return ("ADC_INSTANCE_ID="+s["instance"]).encode() in env
    except (FileNotFoundError,PermissionError,ProcessLookupError):return False


def health(port):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/health",timeout=1) as r:return json.load(r)
    except Exception:return {}


def start():
    old=read(STATE)
    if owns(old):
        if health(old["port"]).get("instance")==old["instance"]:
            print(f'Already running: http://localhost:{old["port"]}/');return
        raise RuntimeError("The managed process is still starting or not responding. Check server.log; do not start a duplicate.")
    config=read(CONFIG)
    port=int(os.getenv("ADC_PORT",str(config.get("port",8080))))
    host=os.getenv("ADC_HOST",config.get("host","0.0.0.0"))
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try:probe.bind((host,port))
        except OSError:raise RuntimeError(f"Port {port} is occupied. The existing process was not stopped.")
    env=os.environ.copy()
    instance=secrets.token_hex(24)
    env.update(ADC_INSTANCE_ID=instance,ADC_PORT=str(port),ADC_HOST=host,ADC_LOG_FILE=str(RUNTIME/"server.log"))
    if "ADC_DATABASE" not in env and config.get("database"):env["ADC_DATABASE"]=config["database"]
    with open(RUNTIME/"launcher.log","ab") as log:
        process=subprocess.Popen([sys.executable,str(ROOT/"run.py")],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                                 stdout=log,stderr=log,start_new_session=True,close_fds=True)
    state={"pid":process.pid,"instance":instance,"port":port,"host":host,"database":env.get("ADC_DATABASE",str(ROOT/"data/adc.sqlite"))}
    save(STATE,state)
    for _ in range(120):
        if process.poll() is not None:raise RuntimeError("Startup failed. See "+str(RUNTIME/"launcher.log"))
        if health(port).get("instance")==instance:
            print(f"Running in background: http://localhost:{port}/");print("Log:",RUNTIME/"server.log");return
        time.sleep(.25)
    # Only stop the process started by this call if startup never became healthy.
    if owns(state):os.kill(process.pid,signal.SIGTERM)
    raise RuntimeError("Startup timed out. Check launcher.log and server.log.")


def stop():
    s=read(STATE)
    if not owns(s):
        print("No managed service is running; unrelated processes were left untouched.");return
    os.kill(s["pid"],signal.SIGTERM)
    for _ in range(120):
        if not owns(s) and health(s["port"]).get("instance")!=s["instance"]:
            STATE.unlink(missing_ok=True);print("Stopped.");return
        time.sleep(.25)
    raise RuntimeError("Service is still shutting down; no forced termination was sent.")


def restore_to_new(source):
    from adc_app.backup import restore,snapshot
    source=Path(source).resolve()
    if not source.is_file():raise ValueError("Backup file does not exist.")
    # Validate first, before stopping a healthy service.
    import sqlite3
    with sqlite3.connect(source.as_uri()+"?mode=ro",uri=True) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("Invalid backup.")
        for table in ("auth_profile","auth_session","patient","visit","invoice","app_meta"):
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():raise ValueError("Not an ADC backup.")
    old=read(STATE)
    was_running=owns(old)
    config=read(CONFIG)
    effective={**config}
    if was_running:
        effective.update({k:old[k] for k in ("database","port","host")})
    else:
        effective.update(database=os.getenv("ADC_DATABASE",config.get("database",str(ROOT/"data/adc.sqlite"))),
                         port=int(os.getenv("ADC_PORT",str(config.get("port",8080)))),host=os.getenv("ADC_HOST",config.get("host","0.0.0.0")))
    current=Path(effective["database"]).resolve()
    target=current.parent/("restored-"+time.strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(4)+".sqlite")
    restore(source,target)
    def start_configured():
        saved={k:os.environ.pop(k,None) for k in ("ADC_DATABASE","ADC_PORT","ADC_HOST")}
        try:start()
        finally:
            for k,v in saved.items():
                if v is not None:os.environ[k]=v
    if was_running:stop()
    try:
        if current.exists():snapshot(current,current.parent/"backups"/("adc-"+time.strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(4)+".sqlite"))
        save(CONFIG,{**effective,"database":str(target)})
        start_configured()
    except Exception as original:
        # A failed new instance is ours; finish stopping it before recovery.
        failed=read(STATE)
        if owns(failed) and failed.get("instance")!=old.get("instance"):stop()
        save(CONFIG,effective if was_running else config)
        if was_running:
            try:start_configured()
            except Exception as recovery:raise RuntimeError(f"Restore failed ({original}); original service could not restart ({recovery}). Original database retained at {current}.") from original
        raise
    print("Restored to new database:",target)
    print("Previous database retained:",current)


def main():
    parser=argparse.ArgumentParser(description="ADC background service control (Linux/WSL)")
    parser.add_argument("action",choices=["start","stop","restart","status","restore"])
    parser.add_argument("--source",type=Path)
    args=parser.parse_args()
    if sys.platform!="linux":
        parser.error("This command requires Linux or WSL.")
    import fcntl
    RUNTIME.mkdir(parents=True,exist_ok=True)
    with open(RUNTIME/"control.lock","a+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.action=="start":start()
        elif args.action=="stop":stop()
        elif args.action=="restart":stop();start()
        elif args.action=="restore":
            if not args.source:parser.error("restore requires --source")
            restore_to_new(args.source)
        else:
            s=read(STATE);print(json.dumps({"running":owns(s),"healthy":bool(s and health(s.get("port",8080)).get("instance")==s.get("instance")),"port":s.get("port",8080),"log":str(RUNTIME/"server.log")},ensure_ascii=False))


if __name__=="__main__":
    try:main()
    except Exception as exc:print("ADC:",exc,file=sys.stderr);sys.exit(1)
