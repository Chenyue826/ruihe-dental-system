const {request,TOKEN}=require('./portal');
const LABELS={CONFIRMED:'待到诊',ARRIVED:'已到诊',CANCELLED:'已取消',RESCHEDULED:'已改约',NO_SHOW:'未到诊'};
async function load(page){
 const seq=page.liveSequence=(page.liveSequence||0)+1;
 page.setData({online:true,liveLoading:true,liveError:'',live:null,livePatient:null});
 try{const [me,data]=await Promise.all([request('/me'),request('/overview')]);
  if(seq!==page.liveSequence)return;
  page.setData({livePatient:me.patient,live:{...data,appointments:data.appointments.map(a=>({...a,status:LABELS[a.booking_state]||a.booking_state})),
   bills:data.bills.map(b=>({...b,totalText:(b.total_cents/100).toFixed(2),paidText:(b.net_received_cents/100).toFixed(2),balanceText:(b.outstanding_cents/100).toFixed(2)}))}});
 }catch(e){if(seq===page.liveSequence)page.setData({liveError:e.message});}
 finally{if(seq===page.liveSequence)page.setData({liveLoading:false});}
}
module.exports={load,TOKEN};
