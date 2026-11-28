const assert=require('node:assert/strict'),fs=require('fs'),vm=require('vm'),path=require('path');
const {createRequire}=require('module');
let storage={},failSubmit=false,failLogout=false,requests=[];
global.wx={getStorageSync:k=>storage[k],setStorageSync:(k,v)=>storage[k]=v,removeStorageSync:k=>delete storage[k],
request:o=>{const url=new URL(o.url);requests.push(o);
if(url.pathname.endsWith('/session'))return o.success({statusCode:200,data:{token:'test-token'}});
if(url.pathname.endsWith('/logout')&&failLogout)return o.fail();
if(o.header.Authorization!=='Bearer test-token')return o.success({statusCode:401,data:{detail:'登录过期'}});
if(url.pathname.endsWith('/me'))return o.success({statusCode:200,data:{patient:{id:1,name:'测试患者'},clinics:[{id:1,name:'门店一'}]}});
if(o.method==='POST'&&url.pathname.endsWith('/requests')){if(failSubmit)return o.fail();return o.success({statusCode:200,data:{id:1}});}
return o.success({statusCode:200,data:[]});}};
let def;const filename=path.resolve(__dirname,'../pages/portal/index.js');
vm.runInNewContext(fs.readFileSync(filename,'utf8'),{Page:d=>def=d,require:createRequire(filename),wx:global.wx,Date,Math,Number});
const p={...def,data:JSON.parse(JSON.stringify(def.data)),setData(d){Object.assign(this.data,d);}};
(async()=>{p.onLoad();p.code({detail:{value:'one-use-test-code'}});await p.connect();assert.equal(p.data.patient.id,1);assert.equal(p.data.code,'');
p.need({detail:{value:'复诊检查'}});const k=p.requestKey;failSubmit=true;await p.submit();assert.equal(p.requestKey,k,'网络结果不明时必须保留提交键');assert.match(p.data.error,/刷新核对/);
failSubmit=false;await p.submit();assert.notEqual(p.requestKey,k);assert.equal(p.data.need,'');
const attempts=requests.filter(r=>r.method==='POST'&&r.url.endsWith('/requests'));assert.equal(attempts[0].data.request_key,attempts[1].data.request_key);
failLogout=true;await p.logout();assert.match(p.data.error,/无法连接/);assert.equal(p.data.busy,false);assert.ok(storage['adc-portal-session']);
failLogout=false;await p.logout();assert.equal(p.data.patient,null);assert.equal(storage['adc-portal-session'],undefined);
storage={};await p.refresh();assert.equal(p.data.patient,null);assert.equal(p.data.requests.length,0);
console.log('PASS: patient connection, cleared credential field, retry idempotency and expired-session data clearing');
})().catch(e=>{console.error(e);process.exitCode=1;});
