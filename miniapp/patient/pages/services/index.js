const {request,TOKEN}=require('../../utils/portal');
const key=()=>Date.now()+'-'+Math.random().toString(36).slice(2);
const TYPES=['CONSULT','CROSS_STORE','FEEDBACK','BINDING','GUARDIAN'];
const NAMES=['预约与就诊协助','跨店复诊协助','诊后反馈','档案关联协助','监护人代办协助'];
Page({data:{authRequired:true,patient:null,error:'',busy:false,loading:false,view:'tickets',clinics:[],clinicNames:[],clinicIndex:0,kinds:NAMES,kindIndex:0,body:'',tickets:[],messages:[],bill:null},
onLoad(q){this.requestKey=key();this.billId=q.billId||'';this.setData({view:this.billId?'bill':q.view==='messages'?'messages':'tickets',kindIndex:Math.max(0,TYPES.indexOf(q.kind))});},
onShow(){return this.refresh();},
connect(){wx.navigateTo({url:'/pages/portal/index'});},
async refresh(){const token=wx.getStorageSync(TOKEN),seq=this.seq=(this.seq||0)+1;if(!token){this.setData({authRequired:true,patient:null,tickets:[],messages:[],bill:null});return;}
this.setData({authRequired:false,loading:true,error:'',tickets:[],messages:[],bill:null});
try{const me=await request('/me');let extra={};if(this.data.view==='bill'){const b=await request('/bills/'+encodeURIComponent(this.billId));extra={bill:{...b,totalText:(b.total_cents/100).toFixed(2),paidText:(b.net_received_cents/100).toFixed(2),balanceText:(b.outstanding_cents/100).toFixed(2),lines:b.lines.map(l=>({...l,quantity:l.quantity_milli/1000,priceText:(l.unit_price_cents/100).toFixed(2),totalText:(l.subtotal_cents/100).toFixed(2)})),payments:b.payments.map(p=>({...p,amountText:(p.amount_cents/100).toFixed(2),directionText:p.direction==='REFUND'?'已核退款':'已核收款'}))}};}
else if(this.data.view==='messages')extra={messages:await request('/messages')};else extra={tickets:await request('/tickets')};
if(seq!==this.seq||token!==wx.getStorageSync(TOKEN))return;this.setData({patient:me.patient,clinics:me.clinics,clinicNames:me.clinics.map(c=>c.name),clinicIndex:Math.min(this.data.clinicIndex,Math.max(0,me.clinics.length-1)),...extra});
}catch(e){if(seq===this.seq)this.setData({error:e.message,authRequired:!wx.getStorageSync(TOKEN)});}finally{if(seq===this.seq)this.setData({loading:false});}},
clinic(e){this.requestKey=key();this.setData({clinicIndex:Number(e.detail.value)});},kind(e){this.requestKey=key();this.setData({kindIndex:Number(e.detail.value)});},body(e){this.requestKey=key();this.setData({body:e.detail.value});},
async submit(){if(this.data.busy)return;const c=this.data.clinics[this.data.clinicIndex];if(!c||!this.data.body.trim()){this.setData({error:'请选择门店并填写说明'});return;}this.setData({busy:true,error:''});try{await request('/tickets','POST',{clinic_id:c.id,kind:TYPES[this.data.kindIndex],body:this.data.body,request_key:this.requestKey});this.requestKey=key();this.setData({body:''});await this.refresh();wx.showToast({title:'已发送给门店',icon:'none'});}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}},
async read(e){if(this.data.busy)return;const m=this.data.messages.find(m=>m.key===e.currentTarget.dataset.key);if(!m||m.read)return;this.setData({busy:true,error:''});try{await request('/messages/read','POST',{key:m.key,version:m.version});await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}}
});
