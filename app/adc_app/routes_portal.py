"""Patient access is issued after front-desk identity verification, separate from staff sessions."""
import secrets
import time
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, Request
from pydantic import Field,model_validator
from .models import Model, Key, Text, KeyInput, AppointmentInput
from .common import current_user, mutate
from .security import token_hash, require_role, require_clinic, revalidate_write, hash_password, verify_password
from .db import BusinessError, one, rows, insert, audit
from .domain import patient_access, create_appointment, stamp, visit_access

router = APIRouter(prefix='/api')
DUMMY_HASH=hash_password('portal-nonexistent-account-placeholder')

def initialize(c):
    for sql in (
        '''CREATE TABLE IF NOT EXISTS portal_account(patient_id INTEGER PRIMARY KEY REFERENCES patient(id),
        username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, changed_at TEXT NOT NULL)''',
        '''CREATE TABLE IF NOT EXISTS portal_publication(visit_id INTEGER PRIMARY KEY REFERENCES visit(id),
        summary TEXT NOT NULL, instructions TEXT NOT NULL, revision INTEGER NOT NULL,
        published_at TEXT NOT NULL, operator_id INTEGER NOT NULL REFERENCES operator_account(id))''',
        '''CREATE TABLE IF NOT EXISTS portal_invite(token_hash TEXT PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patient(id),
        expires_at INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0, operator_id INTEGER NOT NULL REFERENCES operator_account(id))''',
        '''CREATE TABLE IF NOT EXISTS portal_session(token_hash TEXT PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patient(id), expires_at INTEGER NOT NULL)''',
        '''CREATE TABLE IF NOT EXISTS portal_request(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patient(id),
        clinic_id INTEGER NOT NULL REFERENCES clinic(id), preferred_at TEXT NOT NULL, need TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'PENDING' CHECK(state IN ('PENDING','CONFIRMED','DECLINED','CANCELLED')),
        note TEXT NOT NULL DEFAULT '', appointment_id INTEGER REFERENCES appointment(id), request_key TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(patient_id,request_key))''',
    ): c.execute(sql)
    if 'verified_until' not in {r['name'] for r in c.execute('PRAGMA table_info(portal_session)')}:
        c.execute('ALTER TABLE portal_session ADD COLUMN verified_until INTEGER NOT NULL DEFAULT 0')

class Exchange(Model):
    code: str = Field(min_length=30, max_length=150)

class Booking(Model):
    clinic_id: int
    preferred_at: datetime
    need: Text
    request_key: Key
    dentist_id:int|None=None
    chair_id:int|None=None
    duration_minutes:int|None=Field(default=None,ge=5,le=240,multiple_of=5)
    @model_validator(mode='after')
    def resources(self):
        if any(x is not None for x in (self.dentist_id,self.chair_id,self.duration_minutes)) and not all(x is not None for x in (self.dentist_id,self.chair_id,self.duration_minutes)):
            raise ValueError('选择号源时需同时提交医生、牙椅和时长')
        return self

class Decline(KeyInput):
    reason: Text

class PatientLogin(Model):
    username: str = Field(min_length=4,max_length=40,pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_.-]{3,39}$')
    password: str = Field(min_length=1,max_length=128)

class PatientAccount(PatientLogin):
    password: str = Field(min_length=12,max_length=128)

def session(c,pid,verified_until=0):
    token=secrets.token_urlsafe(32)
    c.execute('DELETE FROM portal_session WHERE expires_at<=?',(int(time.time()),))
    c.execute('INSERT INTO portal_session(token_hash,patient_id,expires_at,verified_until) VALUES(?,?,?,?)',
        (token_hash(token),pid,int(time.time())+86400,verified_until))
    return {'token':token,'expires_in':86400}

