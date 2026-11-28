const assert=require('node:assert/strict');
let fail=false,pending=[];
global.wx={getStorageSync:()=> 'fixture-token',removeStorageSync(){},request:o=>{pending.push(o);}};
const {load}=require('../utils/overview');
const page={data:{},setData(d){Object.assign(this.data,d);}};
function complete(batch,name){for(const o of batch)o.success({statusCode:200,data:o.url.endsWith('/me')?{patient:{id:name,name}}:{appointments:[{booking_state:'CONFIRMED'}],records:[],followups:[],bills:[{total_cents:12345,net_received_cents:10000,outstanding_cents:2345}]}});}
(async()=>{const first=load(page),a=pending.splice(0);const second=load(page),b=pending.splice(0);complete(b,'新档案');await second;complete(a,'旧档案');await first;assert.equal(page.data.livePatient.name,'新档案');assert.equal(page.data.live.bills[0].totalText,'123.45');assert.equal(page.data.live.appointments[0].status,'待到诊');
const failed=load(page),c=pending.splice(0);assert.equal(page.data.live,null);for(const o of c)o.fail();await failed;assert.match(page.data.liveError,/无法连接/);assert.equal(page.data.livePatient,null);console.log('PASS: live overview response ordering, money formatting and no stale clinical data on failure');})().catch(e=>{console.error(e);process.exitCode=1;});
