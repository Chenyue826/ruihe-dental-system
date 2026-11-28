import base64
import hashlib
import hmac
import secrets
import time
from .db import BusinessError, one, rows

ROLES = {"front": "前台", "dentist": "接诊医生", "finance": "财务", "manager": "店长", "executive": "总经理", "admin": "系统管理员"}
DEMO_PASSWORD = "AdcDemo2026!"


def hash_password(password):
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(key).decode()


def verify_password(password, encoded):
    try:
        kind, salt, expected = encoded.split("$")
        if kind != "scrypt":
            return False
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, base64.b64decode(expected))
    except (ValueError, TypeError):
        return False


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def actor(c, account_id, now):
    u = one(c, """SELECT a.id,a.login_name,a.display_name,a.enabled,p.role,p.dentist_id,p.must_change_password
          FROM operator_account a JOIN auth_profile p ON p.account_id=a.id WHERE a.id=? AND a.enabled=1""",
            (account_id,), False)
    if not u:
        raise BusinessError("登录已失效，请重新登录。", 401)
    u["clinic_ids"] = [r["clinic_id"] for r in c.execute("""SELECT clinic_id FROM account_clinic WHERE account_id=?
        UNION SELECT clinic_id FROM temporary_clinic_access WHERE account_id=? AND revoked_at IS NULL AND expires_at>?
        ORDER BY clinic_id""",(account_id,account_id,now))]
    u["role_label"] = ROLES[u["role"]]
    return u


def require_role(user, *roles):
    if user["role"] not in roles:
        raise BusinessError("当前岗位无权办理此项业务。", 403)


def require_clinic(user, clinic_id):
    if clinic_id not in user["clinic_ids"]:
        raise BusinessError("该门诊不在当前账号的授权范围内。", 403)


def staff_cookie(request):
    return "adc_course_session" if getattr(request.app.state, "course_roles", None) else "adc_session"


def revalidate_write(c, request, user, allow_password_change=False):
    session=c.execute("SELECT 1 FROM auth_session WHERE token_hash=? AND account_id=? AND expires_at>?",
                      (token_hash(request.cookies.get(staff_cookie(request), "")),user["id"],int(time.time()))).fetchone()
    if not session:raise BusinessError("登录已失效，请重新登录。",401)
    fresh=actor(c,user["id"],request.app.state.db.settings.stamp())
    if fresh["must_change_password"] and not allow_password_change:
        raise BusinessError("请先修改初始密码。",403)
    return fresh


def authenticate(db, request):
    token = request.cookies.get(staff_cookie(request), "")
    if not token:
        raise BusinessError("请先登录。", 401)
    with db.read() as c:
        s = one(c, "SELECT * FROM auth_session WHERE token_hash=? AND expires_at>?", (token_hash(token), int(time.time())), False)
        if not s:
            raise BusinessError("登录已失效，请重新登录。", 401)
        u = actor(c, s["account_id"],db.settings.stamp())
        u["csrf_token"] = s["csrf_token"]
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), s["csrf_token"]):
                raise BusinessError("页面校验已失效，请刷新后重试。", 403)
        if u["must_change_password"] and request.url.path not in ("/api/auth/me", "/api/auth/password", "/api/auth/logout"):
            raise BusinessError("请先修改管理员重置的初始密码。", 403)
        return u


def public_password(settings, value):
    if (settings.production or settings.secure) and value == DEMO_PASSWORD:
        raise BusinessError("公网环境不能使用本地默认演示密码，请设置其他密码。")