@router.post('/portal/login')
def patient_login(body:PatientLogin,request:Request):
    epoch=int(time.time());username=body.username.lower()
    account_key=token_hash('portal-account|'+username)
    host_key=token_hash('portal-host|'+(request.client.host if request.client else 'unknown'))
    failure=None;result=None
    with request.app.state.db.write() as c:
        c.execute('DELETE FROM login_attempt WHERE attempt_at<?',(epoch-300,))
        if c.execute('SELECT count(*) FROM login_attempt WHERE login_key=?',(account_key,)).fetchone()[0]>=6 or c.execute('SELECT count(*) FROM login_attempt WHERE login_key=?',(host_key,)).fetchone()[0]>=30:
            raise BusinessError('尝试次数过多，请5分钟后重试。',429)
        a=one(c,'SELECT patient_id,password_hash FROM portal_account WHERE username=?',(username,),False)
        valid=verify_password(body.password,a['password_hash'] if a else DUMMY_HASH)
        if not a or not valid:
            c.executemany('INSERT INTO login_attempt VALUES(?,?)',[(account_key,epoch),(host_key,epoch)])
            failure=BusinessError('患者账号或密码不正确。',401)
        else:
            c.execute('DELETE FROM login_attempt WHERE login_key=?',(account_key,))
            result=session(c,a['patient_id'])
    if failure:raise failure
    return result

@router.post('/portal/account')
def patient_account(body:PatientAccount,request:Request):
    db=request.app.state.db
    with db.write() as c:
        pid=identity(c,request,owner=True)
        verified=one(c,'SELECT verified_until FROM portal_session WHERE token_hash=?',
            (token_hash(request.headers['Authorization'][7:]),))
        if verified['verified_until']<=int(time.time()):
            raise BusinessError('设置或找回账号前，请用前台重新核验的一次性连接码登录。',403)
        username=body.username.lower()
        existing=one(c,'SELECT patient_id FROM portal_account WHERE username=?',(username,),False)
        if existing and existing['patient_id']!=pid:raise BusinessError('此账号名不可用，请换一个。',409)
        c.execute('''INSERT INTO portal_account VALUES(?,?,?,?) ON CONFLICT(patient_id) DO UPDATE
          SET username=excluded.username,password_hash=excluded.password_hash,changed_at=excluded.changed_at''',
          (pid,username,hash_password(body.password),db.settings.stamp()))
        c.execute('DELETE FROM portal_session WHERE patient_id=?',(pid,))
        return session(c,pid)

class Publication(KeyInput):
    summary: Text
    instructions: str = Field(min_length=1,max_length=4000)
    expected_revision: int = Field(ge=0)

@router.get('/visits/{vid}/patient-publication')
def publication(vid:int,request:Request,user=Depends(current_user)):
    require_role(user,'dentist')
    with request.app.state.db.read() as c:
        visit_access(c,user,vid,clinical=True)
        return one(c,'SELECT summary,instructions,revision,published_at FROM portal_publication WHERE visit_id=?',(vid,),False)

