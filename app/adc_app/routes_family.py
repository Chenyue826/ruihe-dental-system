"""Explicit patient consent; switching a family member never changes account ownership."""
import secrets,time
from datetime import date
from fastapi import APIRouter,Request,Depends
from pydantic import Field
from .models import Model,KeyInput,Text
from .routes_portal import identity,Exchange
from .security import token_hash,require_clinic
from .db import one,rows,BusinessError,insert
from .common import current_user,mutate
from .domain import patient_access

router=APIRouter(prefix='/api')

def initialize(c):
    c.execute('''CREATE TABLE IF NOT EXISTS family_grant(id INTEGER PRIMARY KEY,
      caregiver_id INTEGER NOT NULL REFERENCES patient(id),patient_id INTEGER NOT NULL REFERENCES patient(id),
      kind TEXT NOT NULL,created_at TEXT NOT NULL,revoked_at TEXT,operator_id INTEGER REFERENCES operator_account(id),
      evidence TEXT NOT NULL DEFAULT '',CHECK(caregiver_id<>patient_id))''')
    c.execute('CREATE UNIQUE INDEX IF NOT EXISTS family_active ON family_grant(caregiver_id,patient_id) WHERE revoked_at IS NULL')
    c.execute('''CREATE TABLE IF NOT EXISTS family_invite(token_hash TEXT PRIMARY KEY,
      patient_id INTEGER NOT NULL REFERENCES patient(id),expires_at INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0)''')

def adult(c,pid,today):
    birth=date.fromisoformat(one(c,'SELECT birth_date FROM patient WHERE id=?',(pid,))['birth_date'])
    return today.year-birth.year-((today.month,today.day)<(birth.month,birth.day))>=18

@router.get('/portal/family')
def family(request:Request):
    with request.app.state.db.read() as c:
        owner=identity(c,request,owner=True)
        own=one(c,'SELECT id,name,patient_no FROM patient WHERE id=?',(owner,))
        granted=rows(c,'''SELECT g.id AS grant_id,p.id,p.name,p.patient_no,g.kind FROM family_grant g
          JOIN patient p ON p.id=g.patient_id WHERE g.caregiver_id=? AND g.revoked_at IS NULL ORDER BY g.id''',(owner,))
        outgoing=rows(c,'''SELECT g.id AS grant_id,p.name,p.patient_no,g.kind FROM family_grant g JOIN patient p ON p.id=g.caregiver_id
          WHERE g.patient_id=? AND g.revoked_at IS NULL ORDER BY g.id''',(owner,))
        return {'owner':own,'members':[own,*granted],'outgoing':outgoing}

@router.post('/portal/family/invite')
def invite(request:Request):
    with request.app.state.db.write() as c:
        pid=identity(c,request,owner=True)
        if not adult(c,pid,request.app.state.db.settings.now().date()):raise BusinessError('未成年人的代办需由前台核实监护关系。',403)
        c.execute('UPDATE family_invite SET used=1 WHERE patient_id=?',(pid,))
        code=secrets.token_urlsafe(32)
        c.execute('INSERT INTO family_invite VALUES(?,?,?,0)',(token_hash(code),pid,int(time.time())+600))
        return {'code':code,'expires_in':600}

@router.post('/portal/family/accept')
def accept(body:Exchange,request:Request):
    with request.app.state.db.write() as c:
        caregiver=identity(c,request,owner=True)
        if not adult(c,caregiver,request.app.state.db.settings.now().date()):raise BusinessError('代办人须年满18岁。',403)
        i=one(c,'SELECT * FROM family_invite WHERE token_hash=? AND used=0 AND expires_at>?',(token_hash(body.code),int(time.time())),False)
        if not i:raise BusinessError('授权码无效、已使用或过期。',409)
        if i['patient_id']==caregiver:raise BusinessError('不能将本人添加为家属。')
        old=one(c,'SELECT id FROM family_grant WHERE caregiver_id=? AND patient_id=? AND revoked_at IS NULL',(caregiver,i['patient_id']),False)
        if not old:insert(c,'family_grant',caregiver_id=caregiver,patient_id=i['patient_id'],kind='CONSENT',created_at=request.app.state.db.settings.stamp())
        c.execute('UPDATE family_invite SET used=1 WHERE token_hash=?',(token_hash(body.code),))
    return {'ok':True}

@router.post('/portal/family/{gid}/revoke')
def revoke(gid:int,request:Request):
    with request.app.state.db.write() as c:
        owner=identity(c,request,owner=True)
        g=one(c,'SELECT * FROM family_grant WHERE id=? AND (caregiver_id=? OR patient_id=?)',(gid,owner,owner))
        if not g['revoked_at']:c.execute('UPDATE family_grant SET revoked_at=? WHERE id=?',(request.app.state.db.settings.stamp(),gid))
    return {'ok':True}

class Guardian(KeyInput):
    caregiver_no:str=Field(min_length=1,max_length=80)
    child_no:str=Field(min_length=1,max_length=80)
    clinic_id:int
    evidence:Text

@router.post('/family/guardian')
def guardian(body:Guardian,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        require_clinic(u,body.clinic_id)
        caregiver=one(c,'SELECT id FROM patient WHERE patient_no=?',(body.caregiver_no,))['id']
        child=one(c,'SELECT id FROM patient WHERE patient_no=?',(body.child_no,))['id']
        for pid in (caregiver,child):
            patient_access(c,u,pid)
            if not c.execute('SELECT 1 FROM patient_clinic WHERE patient_id=? AND clinic_id=?',(pid,body.clinic_id)).fetchone():raise BusinessError('代办人和儿童需先在当前门店完成档案关联。',403)
        today=request.app.state.db.settings.now().date()
        if not adult(c,caregiver,today) or adult(c,child,today):raise BusinessError('需要成年监护人和未成年儿童的档案。')
        if not c.execute('SELECT 1 FROM portal_account WHERE patient_id=?',(caregiver,)).fetchone():raise BusinessError('请先为监护人办理本人账号。')
        if c.execute('SELECT 1 FROM family_grant WHERE caregiver_id=? AND patient_id=? AND revoked_at IS NULL',(caregiver,child)).fetchone():raise BusinessError('该授权已存在。',409)
        return {'id':insert(c,'family_grant',caregiver_id=caregiver,patient_id=child,kind='GUARDIAN',created_at=now,operator_id=u['id'],evidence=body.evidence)}
    return mutate(request,user,'family.guardian',body,['front'],action)
