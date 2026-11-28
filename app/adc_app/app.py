from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
import logging
import mimetypes
import os
import re
import secrets
import sqlite3
from tempfile import TemporaryDirectory
from threading import Lock
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from .db import Database, Settings, BusinessError


def create_app(settings=None, *, demo=False):
    settings=settings or Settings.from_env()
    db=Database(settings)
    @asynccontextmanager
    async def lifespan(app):
        db.initialize()
        from .maintenance import BackupWorker
        worker=BackupWorker(db) if settings.backup_worker else None
        if worker:worker.start()
        try:
            yield
        finally:
            if worker:worker.stop()
            demo_folder=getattr(app.state,"demo_folder",None)
            if demo_folder:demo_folder.cleanup()
    app=FastAPI(title="瑞禾口腔 · 门诊管理",version="0.2.0",lifespan=lifespan,
                docs_url=None if (demo or settings.production or settings.secure) else "/api/docs",
                openapi_url=None if (demo or settings.production or settings.secure) else "/api/openapi.json",
                redoc_url=None)
    from .http_limits import BodyLimitMiddleware
    app.add_middleware(BodyLimitMiddleware, limit=2_000_000)
    app.state.db=db

    @app.exception_handler(BusinessError)
    async def business_error(request,exc):
        return JSONResponse({"detail":exc.message},status_code=exc.status)

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error(request,exc):
        text=str(exc)
        mapping={
          "patient or dentist booking overlap":"医生或患者在该时段已有预约。",
          "dentist schedule overlap":"医生出诊时段与已有安排重叠。",
          "operatory unavailable or overlapping":"诊室不可用，或已有时段占用。",
          "dental chair unavailable or overlapping":"牙椅不可用、正在停用，或与预约及消毒准备时段冲突。",
          "appointment outside active schedule":"预约超出有效出诊时段。",
          "confirmed receipt exceeds current invoice balance":"核验收款超过当前未收余额。",
          "refund exceeds original receipt":"退款累计金额超过原已核收款。",
          "payment_entry.channel, payment_entry.evidence_no":"这笔渠道凭据已登记，不能重复计款。",
          "invoice version must move forward":"不能将结算退回旧版本。",
          "reschedule existing bookings before reducing schedule":"该排班仍有有效预约，请先办理改约。",
        }
        message=next((v for k,v in mapping.items() if k in text),"数据与当前业务状态冲突，请刷新核对后重试。")
        logging.getLogger("adc").info("Constraint rejected: %s",text)
        return JSONResponse({"detail":message},status_code=409)

    @app.exception_handler(sqlite3.OperationalError)
    async def database_error(request,exc):
        if "locked" in str(exc).lower():
            return JSONResponse({"detail":"系统正处理其他提交，请稍后重试。"},status_code=503)
        logging.getLogger("adc").exception("Database operation failed")
        return JSONResponse({"detail":"数据库操作未完成，事务已回滚。"},status_code=500)

    @app.middleware("http")
    async def safety_headers(request:Request,call_next):
        if request.method not in ("GET","HEAD","OPTIONS"):
            origin=request.headers.get("origin")
            if origin:
                o=urlsplit(origin)
                if o.netloc.lower()!=request.headers.get("host","").lower() or o.scheme not in ("http","https"):
                    return JSONResponse({"detail":"请从系统本身的页面提交请求。"},status_code=403)
            try:
                length = int(request.headers.get("content-length", "0") or "0")
            except ValueError:
                return JSONResponse({"detail":"请求长度格式不正确。"}, status_code=400)
            if length>2_000_000:
                return JSONResponse({"detail":"提交内容过大。"},status_code=413)
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="same-origin"
        response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'self'"
        if request.url.path.startswith(("/api/","/demo/api/")):
            response.headers["Cache-Control"]="no-store"
        return response

    from .routes_auth import router as auth
    from .routes_patients import router as patients
    from .routes_appointments import router as appointments
    from .routes_clinical import router as clinical
    from .routes_finance import router as finance
    from .routes_resources import router as resources
    from .routes_maintenance import router as maintenance
    from .routes_exports import router as exports
    from .routes_followup import router as followup
    app.include_router(followup)
    from .routes_portal import router as portal
    app.include_router(portal)
    from .routes_portal_changes import router as portal_changes
    app.include_router(portal_changes)
    from .routes_patient_services import router as patient_services
    app.include_router(patient_services)
    from .routes_family import router as family
    app.include_router(family)
    from .routes_patient_files import router as patient_files
    app.include_router(patient_files)
    for router in (auth,patients,appointments,clinical,finance,resources,maintenance,exports):
        app.include_router(router)

    @app.get("/api/health")
    def health():
        return {"status":"ok","version":"0.2.0","instance":os.getenv("ADC_INSTANCE_ID",""),
                "database_backend":"libsql" if settings.remote_url else "sqlite",
                "revision":os.getenv("RENDER_GIT_COMMIT","")}

    from .common import current_user
    from fastapi import Depends
    @app.get("/api/clock")
    def server_clock(user=Depends(current_user)):
        return {"now":db.settings.stamp()}

    static=Path(__file__).parent/"static"
    # Windows can register CSS as application/x-css, which browsers reject with nosniff.
    mimetypes.add_type("text/css", ".css")
    app.mount("/assets",StaticFiles(directory=static/"assets",check_dir=False),name="assets")
    @app.get("/")
    def index():
        if not (static/"index.html").exists():
            return JSONResponse({"detail":"前端尚未构建，请在frontend目录运行npm run build。"},status_code=503)
        return FileResponse(static/"index.html")
    @app.get("/favicon.ico")
    def favicon():
        return JSONResponse({},status_code=204)
    if demo:
        from .db import one
        from .models import Login
        from .routes_auth import login as staff_login
        from .security import ROLES, actor, authenticate, staff_cookie

        course_accounts = {
            "front": "frontdesk",
            "dentist": "dentist_lin",
            "finance": "finance",
            "manager": "manager",
            "executive": "executive",
            "admin": "admin",
        }
        app.state.course_roles = [{"id": role, "label": ROLES[role]} for role in course_accounts]

        @app.post("/api/course/staff-login")
        def course_staff_login(body: Login, request: Request, response: Response):
            if body.username.lower() != "demo" or body.password != "123456":
                raise BusinessError("演示账号或密码不正确。", 401)
            return staff_login(Login(username="frontdesk", password=settings.demo_password), request, response)

        def demo_user(request: Request):
            role = request.headers.get("X-Course-Role", "front")
            if request.method not in ("GET", "HEAD"):
                if role != "front":
                    raise BusinessError("请切换到前台岗位后办理演示预约。", 403)
                return authenticate(db, request)
            if role == "front" and request.cookies.get(staff_cookie(request)):
                try:
                    return authenticate(db, request)
                except BusinessError as error:
                    if error.status != 401:
                        raise
            name = course_accounts.get(role, course_accounts["front"])
            with db.read() as c:
                account=one(c,"SELECT id FROM operator_account WHERE login_name=?",(name,))
                return {**actor(c,account["id"],settings.stamp()),"csrf_token":""}

        app.dependency_overrides[current_user]=demo_user
    else:
        demo_lock=Lock()

        def initialize_demo():
            with demo_lock:
                if getattr(app.state,"course_demo",None) is None:
                    folder=TemporaryDirectory(prefix="ruihe-course-")
                    try:
                        demo_settings = Settings(db_path=Path(folder.name)/"course.sqlite", demo_password=secrets.token_urlsafe(24))
                        course=create_app(demo_settings,demo=True)
                        course.state.course_https = settings.production or settings.secure
                        course.state.db.initialize()
                        from .db import insert
                        from .security import hash_password
                        with course.state.db.write() as c:
                            now = demo_settings.stamp()
                            patient_id = 4
                            visit = c.execute("SELECT id FROM visit WHERE patient_id=? AND treatment_confirmed_at IS NOT NULL", (patient_id,)).fetchone()
                            insert(c, "portal_account", patient_id=patient_id, username="demo", password_hash=hash_password("123456"), changed_at=now)
                            insert(c, "portal_publication", visit_id=visit["id"], summary="口腔检查（虚构示例）", instructions="本记录用于课堂演示。", revision=1, published_at=now, operator_id=3)
                    except Exception:
                        folder.cleanup()
                        raise
                    app.state.demo_folder=folder
                    app.state.course_demo=course
                return app.state.course_demo

        async def course_demo(scope, receive, send):
            if scope["type"]!="http":
                return
            path = scope["path"].removeprefix(scope.get("root_path", ""))
            reads = {"/api/portal/me", "/api/portal/availability", "/api/portal/requests", "/api/portal/overview"}
            writes = {"/api/course/staff-login", "/api/auth/logout", "/api/portal/login", "/api/portal/logout", "/api/portal/requests"}
            if scope["method"] in ("GET", "HEAD"):
                permitted = not path.startswith("/api/portal/") or path in reads
            else:
                permitted = scope["method"] == "POST" and (path in writes or re.fullmatch(r"/api/portal-inbox/\d+/confirm|/api/portal/requests/\d+/cancel", path))
            if not permitted:
                response=JSONResponse({"detail":"课程版只开放预约及确认操作。"},status_code=403)
                await response(scope,receive,send)
                return
            course=await run_in_threadpool(initialize_demo)
            await course(scope,receive,send)

        app.mount("/demo",course_demo)
    return app


app=create_app()
