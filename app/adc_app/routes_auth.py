from datetime import date, datetime, timedelta
from .listing import filters,paginate
import secrets
import time
from fastapi import APIRouter, Depends, Request, Response
from .common import current_user, mutate
from .db import BusinessError, one, rows, insert, audit
from .security import actor, hash_password, verify_password, token_hash, require_role, require_clinic, ROLES, revalidate_write, public_password, DEMO_PASSWORD, staff_cookie
from .models import Login, PasswordChange, UserInput, UserEnabled, UserAccess, PasswordReset, KeyInput, Text
from .domain import stamp

router = APIRouter(prefix="/api")
DUMMY_PASSWORD_HASH = hash_password("not-a-real-account-password")


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response):
    db = request.app.state.db
    key = token_hash((request.client.host if request.client else "unknown") + "|" + body.username.lower())
    epoch = int(time.time())
    failure = None
    cookie = staff_cookie(request)
    with db.write() as c:
        c.execute("DELETE FROM login_attempt WHERE attempt_at<?", (epoch-300,))
        if c.execute("SELECT COUNT(*) FROM login_attempt WHERE login_key=?", (key,)).fetchone()[0] >= 6:
            raise BusinessError("尝试次数过多，请5分钟后重试。", 429)
        account = one(c, """SELECT a.*,p.password_hash FROM operator_account a JOIN auth_profile p ON p.account_id=a.id
                    WHERE a.login_name=?""", (body.username,), False)
        valid = verify_password(body.password, account["password_hash"] if account else DUMMY_PASSWORD_HASH)
        if not account or not valid or not account["enabled"]:
            insert(c, "login_attempt", login_key=key, attempt_at=epoch)
            failure = BusinessError("账号或密码不正确，或账号已停用。", 401)
        else:
            c.execute("DELETE FROM login_attempt WHERE login_key=?", (key,))
            c.execute("DELETE FROM auth_session WHERE expires_at<=?", (epoch,))
            old = request.cookies.get(cookie)
            if old:
                c.execute("DELETE FROM auth_session WHERE token_hash=?", (token_hash(old),))
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
            insert(c, "auth_session", token_hash=token_hash(token), account_id=account["id"], csrf_token=csrf,
                   expires_at=epoch+8*3600, created_at=db.settings.stamp())
            user = actor(c, account["id"], db.settings.stamp())
            audit(c, user, "auth.login", "account", user["id"], {}, db.settings.stamp())
    if failure:
        raise failure
    course = cookie == "adc_course_session"
    response.set_cookie(cookie, token, httponly=True,
                        secure=(db.settings.production or db.settings.secure or getattr(request.app.state, "course_https", False)),
                        samesite="strict", max_age=8*3600, path="/demo/" if course else "/")
    return {"user": user, "csrf_token": csrf}


@router.get("/auth/me")
def me(user=Depends(current_user)):
    return {"user": {k:v for k,v in user.items() if k!="csrf_token"}, "csrf_token": user["csrf_token"]}


@router.post("/auth/logout")
def logout(request: Request, response: Response, user=Depends(current_user)):
    cookie = staff_cookie(request)
    with request.app.state.db.write() as c:
        c.execute("DELETE FROM auth_session WHERE token_hash=?", (token_hash(request.cookies[cookie]),))
    response.delete_cookie(cookie, path="/demo/" if cookie=="adc_course_session" else "/",
                           secure=(request.app.state.db.settings.production or request.app.state.db.settings.secure or getattr(request.app.state, "course_https", False)),
                           httponly=True, samesite="strict")
    return {"ok": True}


@router.post("/auth/password")
def change_password(body: PasswordChange, request: Request, response: Response, user=Depends(current_user)):
    db=request.app.state.db
    with db.write() as c:
        user=revalidate_write(c,request,user,allow_password_change=True)
        public_password(db.settings, body.new_password)
        p=one(c,"SELECT * FROM auth_profile WHERE account_id=?",(user["id"],))
        if not verify_password(body.old_password,p["password_hash"]):
            raise BusinessError("原密码不正确。",403)
        if verify_password(body.new_password,p["password_hash"]):
            raise BusinessError("新密码不能与原密码相同。")
        c.execute("UPDATE auth_profile SET password_hash=?,must_change_password=0 WHERE account_id=?",(hash_password(body.new_password),user["id"]))
        c.execute("DELETE FROM auth_session WHERE account_id=?",(user["id"],))
        audit(c,user,"auth.password_changed","account",user["id"],{},db.settings.stamp())
    response.delete_cookie("adc_session",path="/")
    return {"ok":True,"message":"密码已修改，请重新登录。"}


