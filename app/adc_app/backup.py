"""Consistent SQLite snapshots and non-destructive restoration to a new file."""
import argparse
import hashlib
import sqlite3
import os
import tempfile
from pathlib import Path


def snapshot(source:Path,target:Path):
    source,target=Path(source),Path(target)
    if not source.is_file():raise ValueError("源数据库不存在。")
    if target.exists():raise ValueError("备份目标已存在，拒绝覆盖。")
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,temporary=tempfile.mkstemp(prefix="."+target.name+"-",suffix=".partial",dir=target.parent)
    os.close(fd)
    temporary=Path(temporary)
    src=dst=None
    try:
        src=sqlite3.connect(source.resolve().as_uri()+"?mode=ro",uri=True,timeout=15)
        dst=sqlite3.connect(temporary)
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or list(dst.execute("PRAGMA foreign_key_check")):
            raise ValueError("数据库完整性检查失败。")
        dst.close();dst=None
        src.close();src=None
        # Publish only a complete file, without replacing an existing target.
        os.link(temporary,target)
    finally:
        if dst:dst.close()
        if src:src.close()
        temporary.unlink(missing_ok=True)
    return {"bytes":target.stat().st_size,"sha256":hashlib.sha256(target.read_bytes()).hexdigest()}


def restore(source:Path,target:Path):
    result=snapshot(source,target)
    c=sqlite3.connect(target)
    try:
        c.execute("DELETE FROM auth_session")
        c.execute("DELETE FROM login_attempt")
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ('portal_session','portal_invite','family_invite'):
            if table in tables:c.execute('DELETE FROM '+table)
        c.commit()
        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise ValueError("恢复后的完整性检查未通过。")
    finally:c.close()
    return {"source_snapshot_sha256":result["sha256"],"bytes":target.stat().st_size,"sha256":hashlib.sha256(target.read_bytes()).hexdigest()}


def snapshot_database(db,target:Path):
    """Export a cloud read transaction into a verified ordinary SQLite backup."""
    if not db.settings.remote_url:return snapshot(db.settings.db_path,target)
    target=Path(target)
    if target.exists():raise ValueError('备份目标已存在，拒绝覆盖。')
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+target.name,suffix='.partial',dir=target.parent);os.close(fd)
    temporary=Path(name);dst=sqlite3.connect(temporary)
    quote=lambda name:'"'+name.replace('"','""')+'"'
    try:
        with db.read() as c:
            schema=c.execute("SELECT name,type,sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            for obj in schema:
                if obj['type']=='table':dst.execute(obj['sql'])
            for obj in schema:
                if obj['type']!='table':continue
                cursor=c.execute('SELECT * FROM '+quote(obj['name']))
                columns=','.join(quote(col[0]) for col in cursor.description)
                sql='INSERT INTO '+quote(obj['name'])+'('+columns+') VALUES('+','.join('?' for _ in cursor.description)+')'
                dst.executemany(sql,(tuple(row) for row in cursor))
            for obj in schema:
                if obj['type']!='table':dst.execute(obj['sql'])
        if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or list(dst.execute('PRAGMA foreign_key_check')):
            raise ValueError('云数据库备份完整性检查失败。')
        dst.commit();dst.close();dst=None
        os.link(temporary,target)
    finally:
        if dst:dst.close()
        temporary.unlink(missing_ok=True)
    return {'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}


def main():
    parser=argparse.ArgumentParser(description="ADC 数据库备份与恢复")
    parser.add_argument("action",choices=["backup","restore"])
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--destination",required=True,type=Path)
    args=parser.parse_args()
    result=(snapshot if args.action=="backup" else restore)(args.source,args.destination)
    print("完成。目标：",args.destination.resolve())
    print("目标文件校验：",result["sha256"])
    if args.action=="restore":print("登录会话已失效，恢复库启动后需重新登录。")


if __name__=="__main__":main()
