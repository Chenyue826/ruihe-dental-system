// 独立本机演示仓库，不访问员工账户或真实病历。
const KEY='adc-patient-demo-v2';
const {availableSlots}=require('./scheduling');
const NEEDS=['牙齿不适','检查洁牙','儿童看牙','修复咨询','矫正咨询','不确定，请协助'];
const STATUS={PENDING:'待门店确认',CANCELLED:'已取消'};
function day(n,now){const d=new Date(now||Date.now());d.setDate(d.getDate()+n);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function initial(now){return {version:2,active:'p1',patients:[{id:'p1',name:'林女士（演示）',relation:'本人'},{id:'p2',name:'小林（演示）',relation:'监护人代办'}],appointments:[],requests:[],messages:[],feedback:[],followups:[{id:'f1',patientId:'p1',storeId:1,doctor:'李医生（演示）',due:day(8,now)}],records:[{id:'v1',patientId:'p1',storeId:1,date:day(-6,now),doctor:'李医生（演示）',summary:'口腔检查记录（演示）',instructions:'这里展示医生已确认并发布的个体化医嘱。当前仅演示结构，不构成医疗建议。',published:true}],bills:[{id:'b1',patientId:'p1',storeId:1,title:'口腔检查（演示账单）',total:10000,paid:10000}]};}
function repository(storage,clock){
 const now=clock||(()=>Date.now());
 const read=()=>{const s=storage.get(KEY);return s&&s.version===2?JSON.parse(JSON.stringify(s)):initial(now());};
 const write=s=>storage.set(KEY,s);
 const uid=p=>p+now().toString(36)+Math.random().toString(36).slice(2,9);
 function patient(s,id){if(!s.patients.some(p=>p.id===id))throw Error('请选择有效就诊人');}
 function slots(storeId,date,pid,fid,need){
  const s=read();patient(s,pid);
  if(![1,2].includes(Number(storeId)))return [];
  const f=fid?s.followups.find(f=>f.id===fid&&f.patientId===pid):null;
  if(fid&&!f)throw Error('复诊任务不属于当前就诊人');
  if(f&&f.storeId!==Number(storeId))return [];
  if(date<=day(0,now())||date>day(14,now()))return [];
  return availableSlots(s.appointments,Number(storeId),date,pid,NEEDS.indexOf(need));
 }
 function notify(s,title,body){s.messages.unshift({id:uid('m'),patientId:s.active,title,body,read:false});}
 return {read,slots,reset(){write(initial(now()));},
  active(pid){const s=read();patient(s,pid);s.active=pid;write(s);},
  addPatient(name,child){const s=read();name=(name||'').trim();if(!name||name.length>30)throw Error('请输入1–30字的虚构姓名');if(s.patients.length>=10)throw Error('演示最多添加10位');const p={id:uid('p'),name:name+'（演示）',relation:child?'监护人代办':'本人'};s.patients.push(p);write(s);return p;},
  book(b){const s=read();patient(s,b.patientId);if(b.patientId!==s.active)throw Error('就诊人已变化，请重新核对');const prior=s.appointments.find(a=>a.requestKey===b.requestKey);if(prior)return prior;if(!b.requestKey||!NEEDS.includes(b.need))throw Error('预约信息不完整');const slot=slots(b.storeId,b.day,b.patientId,b.followupId,b.need).find(t=>t.time===b.time);if(!slot)throw Error('该演示时段已不可用，请重新选择');if(b.followupId&&s.appointments.some(a=>a.followupId===b.followupId&&a.state==='PENDING'))throw Error('该复诊任务已有预约');const a={...b,id:uid('a'),storeId:Number(b.storeId),doctor:slot.doctor,doctorId:slot.doctorId,chairId:slot.chairId,durationMinutes:slot.durationMinutes,cleanupMinutes:slot.cleanupMinutes,endTime:slot.endTime,state:'PENDING'};s.appointments.unshift(a);notify(s,'演示预约已提交','仅保存本机，未送达门店，不代表真实预约成功。');write(s);return a;},
  cancel(id,reason){const s=read();const a=s.appointments.find(a=>a.id===id&&a.patientId===s.active);if(!a||a.state!=='PENDING')throw Error('当前预约不可取消');if(!String(reason||'').trim())throw Error('请填写取消原因');a.state='CANCELLED';a.reason=reason;notify(s,'演示预约已取消','取消记录仅在本机生效，不产生退款。');write(s);},
  request(type,body,aid){const s=read();patient(s,s.active);body=String(body||'').trim();if(body.length<2||body.length>500)throw Error('请填写2–500字的演示说明');if(aid&&!s.appointments.some(a=>a.id===aid&&a.patientId===s.active&&a.state==='PENDING'))throw Error('预约不可申请变更');const r={id:uid('r'),patientId:s.active,type,body,appointmentId:aid||'',state:'仅保存在本机演示'};if(type==='feedback')s.feedback.unshift(r);else s.requests.unshift(r);notify(s,'演示记录已保存','未发送给门店，真实使用需接通员工任务。');write(s);return r;},
  markRead(id){const s=read();const m=s.messages.find(m=>m.id===id&&m.patientId===s.active);if(m)m.read=true;write(s);}
 };
}
const current=()=>repository({get:k=>wx.getStorageSync(k),set:(k,v)=>wx.setStorageSync(k,v)});
module.exports={repository,current,day,NEEDS,STATUS,KEY};
