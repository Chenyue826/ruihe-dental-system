import sqlite3
import httpx
import pytest
from adc_app.remote_sqlite import RemoteConnection,decode
from adc_app.db import BusinessError,Database,Settings
from hrana_fixture import HranaFixture

@pytest.mark.parametrize('encoded',['AP8','AP8='])
def test_cloud_blob_accepts_base64_with_or_without_padding(encoded):
    assert decode({'type':'blob','base64':encoded})==b'\x00\xff'

def test_cloud_protocol_types_transactions_and_restart(tmp_path):
    server=HranaFixture(tmp_path/'cloud.sqlite')
    def connect():return RemoteConnection('https://test.turso.io','fake-test-token',httpx.MockTransport(server))
    c=connect();c.executescript('CREATE TABLE test(id INTEGER PRIMARY KEY, name TEXT UNIQUE, value BLOB);')
    c.execute('BEGIN IMMEDIATE');cursor=c.execute('INSERT INTO test(name,value) VALUES(?,?)',('课程记录',b'\x00\xff'));assert cursor.lastrowid==1;c.commit();c.close()
    c=connect();row=c.execute('SELECT * FROM test').fetchone();assert row[0]==1 and row['name']=='课程记录' and dict(row)['value']==b'\x00\xff'
    c.execute('BEGIN IMMEDIATE');c.execute('INSERT INTO test(name) VALUES(?)',('需要回滚',));c.rollback()
    assert c.execute('SELECT count(*) FROM test').fetchone()[0]==1
    with pytest.raises(sqlite3.IntegrityError):c.execute('INSERT INTO test(name) VALUES(?)',('课程记录',))
    c.close();server.close()

def test_failed_network_never_replays_writes_or_leaks_credentials():
    calls=[]
    def broken(req):calls.append(req);raise httpx.ReadTimeout('private token in raw error')
    c=RemoteConnection('https://test.turso.io','secret-do-not-print',httpx.MockTransport(broken))
    with pytest.raises(BusinessError) as e:c.execute('INSERT INTO accounts VALUES(?)',('private-value',))
    assert 'secret' not in e.value.message and 'private-value' not in e.value.message
    with pytest.raises(BusinessError):c.execute('INSERT INTO accounts VALUES(?)',('private-value',))
    assert len(calls)==1;c.close()

def test_token_never_follows_cross_origin_response():
    def malicious(req):return httpx.Response(200,json={'baton':'b','base_url':'https://other.example/',
        'results':[{'type':'ok','response':{}}]})
    c=RemoteConnection('https://test.turso.io','secret',httpx.MockTransport(malicious))
    with pytest.raises(BusinessError):c.execute('SELECT 1')
    assert c.broken;c.close()

def test_application_initialize_keeps_records_after_recreation(tmp_path):
    server=HranaFixture(tmp_path/'cloud.sqlite')
    cfg=Settings(db_path=tmp_path/'ephemeral'/'not-used.sqlite',remote_url='https://test.turso.io',remote_token='fake-token')
    def db():
        d=Database(cfg);d._remote_transport=httpx.MockTransport(server);return d
    first=db();first.initialize()
    with first.write() as c:c.execute("INSERT INTO app_meta VALUES('persistence-test','preserved')")
    second=db();second.initialize()
    with second.read() as c:assert c.execute("SELECT value FROM app_meta WHERE key='persistence-test'").fetchone()[0]=='preserved'
    assert not cfg.db_path.exists()
    server.close()

def test_cloud_migration_backup_and_no_overwrite(tmp_path):
    from adc_app.cloud_migration import migrate
    from adc_app.backup import snapshot_database
    cfg=Settings(db_path=tmp_path/'source.sqlite',demo_password='Course-source-password-2026!')
    local=Database(cfg);local.initialize()
    with local.write() as c:c.execute("INSERT INTO app_meta VALUES('retained','course-data')")
    # Hosted libSQL limits compound SELECT terms below the 57-table application schema.
    cloud=HranaFixture(tmp_path/'remote.sqlite',compound_limit=50);transport=httpx.MockTransport(cloud)
    remote=RemoteConnection('https://test.turso.io','fake-token',transport)
    result=migrate(cfg.db_path,remote);remote.close()
    assert result['row_counts']['patient']>0
    remote_cfg=Settings(db_path=tmp_path/'temporary'/'unused.sqlite',remote_url='https://test.turso.io',remote_token='fake-token',demo_password=cfg.demo_password)
    db=Database(remote_cfg);db._remote_transport=transport;db.initialize()
    backup=tmp_path/'download.sqlite';snapshot_database(db,backup)
    with sqlite3.connect(backup) as c:
        assert c.execute("SELECT value FROM app_meta WHERE key='retained'").fetchone()[0]=='course-data'
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    remote=db.connect()
    with pytest.raises(ValueError,match='不是空库'):migrate(cfg.db_path,remote)
    assert remote.execute("SELECT value FROM app_meta WHERE key='retained'").fetchone()[0]=='course-data'
    remote.close();cloud.close()

def test_foreign_keys_survive_server_releasing_idle_streams(tmp_path):
    cloud=HranaFixture(tmp_path/'cloud.sqlite',close_idle=True)
    c=RemoteConnection('https://test.turso.io','fake-token',httpx.MockTransport(cloud))
    c.executescript('CREATE TABLE parent(id INTEGER PRIMARY KEY); CREATE TABLE child(id INTEGER REFERENCES parent(id));')
    assert c.baton is None
    c.execute('PRAGMA foreign_keys=ON');assert c.baton is None
    c.execute('BEGIN IMMEDIATE')
    with pytest.raises(sqlite3.IntegrityError):c.execute('INSERT INTO child VALUES(999)')
    c.rollback();c.close();cloud.close()
