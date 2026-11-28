"""Copy a verified SQLite snapshot into an EMPTY libSQL database; never overwrite."""
import argparse
import json
import sqlite3
from pathlib import Path
from .db import Settings,Database
from .security import DEMO_PASSWORD,verify_password

def migrate(source,remote):
    source=Path(source).resolve()
    c=sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)
    quote=lambda name:'"'+name.replace('"','""')+'"'
    started=False
    try:
        c.execute('BEGIN')
        if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or list(c.execute('PRAGMA foreign_key_check')):
            raise ValueError('源备份未通过完整性检查，停止迁移。')
        tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if not {'app_meta','auth_profile','patient'}<=set(tables):raise ValueError('源文件不是ADC系统数据库。')
        if any(verify_password(DEMO_PASSWORD,r[0]) for r in c.execute('SELECT password_hash FROM auth_profile')):
            raise ValueError('源数据库仍有员工使用默认演示密码，请先修改密码或使用已设置线上密码的备份。')
        counts={t:c.execute('SELECT count(*) FROM '+quote(t)).fetchone()[0] for t in tables}
        statements=[line for line in c.iterdump() if line not in ('BEGIN TRANSACTION;','COMMIT;')]
        # Every referenced table must exist before any data inserts, even when
        # foreign-key checking is deferred until COMMIT.
        script='\n'.join([s for s in statements if s.startswith('CREATE TABLE ')]+
                         [s for s in statements if not s.startswith('CREATE TABLE ')])
        if len(script.encode('utf-8'))>8_000_000:raise ValueError('当前迁移工具仅处理8MB以内的SQL导出，较大数据库需分批迁移。')
        remote.execute('BEGIN IMMEDIATE');started=True
        if remote.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' LIMIT 1").fetchone():
            raise ValueError('目标云数据库不是空库，拒绝覆盖。请创建新的空数据库。')
        remote.executescript('PRAGMA defer_foreign_keys=ON;\n'+script)
        # One round trip for every table count keeps the cloud write transaction short.
        count_row=remote.execute('SELECT '+','.join(
            '(SELECT count(*) FROM '+quote(table)+') AS n'+str(index)
            for index,table in enumerate(tables))).fetchone()
        actual={table:count_row[index] for index,table in enumerate(tables)}
        if actual!=counts:raise ValueError('迁移记录数量不一致，停止提交。')
        if remote.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or remote.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('迁移后的完整性检查未通过。')
        # Backups may contain old authentication grants. Reissue after a migration.
        cleanup=';'.join('DELETE FROM '+quote(table) for table in
            ('auth_session','login_attempt','portal_session','portal_invite','family_invite') if table in tables)
        if cleanup:remote.executescript(cleanup+';')
        remote.commit();started=False
        return {'tables':len(tables),'row_counts':counts,'old_sessions_cleared':True}
    finally:
        if started:remote.rollback()
        c.close()

def main():
    parser=argparse.ArgumentParser(description='ADC备份迁移到新的空云数据库；连接信息只读取环境变量')
    parser.add_argument('--source',type=Path)
    parser.add_argument('--check',action='store_true',help='只检查连接，不迁移、不创建表')
    args=parser.parse_args();cfg=Settings.from_env()
    if not args.check and not args.source:parser.error('迁移需要 --source；仅检查连接请使用 --check')
    if not cfg.remote_url or not cfg.remote_token:raise SystemExit('请先设置 ADC_DATABASE_URL 和 ADC_DATABASE_TOKEN 环境变量。')
    connection=Database(cfg).connect()
    try:
        if args.check:
            result={'reachable':True,'sqlite_version':connection.execute('SELECT sqlite_version()').fetchone()[0],
              'user_tables':connection.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchone()[0]}
        else:result=migrate(args.source,connection)
    finally:connection.close()
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':main()