@router.get("/users")
def users(request: Request,user=Depends(current_user)):
    require_role(user,"admin")
    with request.app.state.db.read() as c:
        result=rows(c,"""SELECT a.id,a.login_name,a.display_name,a.enabled,p.role,p.dentist_id
                        FROM operator_account a JOIN auth_profile p ON p.account_id=a.id ORDER BY a.id""")
        for row in result:
            row["clinic_ids"]=[x["clinic_id"] for x in c.execute("SELECT clinic_id FROM account_clinic WHERE account_id=?",(row["id"],))]
        return result


@router.post("/users")
def create_user(body: UserInput,request: Request,user=Depends(current_user)):
    def action(c,u,now):
        if (body.role=="dentist") != (body.dentist_id is not None):
            raise BusinessError("医生账号必须关联牙医，其他岗位不关联牙医身份。")
        if body.dentist_id:
            one(c,"SELECT id FROM dentist WHERE id=? AND active=1",(body.dentist_id,))
        for cid in set(body.clinic_ids):
            one(c,"SELECT id FROM clinic WHERE id=?",(cid,))
        uid=insert(c,"operator_account",login_name=body.login_name,display_name=body.display_name)
        insert(c,"auth_profile",account_id=uid,password_hash=hash_password(body.password),role=body.role,dentist_id=body.dentist_id,must_change_password=1)
        for cid in set(body.clinic_ids):
            insert(c,"account_clinic",account_id=uid,clinic_id=cid)
        return {"id":uid}
    # Passwords must never be retained in the idempotency receipt or audit.
    # The password uses salted scrypt hashes; the request digest excludes plaintext secrets.
    return mutate(request,user,"user.create",body,["admin"],action)


