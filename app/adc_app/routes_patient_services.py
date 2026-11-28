from datetime import date,datetime,timedelta
from typing import Literal
from fastapi import APIRouter,Request,Depends,Query
from pydantic import Field,model_validator
from .models import Model,Key,Text,KeyInput
from .common import current_user,mutate
from .security import require_role,require_clinic
from .db import BusinessError,one,rows,insert
from .routes_portal import identity
from .domain import settings_values,stamp

router=APIRouter(prefix='/api')
def initialize(c):
    c.execute('''CREATE TABLE IF NOT EXISTS clinic_public(clinic_id INTEGER PRIMARY KEY REFERENCES clinic(id),
      address TEXT NOT NULL DEFAULT '',phone TEXT NOT NULL DEFAULT '',hours TEXT NOT NULL DEFAULT '',
      latitude REAL,longitude REAL,published INTEGER NOT NULL DEFAULT 0,revision INTEGER NOT NULL DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS patient_ticket(id INTEGER PRIMARY KEY,patient_id INTEGER NOT NULL REFERENCES patient(id),
      clinic_id INTEGER NOT NULL REFERENCES clinic(id),kind TEXT NOT NULL,body TEXT NOT NULL,
      state TEXT NOT NULL DEFAULT 'OPEN',reply TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1,request_key TEXT NOT NULL,UNIQUE(patient_id,request_key))''')
    c.execute('''CREATE TABLE IF NOT EXISTS patient_message_read(patient_id INTEGER NOT NULL REFERENCES patient(id),
      message_key TEXT NOT NULL,revision TEXT NOT NULL,PRIMARY KEY(patient_id,message_key))''')
    c.execute('''CREATE TABLE IF NOT EXISTS patient_ticket_reply(id INTEGER PRIMARY KEY,ticket_id INTEGER NOT NULL REFERENCES patient_ticket(id),
      reply TEXT NOT NULL,state TEXT NOT NULL,operator_id INTEGER NOT NULL REFERENCES operator_account(id),created_at TEXT NOT NULL,revision INTEGER NOT NULL)''')
    columns={r['name'] for r in c.execute('PRAGMA table_info(portal_request)')}
    for key in ('dentist_id','chair_id','duration_minutes'):
        if key not in columns:c.execute('ALTER TABLE portal_request ADD COLUMN '+key+' INTEGER')

class PublicStore(Model):
    address:str=Field(default='',max_length=500)
    phone:str=Field(default='',max_length=40)
    hours:str=Field(default='',max_length=200)
    latitude:float|None=Field(default=None,ge=-90,le=90)
    longitude:float|None=Field(default=None,ge=-180,le=180)
    published:bool
    revision:int=Field(ge=0)
    request_key:Key
    @model_validator(mode='after')
    def point(self):
        if (self.latitude is None)!=(self.longitude is None):raise ValueError('经纬度需同时填写或同时留空')
        if self.published and not self.address:raise ValueError('公开门店资料需要填写地址')
        return self

@router.get('/portal/stores')
def public_stores(request:Request):
    with request.app.state.db.read() as c:
        return rows(c,'''SELECT c.id,c.name,p.address,p.phone,p.hours,p.latitude,p.longitude
          FROM clinic c JOIN clinic_public p ON p.clinic_id=c.id WHERE p.published=1 ORDER BY c.id''')

@router.get('/clinic-public/{cid}')
def store_config(cid:int,request:Request,user=Depends(current_user)):
    require_role(user,'manager','executive','admin');require_clinic(user,cid)
    with request.app.state.db.read() as c:
        return one(c,'SELECT * FROM clinic_public WHERE clinic_id=?',(cid,),False) or {'clinic_id':cid,'address':'','phone':'','hours':'','latitude':None,'longitude':None,'published':False,'revision':0}

