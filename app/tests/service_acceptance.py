"""Real detached process/restart/restore checks, entirely in a temporary directory."""
from pathlib import Path
import json,os,socket,sqlite3,subprocess,sys,tempfile,urllib.request

ROOT=Path(__file__).resolve().parents[1]
checks=[]


def main():
    with tempfile.TemporaryDirectory(prefix="adc-service-test-") as td:
        folder=Path(td)
        with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        env={**os.environ,"ADC_DATABASE":str(folder/'original.sqlite'),"ADC_RUNTIME_DIR":str(folder/'runtime'),"ADC_PORT":str(port),"ADC_HOST":"127.0.0.1","ADC_AUTO_BACKUP_WORKER":"0"}
        def run(action,*args,environment=env):
            result=subprocess.run([sys.executable,str(ROOT/'manage_service.py'),action,*args],cwd=ROOT,env=environment,capture_output=True,text=True,timeout=50)
            assert result.returncode==0,result.stderr+result.stdout
            return result.stdout
        def state():return json.loads((folder/'runtime/server.json').read_text())
        try:
            run('start');first=state()
            assert json.loads(run('status'))['healthy'];checks.append('启动后台进程并通过健康检查')
            run('start');assert state()['pid']==first['pid'];checks.append('重复启动复用同一进程')
            with sqlite3.connect(folder/'original.sqlite') as c:c.execute("UPDATE patient SET name='恢复目标数据' WHERE id=1");c.commit()
            run('restart');assert state()['pid']!=first['pid'];checks.append('停止后立即重启，无端口误判')
            with sqlite3.connect(folder/'original.sqlite') as c:assert c.execute('SELECT name FROM patient WHERE id=1').fetchone()[0]=='恢复目标数据'
            checks.append('重启保留持久化资料')
            sys.path.insert(0,str(ROOT))
            from adc_app.backup import snapshot
            saved=folder/'input.sqlite';snapshot(folder/'original.sqlite',saved)
            with sqlite3.connect(folder/'original.sqlite') as c:c.execute("UPDATE patient SET name='恢复前原库仍须保留' WHERE id=1");c.commit()
            run('restore','--source',str(saved));restored=Path(state()['database'])
            assert restored!=folder/'original.sqlite' and state()['port']==port
            with sqlite3.connect(restored) as c:
                assert c.execute('SELECT name FROM patient WHERE id=1').fetchone()[0]=='恢复目标数据'
                assert c.execute('SELECT count(*) FROM auth_session').fetchone()[0]==0
            with sqlite3.connect(folder/'original.sqlite') as c:assert c.execute('SELECT name FROM patient WHERE id=1').fetchone()[0]=='恢复前原库仍须保留'
            checks.append('恢复生成新库、清除会话、保留原库及原端口')
            restart_env={k:v for k,v in env.items() if k not in ('ADC_DATABASE','ADC_PORT','ADC_HOST')}
            run('restart',environment=restart_env);assert Path(state()['database'])==restored and state()['port']==port
            checks.append('后续启动沿用已选择恢复库')
            run('stop',environment=restart_env);assert not json.loads(run('status',environment=restart_env))['running']
            checks.append('退出后服务端口关闭')
        finally:
            subprocess.run([sys.executable,str(ROOT/'manage_service.py'),'stop'],cwd=ROOT,env=env,capture_output=True,timeout=50)
    target=ROOT/'artifacts/v02/service-tests.json';target.parent.mkdir(exist_ok=True,parents=True)
    target.write_text(json.dumps({'passed':len(checks),'checks':checks},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':len(checks),'checks':checks},ensure_ascii=False))


if __name__=='__main__':main()
