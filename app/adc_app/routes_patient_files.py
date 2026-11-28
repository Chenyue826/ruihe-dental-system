import base64,binascii,re
from fastapi import APIRouter,Request,Depends
from pydantic import Field
from .models import KeyInput
from .db import one,rows,insert,BusinessError
from .common import current_user,mutate
from .domain import visit_access
from .routes_portal import identity

router=APIRouter(prefix='/api')
LIMIT=512*1024

def initialize(c):
    c.execute('''CREATE TABLE IF NOT EXISTS patient_file(id INTEGER PRIMARY KEY,visit_id INTEGER NOT NULL REFERENCES visit(id),
      name TEXT NOT NULL,mime TEXT NOT NULL,content BLOB NOT NULL,bytes INTEGER NOT NULL,
      published INTEGER NOT NULL DEFAULT 0,revision INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL,updated_at TEXT NOT NULL,operator_id INTEGER NOT NULL REFERENCES operator_account(id))''')

class Upload(KeyInput):
    name:str=Field(min_length=1,max_length=100)
    data:str=Field(min_length=4,max_length=700000)

class Publish(KeyInput):
    revision:int=Field(ge=1)
    published:bool

def file_data(body):
    if re.search(r'[/\\\x00-\x1f]',body.name):raise BusinessError('文件名不能包含路径或控制字符。')
    try:content=base64.b64decode(body.data,validate=True)
    except (ValueError,binascii.Error):raise BusinessError('文件编码无效。')
    if not 0<len(content)<=LIMIT:raise BusinessError('单个文件需小于512KB。')
    if content.startswith(b'%PDF-') and body.name.lower().endswith('.pdf'):mime='application/pdf'
    elif content.startswith(b'\x89PNG\r\n\x1a\n') and body.name.lower().endswith('.png'):mime='image/png'
    elif content.startswith(b'\xff\xd8\xff') and body.name.lower().endswith(('.jpg','.jpeg')):mime='image/jpeg'
    else:raise BusinessError('仅支持内容与扩展名一致的PDF、PNG、JPEG文件。')
    return content,mime

@router.get('/visits/{vid}/patient-files')
def staff_files(vid:int,request:Request,user=Depends(current_user)):
    with request.app.state.db.read() as c:
        visit_access(c,user,vid,clinical=True)
        return rows(c,'SELECT id,name,mime,bytes,published,revision,updated_at FROM patient_file WHERE visit_id=? ORDER BY id',(vid,))

@router.post('/visits/{vid}/patient-files')
def upload(vid:int,body:Upload,request:Request,user=Depends(current_user)):
    content,mime=file_data(body)
    def action(c,u,now):
        v=visit_access(c,u,vid,clinical=True)
        if not v['treatment_confirmed_at']:raise BusinessError('治疗确认后再上传给患者的资料。',409)
        if c.execute('SELECT count(*) FROM patient_file WHERE visit_id=?',(vid,)).fetchone()[0]>=5:raise BusinessError('每次就诊最多5个患者资料附件。',409)
        return {'id':insert(c,'patient_file',visit_id=vid,name=body.name,mime=mime,content=content,bytes=len(content),created_at=now,updated_at=now,operator_id=u['id'])}
    return mutate(request,user,f'patient.file.upload:{vid}',body,['dentist'],action)

@router.post('/patient-files/{fid}/publication')
def publish(fid:int,body:Publish,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        f=one(c,'SELECT visit_id,revision FROM patient_file WHERE id=?',(fid,))
        v=visit_access(c,u,f['visit_id'],clinical=True)
        if not v['treatment_confirmed_at']:raise BusinessError('治疗未确认，不能发布。',409)
        if f['revision']!=body.revision:raise BusinessError('附件状态已变化，请刷新。',409)
        if body.published and not c.execute('SELECT 1 FROM portal_publication WHERE visit_id=?',(f['visit_id'],)).fetchone():raise BusinessError('请先发布就诊摘要，再发布附件。',409)
        c.execute('UPDATE patient_file SET published=?,revision=revision+1,updated_at=? WHERE id=?',(int(body.published),now,fid))
        return {'id':fid}
    return mutate(request,user,f'patient.file.publish:{fid}',body,['dentist'],action)

@router.get('/portal/records/{vid}/files')
def patient_files(vid:int,request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        one(c,'SELECT v.id FROM visit v JOIN portal_publication p ON p.visit_id=v.id WHERE v.id=? AND v.patient_id=? AND v.treatment_confirmed_at IS NOT NULL',(vid,pid))
        return rows(c,'SELECT id,name,mime,bytes,revision,updated_at FROM patient_file WHERE visit_id=? AND published=1 ORDER BY id',(vid,))

@router.get('/portal/files/{fid}')
def patient_file(fid:int,request:Request):
    with request.app.state.db.read() as c:
        pid=identity(c,request)
        f=one(c,'''SELECT f.id,f.name,f.mime,f.content FROM patient_file f JOIN visit v ON v.id=f.visit_id
          JOIN portal_publication p ON p.visit_id=v.id WHERE f.id=? AND f.published=1 AND v.patient_id=? AND v.treatment_confirmed_at IS NOT NULL''',(fid,pid))
        content=f.pop('content');f['data']=base64.b64encode(content).decode()
        return f