@router.put('/clinic-public/{cid}')
def save_store(cid:int,body:PublicStore,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        require_clinic(u,cid);one(c,'SELECT id FROM clinic WHERE id=?',(cid,))
        previous=one(c,'SELECT revision FROM clinic_public WHERE clinic_id=?',(cid,),False)
        revision=previous['revision'] if previous else 0
        if revision!=body.revision:raise BusinessError('门店资料已被修改，请重新读取后核对。',409)
        c.execute('''INSERT INTO clinic_public VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(clinic_id) DO UPDATE SET
          address=excluded.address,phone=excluded.phone,hours=excluded.hours,latitude=excluded.latitude,
          longitude=excluded.longitude,published=excluded.published,revision=excluded.revision''',
          (cid,body.address,body.phone,body.hours,body.latitude,body.longitude,int(body.published),revision+1))
        return {'id':cid,'revision':revision+1}
    return mutate(request,user,f'clinic.public:{cid}',body,['manager','executive','admin'],action)

@router.get('/portal/availability')
def availability(request:Request,clinic_id:int,day:date,duration_minutes:int=Query(default=30,ge=5,le=240,multiple_of=5),dentist_id:int=0):
    db=request.app.state.db;now=db.settings.now()
    if not now.date()<=day<=now.date()+timedelta(days=30):raise BusinessError('可查询未来30天的出诊时间。')
    with db.read() as c:
        pid=identity(c,request)
        if not c.execute('SELECT 1 FROM patient_clinic WHERE patient_id=? AND clinic_id=?',(pid,clinic_id)).fetchone():raise BusinessError('请先办理该门店档案关联。',403)
        start=day.isoformat();end=(day+timedelta(days=1)).isoformat()
        schedules=rows(c,'''SELECT s.*,d.name AS doctor FROM dentist_schedule s JOIN dentist d ON d.id=s.dentist_id
          WHERE s.active=1 AND d.active=1 AND s.clinic_id=? AND s.ends_at>? AND s.starts_at<?
          AND (?=0 OR s.dentist_id=?) ORDER BY s.starts_at,s.dentist_id''',(clinic_id,start,end,dentist_id,dentist_id))
        chairs=rows(c,'''SELECT h.*,r.clinic_id FROM dental_chair h JOIN operatory r ON r.id=h.operatory_id
          WHERE h.active=1 AND r.active=1 AND r.clinic_id=? ORDER BY h.id''',(clinic_id,))
        busy=rows(c,'''SELECT a.starts_at,a.ends_at,a.patient_id,a.chair_id,s.dentist_id,s.clinic_id,h.cleanup_minutes
          FROM appointment a JOIN dentist_schedule s ON s.id=a.schedule_id LEFT JOIN dental_chair h ON h.id=a.chair_id
          WHERE a.booking_state IN ('CONFIRMED','ARRIVED') AND a.starts_at>=? AND a.starts_at<?''',((day-timedelta(days=1)).isoformat(),(day+timedelta(days=2)).isoformat()))
        blocks=rows(c,'SELECT * FROM chair_block WHERE released_at IS NULL AND starts_at<? AND ends_at>?',((day+timedelta(days=2)).isoformat(),start))
        buffer=timedelta(minutes=settings_values(c)['cross_clinic_buffer_minutes']);slots=[];seen=set()
        overlap=lambda a,b,x,y:a<y and x<b
        for s in schedules:
            at=max(datetime.fromisoformat(s['starts_at']),datetime.combine(day,datetime.min.time()))
            if at.second or at.microsecond:at=at.replace(second=0,microsecond=0)+timedelta(minutes=1)
            at+=timedelta(minutes=(-at.minute)%5)
            while at.date()==day and at+timedelta(minutes=duration_minutes)<=datetime.fromisoformat(s['ends_at']):
                finish=at+timedelta(minutes=duration_minutes)
                if finish.date()!=day:break
                if at>now and (s['dentist_id'],stamp(at)) not in seen:
                    for h in chairs:
                        ready=finish+timedelta(minutes=h['cleanup_minutes'])
                        if any(b['chair_id']==h['id'] and overlap(at,ready,datetime.fromisoformat(b['starts_at']),datetime.fromisoformat(b['ends_at'])) for b in blocks):continue
                        conflict=False
                        for b in busy:
                            a,z=datetime.fromisoformat(b['starts_at']),datetime.fromisoformat(b['ends_at'])
                            if ((b['patient_id']==pid or b['dentist_id']==s['dentist_id']) and overlap(at,finish,a,z)
                                or b['chair_id']==h['id'] and overlap(at,ready,a,z+timedelta(minutes=b['cleanup_minutes'] or 0))
                                or b['dentist_id']==s['dentist_id'] and b['clinic_id']!=clinic_id and overlap(at-buffer,finish+buffer,a,z)):
                                conflict=True;break
                        if conflict:continue
                        slots.append({'starts_at':stamp(at),'ends_at':stamp(finish),'doctor':s['doctor'],'dentist_id':s['dentist_id'],
                          'chair_id':h['id'],'duration_minutes':duration_minutes});seen.add((s['dentist_id'],stamp(at)));break
                at+=timedelta(minutes=30)
        return {'slots':sorted(slots,key=lambda x:(x['starts_at'],x['dentist_id']))[:300],
          'notice':'实时参考号源，提交申请不占位，前台安排时再次核验。'}

class Ticket(Model):
    clinic_id:int
    kind:Literal['CONSULT','CROSS_STORE','FEEDBACK','BINDING','GUARDIAN']
    body:Text
    request_key:Key
class Reply(KeyInput):
    reply:Text
    revision:int=Field(ge=1)
    state:Literal['OPEN','DONE']='DONE'

@router.post('/portal/tickets')
def ticket_submit(body:Ticket,request:Request):
    db=request.app.state.db
    with db.write() as c:
        pid=identity(c,request)
        if not c.execute('SELECT 1 FROM patient_clinic WHERE patient_id=? AND clinic_id=?',(pid,body.clinic_id)).fetchone():raise BusinessError('请选择已关联的门店。',403)
        old=one(c,'SELECT * FROM patient_ticket WHERE patient_id=? AND request_key=?',(pid,body.request_key),False)
        if old:
            if (old['clinic_id'],old['kind'],old['body'])!=(body.clinic_id,body.kind,body.body):raise BusinessError('提交编号对应内容已变化。',409)
            return {'id':old['id']}
        if c.execute("SELECT count(*) FROM patient_ticket WHERE patient_id=? AND state='OPEN'",(pid,)).fetchone()[0]>=10:raise BusinessError('已有10条待处理服务申请，请等待门店回复。',409)
        return {'id':insert(c,'patient_ticket',patient_id=pid,clinic_id=body.clinic_id,kind=body.kind,body=body.body,
          created_at=db.settings.stamp(),updated_at=db.settings.stamp(),request_key=body.request_key)}

@router.get('/portal/tickets')
def tickets(request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        result=rows(c,'SELECT t.*,k.name AS clinic_name FROM patient_ticket t JOIN clinic k ON k.id=t.clinic_id WHERE patient_id=? ORDER BY id DESC LIMIT 100',(pid,))
        for t in result:t['replies']=rows(c,'SELECT reply,state,created_at,revision FROM patient_ticket_reply WHERE ticket_id=? ORDER BY revision',(t['id'],))
        return result

@router.get('/patient-services')
def staff_tickets(request:Request,clinic_id:int,user=Depends(current_user)):
    require_role(user,'front','manager');require_clinic(user,clinic_id)
    with request.app.state.db.read() as c:
        return rows(c,'''SELECT t.*,p.name AS patient_name,p.patient_no FROM patient_ticket t JOIN patient p ON p.id=t.patient_id
          WHERE clinic_id=? ORDER BY t.id DESC LIMIT 200''',(clinic_id,))

@router.post('/patient-services/{tid}/reply')
def reply(tid:int,body:Reply,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        ticket=one(c,'SELECT * FROM patient_ticket WHERE id=?',(tid,));require_clinic(u,ticket['clinic_id'])
        if ticket['revision']!=body.revision:raise BusinessError('申请已被处理，请刷新后核对。',409)
        insert(c,'patient_ticket_reply',ticket_id=tid,reply=body.reply,state=body.state,operator_id=u['id'],created_at=now,revision=body.revision+1)
        c.execute('UPDATE patient_ticket SET reply=?,state=?,updated_at=?,revision=revision+1 WHERE id=?',(body.reply,body.state,now,tid))
        return {'id':tid}
    return mutate(request,user,f'patient.service.reply:{tid}',body,['front','manager'],action)

def messages_for(c,pid):
    result=[]
    for r in rows(c,'''SELECT r.*,a.starts_at,a.booking_state FROM portal_request r LEFT JOIN appointment a ON a.id=r.appointment_id
        WHERE r.patient_id=? AND r.state<>'PENDING' ORDER BY r.id DESC LIMIT 100''',(pid,)):
        title={'CONFIRMED':'预约已安排','DECLINED':'预约未受理','CANCELLED':'预约申请已撤回'}.get(r['state'],'预约更新')
        result.append({'key':'appointment:'+str(r['id']),'version':r['state']+'|'+r['updated_at']+'|'+str(r['booking_state']),
          'title':title,'body':(r['starts_at'] or r['preferred_at'])+' '+(r['note'] or '')+' '+(r['booking_state'] or ''),'at':r['updated_at']})
    for r in rows(c,"SELECT * FROM portal_change WHERE patient_id=? AND state<>'PENDING' ORDER BY id DESC LIMIT 100",(pid,)):
        result.append({'key':'change:'+str(r['id']),'version':r['state']+'|'+r['updated_at'],'title':'预约变更处理结果',
          'body':{'DONE':'已办理','REJECTED':'未受理','WITHDRAWN':'已撤回'}[r['state']]+' '+r['reply'],'at':r['updated_at']})
    for r in rows(c,"SELECT * FROM patient_ticket WHERE patient_id=? AND reply<>'' ORDER BY id DESC LIMIT 100",(pid,)):
        result.append({'key':'service:'+str(r['id']),'version':str(r['revision']),'title':'门店回复了你的服务申请','body':r['reply'],'at':r['updated_at']})
    for r in rows(c,'''SELECT p.* FROM portal_publication p JOIN visit v ON v.id=p.visit_id WHERE v.patient_id=? ORDER BY published_at DESC LIMIT 100''',(pid,)):
        result.append({'key':'record:'+str(r['visit_id']),'version':str(r['revision']),'title':'医生发布了就诊摘要','body':r['summary'],'at':r['published_at']})
    for r in rows(c,'''SELECT f.id,f.name,f.revision,f.updated_at FROM patient_file f JOIN visit v ON v.id=f.visit_id
        JOIN portal_publication p ON p.visit_id=v.id WHERE v.patient_id=? AND f.published=1
        AND v.treatment_confirmed_at IS NOT NULL ORDER BY f.updated_at DESC LIMIT 100''',(pid,)):
        result.append({'key':'file:'+str(r['id']),'version':str(r['revision']),'title':'医生发布了就诊资料附件','body':r['name'],'at':r['updated_at']})
    read={r['message_key']:r['revision'] for r in c.execute('SELECT * FROM patient_message_read WHERE patient_id=?',(pid,))}
    for r in result:r['read']=read.get(r['key'])==r['version']
    return sorted(result,key=lambda x:(x['at'],x['key']),reverse=True)[:200]

@router.get('/portal/messages')
def messages(request:Request):
    with request.app.state.db.read() as c:return messages_for(c,identity(c,request))

class ReadMessage(Model):
    key:str=Field(max_length=100,min_length=1)
    version:str=Field(max_length=100,min_length=1)

@router.post('/portal/messages/read')
def read_message(body:ReadMessage,request:Request):
    with request.app.state.db.write() as c:
        pid=identity(c,request);message=next((m for m in messages_for(c,pid) if m['key']==body.key),None)
        if not message:raise BusinessError('消息不存在。',404)
        if message['version']!=body.version:raise BusinessError('消息已更新，请刷新后查看最新内容。',409)
        c.execute('''INSERT INTO patient_message_read VALUES(?,?,?) ON CONFLICT(patient_id,message_key) DO UPDATE SET revision=excluded.revision''',
          (pid,body.key,body.version))
    return {'ok':True}

@router.get('/portal/bills/{bid}')
def bill(bid:int,request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        invoice=one(c,'''SELECT i.id,i.invoice_no,i.current_version_id,b.* FROM invoice i JOIN visit v ON v.id=i.visit_id
          JOIN v_invoice_balance b ON b.invoice_id=i.id WHERE i.id=? AND v.patient_id=?''',(bid,pid))
        invoice['lines']=rows(c,'SELECT line_no,treatment_name,unit_name,quantity_milli,unit_price_cents,subtotal_cents FROM invoice_line WHERE version_id=? ORDER BY line_no',(invoice['current_version_id'],))
        invoice.pop('current_version_id',None)
        invoice['payments']=rows(c,"SELECT direction,amount_cents,channel,verified_at FROM payment_entry WHERE invoice_id=? AND verification='CONFIRMED' ORDER BY id",(bid,))
        return invoice
