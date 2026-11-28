"""Protocol simulator backed by an isolated real SQLite file; never a cloud claim."""
import json,sqlite3,uuid,threading
import httpx
from adc_app.remote_sqlite import encode,decode

class HranaFixture:
    def __init__(self,path,close_idle=False,compound_limit=None):self.path=path;self.streams={};self.lock=threading.Lock();self.calls=0;self.close_idle=close_idle;self.compound_limit=compound_limit
    def __call__(self,request):
        with self.lock:
            self.calls+=1;data=json.loads(request.content);baton=data.get('baton')
            if baton:
                c=self.streams.pop(baton,None)
                if c is None:return httpx.Response(200,json={'baton':None,'results':[{'type':'error','error':{'code':'STREAM_EXPIRED','message':'expired'}}]})
            else:
                c=sqlite3.connect(self.path,isolation_level=None,check_same_thread=False)
                if self.compound_limit is not None:c.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT,self.compound_limit)
        results=[];closed=False
        for operation in data['requests']:
            try:
                kind=operation['type']
                if kind=='close':c.close();closed=True;response={'type':'close'}
                elif kind=='sequence':
                    current=''
                    for char in operation['sql']:
                        current+=char
                        if char==';' and sqlite3.complete_statement(current):c.execute(current);current=''
                    if current.strip():c.execute(current)
                    response={'type':'sequence'}
                else:
                    stmt=operation['stmt']
                    args={x['name']:decode(x['value']) for x in stmt['named_args']} if 'named_args' in stmt else [decode(v) for v in stmt.get('args',[])]
                    cursor=c.execute(stmt['sql'],args)
                    response={'type':'execute','result':{'cols':[{'name':d[0]} for d in cursor.description or []],
                      'rows':[[encode(v) for v in row] for row in cursor.fetchall()],
                      'affected_row_count':max(cursor.rowcount,0),'last_insert_rowid':str(cursor.lastrowid) if cursor.lastrowid is not None else None}}
                results.append({'type':'ok','response':response})
            except sqlite3.Error as e:
                results.append({'type':'error','error':{'code':getattr(e,'sqlite_errorname','SQLITE_ERROR'),'message':str(e)}})
        if self.close_idle and not closed and not c.in_transaction:c.close();closed=True
        new=None if closed else uuid.uuid4().hex
        if new:self.streams[new]=c
        return httpx.Response(200,json={'baton':new,'base_url':None,'results':results})
    def close(self):
        for c in self.streams.values():c.close()
        self.streams.clear()
