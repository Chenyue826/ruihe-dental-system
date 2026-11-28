import re
import secrets
from pathlib import Path
from fastapi import APIRouter,Request,Depends
from fastapi.responses import FileResponse
from .common import current_user,mutate
from .security import require_role
from .db import BusinessError,audit
from .models import KeyInput,BackupPolicy
from .backup import snapshot_database,restore
from .maintenance import status,put_json

router=APIRouter(prefix="/api")


@router.get("/backups")
def backups(request:Request,user=Depends(current_user)):
    require_role(user,"admin")
    directory=request.app.state.db.settings.db_path.parent/"backups"
    return [{"name":p.name,"bytes":p.stat().st_size} for p in sorted(directory.glob("adc-*.sqlite"),reverse=True) if p.is_file()][:100]


@router.post("/backups")
def create_backup(body:KeyInput,request:Request,user=Depends(current_user)):
    require_role(user,"admin")
    db=request.app.state.db
    directory=db.settings.db_path.parent/"backups"
    name="adc-"+db.settings.now().strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(4)+".sqlite"
    result=snapshot_database(db,directory/name)
    with db.write() as c:audit(c,user,"database.backup","backup",name,result,db.settings.stamp())
    return {"name":name,**result}


@router.get("/backups/{name}")
def download_backup(name:str,request:Request,user=Depends(current_user)):
    require_role(user,"admin")
    if not re.fullmatch(r"adc-(?:auto-)?\d{8}-\d{6}-[a-f0-9]{8}\.sqlite",name):raise BusinessError("无效备份文件。",404)
    directory=(request.app.state.db.settings.db_path.parent/"backups").resolve()
    path=(directory/name).resolve()
    if path.parent!=directory or not path.is_file():raise BusinessError("未找到备份。",404)
    return FileResponse(path,media_type="application/octet-stream",filename=name)


@router.get("/backup-policy")
def backup_policy(request:Request,user=Depends(current_user)):
    require_role(user,"admin")
    return status(request.app.state.db)


@router.put("/backup-policy")
def update_backup_policy(body:BackupPolicy,request:Request,user=Depends(current_user)):
    def action(c,u,now):
        put_json(c,"backup_policy",body.model_dump(exclude={"request_key"}))
        return {"id":"backup_policy"}
    return mutate(request,user,"backup.policy",body,["admin"],action)


@router.post("/backups/{name}/restore-copy")
def restore_copy(name:str,body:KeyInput,request:Request,user=Depends(current_user)):
    require_role(user,"admin")
    if request.app.state.db.settings.remote_url:
        raise BusinessError('云数据库不能通过切换本机文件恢复。请下载备份后迁移到新的空云数据库，核验后再切换配置。',409)
    if not re.fullmatch(r"adc-(?:auto-)?\d{8}-\d{6}-[a-f0-9]{8}\.sqlite",name):raise BusinessError("无效备份文件。",404)
    db=request.app.state.db
    source=db.settings.db_path.parent/"backups"/name
    if not source.is_file():raise BusinessError("未找到备份。",404)
    target=db.settings.db_path.parent/("restored-"+db.settings.now().strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(4)+".sqlite")
    result=restore(source,target)
    with db.write() as c:audit(c,user,"database.restore_copy","backup",name,{**result,"target":target.name},db.settings.stamp())
    return {"path":str(target.resolve()),"message":"恢复副本已生成，当前数据库未切换；停止服务后可由本机恢复工具切换。"}