@router.patch("/users/{account_id}/enabled")
def enable_user(account_id:int,body:UserEnabled,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        one(c,"SELECT id FROM operator_account WHERE id=?",(account_id,))
        if account_id==u["id"] and not body.enabled:
            raise BusinessError("不能停用当前登录账号，请由其他管理员办理。")
        if body.enabled and (request.app.state.db.settings.production or request.app.state.db.settings.secure):
            password=one(c,"SELECT password_hash FROM auth_profile WHERE account_id=?",(account_id,))["password_hash"]
            if verify_password(DEMO_PASSWORD,password):raise BusinessError("请先重置默认演示密码，再启用账号。")
        c.execute("UPDATE operator_account SET enabled=? WHERE id=?",(int(body.enabled),account_id))
        if not body.enabled:c.execute("DELETE FROM auth_session WHERE account_id=?",(account_id,))
        return {"id":account_id,"enabled":body.enabled}
    return mutate(request,user,f"user.enabled:{account_id}",body,["admin"],action)


@router.get("/audit")
def audit_list(request: Request,limit:int=100,page:int|None=None,page_size:int=25,q:str="",
               date_from:date|None=None,date_to:date|None=None,user=Depends(current_user)):
    require_role(user,"admin")
    with request.app.state.db.read() as c:
        args=[]
        where=filters("1=1",args,q,["a.display_name","l.action","l.entity_id"],"l.created_at",date_from,date_to)
        sql="SELECT l.*,a.display_name FROM audit_log l LEFT JOIN operator_account a ON a.id=l.actor_id WHERE "+where
        if page is not None:return paginate(c,sql,args,page,page_size,"l.id DESC")
        return rows(c,sql+" ORDER BY l.id DESC LIMIT ?",[*args,min(max(limit,1),300)])


@router.put("/users/{account_id}/access")
def user_access(account_id:int,body:UserAccess,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        one(c,"SELECT id FROM operator_account WHERE id=?",(account_id,))
        if account_id==u["id"] and body.role!="admin":
            raise BusinessError("不能移除自己的系统管理员身份。")
        if (body.role=="dentist")!=(body.dentist_id is not None):
            raise BusinessError("医生岗位必须关联牙医，其他岗位不关联牙医。")
        if body.dentist_id:one(c,"SELECT id FROM dentist WHERE id=?",(body.dentist_id,))
        for cid in set(body.clinic_ids):one(c,"SELECT id FROM clinic WHERE id=?",(cid,))
        c.execute("UPDATE auth_profile SET role=?,dentist_id=? WHERE account_id=?",(body.role,body.dentist_id,account_id))
        c.execute("DELETE FROM account_clinic WHERE account_id=?",(account_id,))
        c.execute("UPDATE temporary_clinic_access SET revoked_at=? WHERE account_id=? AND revoked_at IS NULL",(now,account_id))
        for cid in set(body.clinic_ids):insert(c,"account_clinic",account_id=account_id,clinic_id=cid)
        c.execute("DELETE FROM auth_session WHERE account_id=?",(account_id,))
        return {"id":account_id}
    return mutate(request,user,f"user.access:{account_id}",body,["admin"],action)


class TemporaryAccess(KeyInput):
    account_id: int
    clinic_id: int
    expires_at: datetime
    reason: Text


@router.get("/temporary-access")
def temporary_access(request:Request,user=Depends(current_user)):
    require_role(user,"admin")
    db=request.app.state.db
    with db.read() as c:
        return rows(c,"""SELECT t.*,a.display_name,k.name AS clinic_name,
            (t.revoked_at IS NULL AND t.expires_at>?) AS active
            FROM temporary_clinic_access t JOIN operator_account a ON a.id=t.account_id
            JOIN clinic k ON k.id=t.clinic_id ORDER BY active DESC,t.id DESC LIMIT 100""",(db.settings.stamp(),))


@router.post("/temporary-access")
def grant_temporary_access(body:TemporaryAccess,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        require_clinic(u,body.clinic_id)
        end=stamp(body.expires_at)
        if end<=now or end>stamp(datetime.fromisoformat(now)+timedelta(days=30)):
            raise BusinessError("到期时间须在未来 30 天内。")
        target=actor(c,body.account_id,now)
        require_role(target,"front","dentist","manager")
        one(c,"SELECT id FROM clinic WHERE id=?",(body.clinic_id,))
        if body.clinic_id in target["clinic_ids"]:
            raise BusinessError("该员工已有这家门店的访问权限。",409)
        identifier=insert(c,"temporary_clinic_access",account_id=body.account_id,clinic_id=body.clinic_id,
                          expires_at=end,reason=body.reason)
        return {"id":identifier,"account_id":body.account_id,"clinic_id":body.clinic_id,"expires_at":end}
    return mutate(request,user,"temporary_access.grant",body,["admin"],action)


@router.post("/temporary-access/{identifier}/revoke")
def revoke_temporary_access(identifier:int,body:KeyInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        changed=c.execute("""UPDATE temporary_clinic_access SET revoked_at=?
            WHERE id=? AND revoked_at IS NULL AND expires_at>?""",(now,identifier,now))
        if not changed.rowcount:
            raise BusinessError("该临时授权已失效或不存在。",409)
        return {"id":identifier}
    return mutate(request,user,f"temporary_access.revoke:{identifier}",body,["admin"],action)


@router.post("/users/{account_id}/reset-password")
def reset_password(account_id:int,body:PasswordReset,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        if account_id == u["id"]:
            raise BusinessError("本人密码请通过修改本人密码办理。")
        target=one(c,"SELECT * FROM auth_profile WHERE account_id=?",(account_id,))
        if verify_password(body.password,target["password_hash"]):
            raise BusinessError("重置密码不能与该账号当前密码相同。")
        c.execute("UPDATE auth_profile SET password_hash=?,must_change_password=1 WHERE account_id=?",
                  (hash_password(body.password),account_id))
        c.execute("DELETE FROM auth_session WHERE account_id=?",(account_id,))
        audit(c,u,"user.password_reset_reason","account",account_id,{"reason":body.reason},now)
        return {"id":account_id,"must_change_password":True}
    return mutate(request,user,f"user.password_reset:{account_id}",body,["admin"],action)