@router.post('/visits/{vid}/patient-publication')
def publish(vid:int,body:Publication,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        v=visit_access(c,u,vid,clinical=True)
        if not v['treatment_confirmed_at']:raise BusinessError('请先确认本次实际治疗，再发布患者摘要。',409)
        old=one(c,'SELECT revision FROM portal_publication WHERE visit_id=?',(vid,),False)
        revision=old['revision'] if old else 0
        if revision!=body.expected_revision:raise BusinessError('发布内容已更新，请重新打开后核对。',409)
        c.execute('''INSERT INTO portal_publication VALUES(?,?,?,?,?,?) ON CONFLICT(visit_id)
          DO UPDATE SET summary=excluded.summary,instructions=excluded.instructions,revision=excluded.revision,
          published_at=excluded.published_at,operator_id=excluded.operator_id''',
          (vid,body.summary,body.instructions,revision+1,now,u['id']))
        return {'id':vid,'revision':revision+1}
    return mutate(request,user,f'portal.publish:{vid}',body,['dentist'],action)

@router.get('/portal/overview')
def overview(request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        appointments=rows(c,'''SELECT a.id,a.starts_at,a.ends_at,a.booking_state,d.name AS doctor,
          k.name AS clinic_name,k.postal_address AS address,a.chief_complaint AS need
          FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id JOIN dentist d ON d.id=s.dentist_id
          JOIN clinic k ON k.id=s.clinic_id WHERE a.patient_id=? ORDER BY a.starts_at DESC LIMIT 100''',(pid,))
        records=rows(c,'''SELECT v.id,v.arrived_at,k.name AS clinic_name,d.name AS doctor,
          p.summary,p.instructions,p.revision,p.published_at FROM portal_publication p JOIN visit v ON v.id=p.visit_id
          JOIN clinic k ON k.id=v.clinic_id JOIN dentist d ON d.id=v.dentist_id
          WHERE v.patient_id=? AND v.treatment_confirmed_at IS NOT NULL ORDER BY v.arrived_at DESC LIMIT 100''',(pid,))
        bills=rows(c,'''SELECT i.id,i.invoice_no,i.issued_at,k.name AS clinic_name,b.total_cents,
          b.net_received_cents,b.outstanding_cents FROM invoice i JOIN visit v ON v.id=i.visit_id
          JOIN clinic k ON k.id=v.clinic_id JOIN v_invoice_balance b ON b.invoice_id=i.id
          WHERE v.patient_id=? ORDER BY i.issued_at DESC LIMIT 100''',(pid,))
        followups=rows(c,'''SELECT f.id,f.title,f.due_date,f.state,k.name AS clinic_name,d.name AS doctor
          FROM treatment_followup f JOIN clinic k ON k.id=f.clinic_id JOIN dentist d ON d.id=f.dentist_id
          WHERE f.patient_id=? AND f.state='OPEN' ORDER BY f.due_date LIMIT 100''',(pid,))
        pending=c.execute("SELECT count(*) FROM portal_request WHERE patient_id=? AND state='PENDING'",(pid,)).fetchone()[0]
        upcoming=c.execute("SELECT count(*) FROM appointment WHERE patient_id=? AND booking_state IN ('CONFIRMED','ARRIVED') AND ends_at>?",(pid,request.app.state.db.settings.stamp())).fetchone()[0]
        return {'appointments':appointments,'records':records,'bills':bills,'followups':followups,
          'pending_requests':pending,'upcoming_appointments':upcoming}

def identity(c, request, owner=False):
    token = request.headers.get('Authorization', '')
    if not token.startswith('Bearer '): raise BusinessError('请先使用门诊提供的连接码登录。',401)
    s = one(c, 'SELECT patient_id FROM portal_session WHERE token_hash=? AND expires_at>?',
            (token_hash(token[7:]), int(time.time())), False)
    if not s: raise BusinessError('患者登录已过期，请重新连接。',401)
    pid=s['patient_id']
    if owner:return pid
    active=request.headers.get('X-Patient-ID','')
    if not active:return pid
    if not active.isdecimal():raise BusinessError('就诊人编号无效。')
    active=int(active)
    if active==pid:return pid
    if not c.execute('SELECT 1 FROM family_grant WHERE caregiver_id=? AND patient_id=? AND revoked_at IS NULL',(pid,active)).fetchone():
        raise BusinessError('家庭成员授权不存在或已撤销，请切回本人。',403)
    return active

@router.post('/portal/invites/{pid}')
def invite(pid:int, body:KeyInput, request:Request, user=Depends(current_user)):
    db=request.app.state.db
    # Credentials are generated afresh and never put in command receipts or audit bodies.
    with db.write() as c:
        u=revalidate_write(c,request,user); require_role(u,'front')
        patient_access(c,u,pid)
        c.execute('UPDATE portal_invite SET used=1 WHERE patient_id=?',(pid,))
        code=secrets.token_urlsafe(32)
        c.execute('INSERT INTO portal_invite VALUES(?,?,?,0,?)',(token_hash(code),pid,int(time.time())+600,u['id']))
        audit(c,u,'portal.invite','patient',pid,{},db.settings.stamp())
    return {'code':code,'expires_in':600}

@router.post('/portal/session')
def exchange(body:Exchange, request:Request):
    with request.app.state.db.write() as c:
        i=one(c,'SELECT * FROM portal_invite WHERE token_hash=? AND used=0 AND expires_at>?',
              (token_hash(body.code),int(time.time())),False)
        if not i: raise BusinessError('连接码无效、已使用或已过期。',401)
        c.execute('UPDATE portal_invite SET used=1 WHERE token_hash=?',(token_hash(body.code),))
        result=session(c,i['patient_id'],int(time.time())+600)
    return result

@router.post('/portal/logout')
def logout(request:Request):
    with request.app.state.db.write() as c:
        identity(c,request,owner=True)
        c.execute('DELETE FROM portal_session WHERE token_hash=?',(token_hash(request.headers['Authorization'][7:]),))
    return {'ok':True}

@router.get('/portal/me')
def me(request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        patient=one(c,'SELECT id,name,patient_no FROM patient WHERE id=?',(pid,))
        clinics=rows(c,'SELECT c.id,c.name FROM clinic c JOIN patient_clinic p ON p.clinic_id=c.id WHERE p.patient_id=?',(pid,))
        owner=identity(c,request,owner=True)
        account=one(c,'SELECT username FROM portal_account WHERE patient_id=?',(owner,),False)
        s=one(c,'SELECT verified_until FROM portal_session WHERE token_hash=?',(token_hash(request.headers['Authorization'][7:]),))
        return {'patient':patient,'clinics':clinics,'account':account,'owner_id':owner,'can_manage_account':pid==owner and s['verified_until']>int(time.time())}

@router.get('/portal/requests')
def mine(request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        return rows(c,'''SELECT r.*,c.name AS clinic_name,a.starts_at AS confirmed_at,a.booking_state
          FROM portal_request r JOIN clinic c ON c.id=r.clinic_id LEFT JOIN appointment a ON a.id=r.appointment_id
          WHERE r.patient_id=? ORDER BY r.id DESC LIMIT 100''',(pid,))

@router.post('/portal/requests')
def book(body:Booking,request:Request):
    db=request.app.state.db
    with db.write() as c:
        pid=identity(c,request)
        old=one(c,'SELECT * FROM portal_request WHERE patient_id=? AND request_key=?',(pid,body.request_key),False)
        preferred=stamp(body.preferred_at)
        if old:
            if (old['clinic_id'],old['preferred_at'],old['need']) != (body.clinic_id,preferred,body.need):
                raise BusinessError('同一提交编号不能用于不同预约，请重新核对。',409)
            if any(old[k]!=getattr(body,k) for k in ('dentist_id','chair_id','duration_minutes')):
                raise BusinessError('号源信息已变化，请重新提交。',409)
            return {'id':old['id'],'state':old['state']}
        if not c.execute('SELECT 1 FROM patient_clinic WHERE patient_id=? AND clinic_id=?',(pid,body.clinic_id)).fetchone():
            raise BusinessError('请先由门诊办理该门店的档案关联。',403)
        now=db.settings.stamp()
        if getattr(request.app.state, "course_roles", None):
            if body.need not in ("常规检查演示", "洁牙预约演示", "复诊预约演示"):
                raise BusinessError("请选择提供的示例项目，避免提交个人资料。")
            c.execute("UPDATE portal_request SET state='CANCELLED',updated_at=? WHERE patient_id=? AND state='PENDING' AND preferred_at<=?", (now,pid,now))
        if not now < preferred <= (db.settings.now()+timedelta(days=30)).strftime('%Y-%m-%d %H:%M:%S'):
            raise BusinessError('请选择未来30天内的期望时间。')
        if c.execute("SELECT count(*) FROM portal_request WHERE patient_id=? AND state='PENDING'",(pid,)).fetchone()[0]>=5:
            raise BusinessError('已有5条待处理申请，请先联系门诊处理。',409)
        if body.dentist_id is not None:
            from .chairs import check_slot
            chair=one(c,'SELECT operatory_id FROM dental_chair WHERE id=?',(body.chair_id,))
            check_slot(c,clinic_id=body.clinic_id,patient_id=pid,dentist_id=body.dentist_id,
              chair_id=body.chair_id,operatory_id=chair['operatory_id'],starts_at=body.preferred_at,duration_minutes=body.duration_minutes)
        rid=insert(c,'portal_request',patient_id=pid,clinic_id=body.clinic_id,preferred_at=preferred,
                   need=body.need,request_key=body.request_key,created_at=now,updated_at=now,
                   dentist_id=body.dentist_id,chair_id=body.chair_id,duration_minutes=body.duration_minutes)
        return {'id':rid,'state':'PENDING'}

@router.post('/portal/requests/{rid}/cancel')
def cancel(rid:int,request:Request):
    with request.app.state.db.write() as c:
        pid=identity(c,request)
        r=one(c,'SELECT * FROM portal_request WHERE id=? AND patient_id=?',(rid,pid))
        if r['state']=='CANCELLED': return {'id':rid}
        if r['state']!='PENDING': raise BusinessError('已处理的预约请联系门诊办理变更。',409)
        c.execute("UPDATE portal_request SET state='CANCELLED',updated_at=? WHERE id=?",(request.app.state.db.settings.stamp(),rid))
    return {'id':rid}

@router.get('/portal-inbox')
def inbox(request:Request,clinic_id:int,user=Depends(current_user)):
    require_role(user,'front');require_clinic(user,clinic_id)
    with request.app.state.db.read() as c:
        return rows(c,'''SELECT r.*,p.name AS patient_name,p.patient_no FROM portal_request r
          JOIN patient p ON p.id=r.patient_id WHERE r.clinic_id=? ORDER BY r.id DESC LIMIT 200''',(clinic_id,))

@router.post('/portal-inbox/{rid}/confirm')
def confirm(rid:int,body:AppointmentInput,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        r=one(c,'SELECT * FROM portal_request WHERE id=?',(rid,));require_clinic(u,r['clinic_id'])
        if r['state']!='PENDING': raise BusinessError('申请已处理，请刷新。',409)
        if r['patient_id']!=body.patient_id or r['clinic_id']!=body.clinic_id:
            raise BusinessError('不能更换申请的患者或门店。',409)
        if stamp(body.starts_at)<now: raise BusinessError('不能安排过去的时间。')
        payload = body.model_dump()
        if getattr(request.app.state, "course_roles", None):
            payload.update(chief_complaint=r["need"], special_need="")
        a=create_appointment(c,u,payload,now)
        c.execute("UPDATE portal_request SET state='CONFIRMED',appointment_id=?,updated_at=? WHERE id=?",(a['id'],now,rid))
        return {'id':rid,'appointment_id':a['id']}
    return mutate(request,user,f'portal.confirm:{rid}',body,['front'],action)

@router.post('/portal-inbox/{rid}/decline')
def decline(rid:int,body:Decline,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        r=one(c,'SELECT * FROM portal_request WHERE id=?',(rid,));require_clinic(u,r['clinic_id'])
        if r['state']!='PENDING':raise BusinessError('申请已处理，请刷新。',409)
        c.execute("UPDATE portal_request SET state='DECLINED',note=?,updated_at=? WHERE id=?",(body.reason,now,rid))
        return {'id':rid}
    return mutate(request,user,f'portal.decline:{rid}',body,['front'],action)
