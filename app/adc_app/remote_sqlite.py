"""Small DB-API bridge for libSQL's documented HTTPS v2 pipeline protocol.

One connection owns one stream/transaction. Never replay a network-failed write.
https://github.com/tursodatabase/libsql/blob/main/docs/HTTP_V2_SPEC.md
"""
import base64
import sqlite3
from urllib.parse import urlsplit
import httpx


def encode(value):
    if value is None:return {'type':'null'}
    if isinstance(value,(bool,int)):return {'type':'integer','value':str(int(value))}
    if isinstance(value,float):return {'type':'float','value':value}
    if isinstance(value,str):return {'type':'text','value':value}
    if isinstance(value,(bytes,bytearray,memoryview)):return {'type':'blob','base64':base64.b64encode(value).decode()}
    raise sqlite3.ProgrammingError('不支持的数据库参数类型。')


def decode(value):
    kind=value['type']
    if kind=='null':return None
    if kind=='integer':return int(value['value'])
    if kind=='float':return float(value['value'])
    if kind=='text':return value['value']
    if kind=='blob':
        encoded=value['base64']
        return base64.b64decode(encoded+'='*(-len(encoded)%4),validate=True)
    raise sqlite3.OperationalError('云数据库返回未知字段类型。')


class Row:
    def __init__(self,names,values):self.names,self.values=names,tuple(values)
    def keys(self):return list(self.names)
    def __getitem__(self,key):return self.values[self.names.index(key)] if isinstance(key,str) else self.values[key]
    def __iter__(self):return iter(self.values)
    def __len__(self):return len(self.values)


class Cursor:
    def __init__(self,result):
        names=tuple(c['name'] for c in result.get('cols',[]))
        self.description=[(n,None,None,None,None,None,None) for n in names]
        self._rows=iter(Row(names,[decode(v) for v in row]) for row in result.get('rows',[]))
        value=result.get('last_insert_rowid')
        self.lastrowid=int(value) if value is not None else None
        self.rowcount=result.get('affected_row_count',0)
    def fetchone(self):return next(self._rows,None)
    def fetchall(self):return list(self._rows)
    def fetchmany(self,size=100):
        result=[]
        for _ in range(size):
            row=self.fetchone()
            if row is None:break
            result.append(row)
        return result
    def __iter__(self):return self._rows


class RemoteConnection:
    def __init__(self,url,token,transport=None):
        if url.startswith('libsql://'):url='https://'+url[len('libsql://'):]
        parts=urlsplit(url)
        if parts.scheme!='https' or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('','/'):
            raise ValueError('云数据库地址须为不带路径、账号或参数的HTTPS/libsql地址。')
        if not token:raise ValueError('未配置云数据库访问令牌。')
        self.origin=url.rstrip('/');self.endpoint=self.origin+'/v2/pipeline'
        self.client=httpx.Client(timeout=30,follow_redirects=False,transport=transport)
        self.token=token;self.baton=None;self.closed=False;self.broken=False;self.in_transaction=False

    def _request(self,operation):
        from .db import BusinessError
        if self.closed or self.broken:raise BusinessError('云数据库连接已中断，请刷新核对后重试。',503)
        if self.in_transaction and not self.baton:
            self.broken=True
            raise BusinessError('云数据库事务连接已中断，请刷新核对后重试。',503)
        try:
            operations=[]
            if not self.baton and operation['type']!='close':
                operations.append({'type':'execute','stmt':{'sql':'PRAGMA foreign_keys=ON','args':[],'want_rows':False}})
            operations.append(operation)
            response=self.client.post(self.endpoint,headers={'Authorization':'Bearer '+self.token},
              json={'baton':self.baton,'requests':operations})
            if response.status_code!=200:raise ValueError('remote HTTP failure')
            payload=response.json()
            self.baton=payload['baton']
            base=payload.get('base_url')
            if base:
                p=urlsplit(base)
                # A database response must never redirect its secret to another origin.
                if (p.scheme,p.netloc)!=(urlsplit(self.origin).scheme,urlsplit(self.origin).netloc) or p.query or p.fragment:
                    raise ValueError('unexpected database origin')
                self.endpoint=base.rstrip('/')+'/v2/pipeline'
            results=payload['results']
            if len(results)!=len(operations):raise ValueError('incomplete database response')
            result=next((r for r in results if r['type']=='error'),results[-1])
        except (httpx.HTTPError,ValueError,KeyError,IndexError,TypeError):
            self.broken=True
            raise BusinessError('云数据库响应未确认，请稍后刷新核对；已提交的操作不要重复填写。',503) from None
        if result['type']=='error':
            error=result['error'];code=error.get('code','');message=error.get('message','数据库拒绝操作。')
            if code.startswith('SQLITE_CONSTRAINT'):raise sqlite3.IntegrityError(message)
            if code in ('STREAM_EXPIRED','STREAM_NOT_FOUND','STREAM_CLOSED'):
                self.broken=True
                raise BusinessError('云数据库事务已过期，请刷新核对后重试。',503)
            raise sqlite3.OperationalError(message)
        return result['response']

    def execute(self,sql,parameters=()):
        statement={'sql':sql,'want_rows':True}
        if isinstance(parameters,dict):statement['named_args']=[{'name':k,'value':encode(v)} for k,v in parameters.items()]
        else:statement['args']=[encode(v) for v in parameters]
        result=self._request({'type':'execute','stmt':statement})['result']
        command=sql.strip().split(None,1)[0].upper() if sql.strip() else ''
        if command=='BEGIN':self.in_transaction=True
        if command in ('COMMIT','END','ROLLBACK'):self.in_transaction=False
        return Cursor(result)

    def executemany(self,sql,parameters):
        count=0;last=Cursor({})
        for values in parameters:
            last=self.execute(sql,values);count+=last.rowcount
        last.rowcount=count
        return last

    def executescript(self,script):
        self._request({'type':'sequence','sql':script})

    def commit(self):
        if self.in_transaction:self.execute('COMMIT')

    def rollback(self):
        if self.in_transaction and not self.broken and not self.closed:self.execute('ROLLBACK')

    def close(self):
        try:
            if not self.closed and not self.broken and self.baton:
                try:self._request({'type':'close'})
                except Exception:
                    # Stream cleanup must not mask a confirmed COMMIT or the
                    # original business error. Abandoned streams expire remotely.
                    pass
        finally:
            self.closed=True;self.client.close()
