const {request,TOKEN}=require('../../utils/portal');
const {day}=require('../../utils/service');
const freshKey=()=>Date.now()+'-'+Math.random().toString(36).slice(2);
const LABELS={PENDING:'待门诊确认',CONFIRMED:'门诊已安排',DECLINED:'门诊未受理',CANCELLED:'已撤回'};
const BOOKING={CONFIRMED:'待到诊',ARRIVED:'已到诊',CANCELLED:'已取消',RESCHEDULED:'已改约',NO_SHOW:'未到诊'};
module.exports={data:{visibleSlots:[],doctorNames:['全部医生'],doctorIds:[0],doctorIndex:0,periodNames:['全天','上午','下午及晚上'],periodIndex:0,slots:[],slotIndex:-1,slotLoading:false,slotError:'',durationIndex:0,durations:[30,60,90],durationNames:['30分钟','60分钟','90分钟'],appointments:[],changes:[],changeId:0,changeKind:'',changeReason:'',authMode:'password',username:'',password:'',confirmPassword:'',showPassword:false,account:null,canManageAccount:false,code:'',showCode:false,patient:null,clinics:[],clinicNames:[],clinicIndex:0,date:'',time:'09:00',need:'',requests:[],error:'',busy:false,start:'',end:''},
onLoad(options={}){
  this.requestKey=freshKey();
  this.setData({date:day(1),start:day(0),end:day(30)});
  if(options.mode==='code') this.setData({authMode:'code'});
},
onShow(){if(wx.getStorageSync(TOKEN))return this.refresh();this.refreshSequence=(this.refreshSequence||0)+1;this.setData({patient:null,requests:[],account:null,canManageAccount:false,password:'',confirmPassword:''});},
showRequests(){wx.pageScrollTo({selector:'#booking-progress',duration:240});},
mode(e){this.setData({authMode:e.currentTarget.dataset.mode,error:'',password:'',confirmPassword:''});},username(e){this.setData({username:e.detail.value});},password(e){this.setData({password:e.detail.value});},confirmPassword(e){this.setData({confirmPassword:e.detail.value});},togglePassword(){this.setData({showPassword:!this.data.showPassword});},fillDemo(){this.setData({username:'demo',password:'123456',error:''});},
async login(){
  if(this.data.busy)return;
  if(this.data.username.trim().toLowerCase()==='demo'&&this.data.password==='123456'){
    if(wx.getStorageSync(TOKEN)){this.setData({error:'请先退出患者账号。'});return;}
    wx.setStorageSync('adc-local-demo',true);
    this.setData({password:'',showPassword:false,error:''});
    wx.reLaunch({url:'/pages/home/index'});
    return;
  }
  this.setData({busy:true,error:''});try{const r=await request('/login','POST',{username:this.data.username.trim(),password:this.data.password});wx.removeStorageSync('adc-active-patient');wx.setStorageSync(TOKEN,r.token);await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false,password:''});}},async saveAccount(){if(this.data.busy)return;if(this.data.password.length<12||this.data.password!==this.data.confirmPassword){this.setData({error:'请填写至少12位密码，并确保两次一致'});return;}this.setData({busy:true,error:''});try{const r=await request('/account','POST',{username:this.data.username.trim(),password:this.data.password});wx.removeStorageSync('adc-active-patient');wx.setStorageSync(TOKEN,r.token);await this.refresh();wx.showToast({title:'患者账号已设置',icon:'none'});}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false,password:'',confirmPassword:''});}},code(e){this.setData({code:e.detail.value});},toggleCode(){this.setData({showCode:!this.data.showCode});},
scanConnectionCode(){
  if(this.data.busy)return;
  wx.scanCode({
    scanType:['qrCode'],
    success:({result})=>{
      if(this.data.busy||this.data.authMode!=='code')return;
      const code=typeof result==='string'&&/^ruihe-patient:[A-Za-z0-9_-]{43}$/.test(result)
        ?result.slice('ruihe-patient:'.length):'';
      if(!code){this.setData({error:'请扫描瑞禾口腔前台显示的档案关联二维码。'});return;}
      this.setData({code,error:''});
      return this.connect();
    },
    fail:({errMsg}={})=>{
      if(!errMsg?.includes('cancel'))this.setData({error:'暂时无法扫码，可改用粘贴关联码。'});
    }
  });
},
pasteConnectionCode(){
  if(this.data.busy)return;
  wx.getClipboardData({
    success:({data})=>{
      if(this.data.busy||this.data.authMode!=='code')return;
      const code=typeof data==='string'?data.trim():'';
      if(!/^[A-Za-z0-9_-]{43}$/.test(code)){
        this.setData({error:'请先复制前台提供的完整关联码，再点粘贴。'});
        return;
      }
      this.setData({code,showCode:false,error:''});
    },
    fail:()=>this.setData({error:'无法读取剪贴板，请长按输入框粘贴。'})
  });
},
clinic(e){const c=this.data.clinics[Number(e.detail.value)];if(c)wx.setStorageSync('adc-selected-store-id',c.id);this.change({clinicIndex:Number(e.detail.value),slotIndex:-1,slots:[]});return this.loadSlots();},date(e){this.change({date:e.detail.value,slotIndex:-1,slots:[]});return this.loadSlots();},time(e){this.change({time:e.detail.value,slotIndex:-1});},need(e){this.change({need:e.detail.value});},
change(values){this.changeKey=freshKey();this.requestKey=freshKey();this.setData(values);},
doctor(e){this.setData({doctorIndex:Number(e.detail.value)});this.filterSlots();},period(e){this.setData({periodIndex:Number(e.detail.value)});this.filterSlots();},filterSlots(){const doctor=this.data.doctorIds[this.data.doctorIndex]||0,period=this.data.periodIndex;this.setData({visibleSlots:this.data.slots.map((s,index)=>({...s,index})).filter(s=>(!doctor||s.dentist_id===doctor)&&(!period||(period===1?s.timeText<'12:00':s.timeText>='12:00')))});},duration(e){this.change({durationIndex:Number(e.detail.value),slotIndex:-1,slots:[]});return this.loadSlots();},
selectSlot(e){const index=Number(e.currentTarget.dataset.index),s=this.data.slots[index];if(!s)return;this.change({slotIndex:index,time:s.starts_at.slice(11,16)});},
async loadSlots(){const c=this.data.clinics[this.data.clinicIndex];if(!c||!wx.getStorageSync(TOKEN))return;const selected=this.data.slots[this.data.slotIndex],seq=this.slotSequence=(this.slotSequence||0)+1,token=wx.getStorageSync(TOKEN);this.setData({slotLoading:true,slotError:'',slots:[],visibleSlots:[],slotIndex:-1});try{const r=await request('/availability?clinic_id='+c.id+'&day='+this.data.date+'&duration_minutes='+this.data.durations[this.data.durationIndex]);if(seq===this.slotSequence&&token===wx.getStorageSync(TOKEN)){const slots=r.slots.map(s=>({...s,timeText:s.starts_at.slice(11,16)}));const index=selected?slots.findIndex(s=>s.starts_at===selected.starts_at&&s.dentist_id===selected.dentist_id&&s.chair_id===selected.chair_id&&s.duration_minutes===selected.duration_minutes):-1;if(selected&&index<0)this.requestKey=freshKey();const doctors=Array.from(new Map(slots.map(s=>[s.dentist_id,s.doctor])).entries());this.setData({slots,slotIndex:index,doctorIds:[0,...doctors.map(d=>d[0])],doctorNames:['全部医生',...doctors.map(d=>d[1])],doctorIndex:0});this.filterSlots();}}catch(e){if(seq===this.slotSequence)this.setData({slotError:e.message});}finally{if(seq===this.slotSequence)this.setData({slotLoading:false});}},
async connect(){if(this.data.busy)return;this.setData({busy:true,error:''});try{const r=await request('/session','POST',{code:this.data.code.trim()});wx.removeStorageSync('adc-active-patient');wx.setStorageSync(TOKEN,r.token);this.setData({code:''});await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}},
async refresh(){const seq=this.refreshSequence=(this.refreshSequence||0)+1;const token=wx.getStorageSync(TOKEN);this.setData({error:''});try{const [me,requests,overview,changes]=await Promise.all([request('/me'),request('/requests'),request('/overview'),request('/changes')]);if(seq!==this.refreshSequence||token!==wx.getStorageSync(TOKEN))return;this.setData({appointments:(overview.appointments||[]).filter(a=>a.booking_state==='CONFIRMED'),changes:changes.map(c=>({...c,stateText:({PENDING:'待门诊处理',DONE:'已办理',REJECTED:'未受理',WITHDRAWN:'已撤回'})[c.state]||c.state,kindText:c.kind==='CANCEL'?'取消':'改约'})),patient:me.patient,account:me.account||null,canManageAccount:!!me.can_manage_account,username:me.account?.username||this.data.username,clinics:me.clinics,clinicNames:me.clinics.map(c=>c.name),clinicIndex:me.clinics.some(c=>c.id===Number(wx.getStorageSync('adc-selected-store-id')))?me.clinics.findIndex(c=>c.id===Number(wx.getStorageSync('adc-selected-store-id'))):Math.min(this.data.clinicIndex,Math.max(me.clinics.length-1,0)),requests:requests.map(r=>({...r,stateText:LABELS[r.state]||r.state,bookingText:BOOKING[r.booking_state]||r.booking_state||''}))});if(requests.some(r=>r.request_key===this.requestKey)){this.requestKey=freshKey();this.setData({need:'',slotIndex:-1});}await this.loadSlots();}catch(e){if(seq!==this.refreshSequence)return;if(!wx.getStorageSync(TOKEN))this.setData({patient:null,requests:[],account:null,canManageAccount:false});this.setData({error:e.message});}},
async submit(){if(this.data.busy)return;if(!this.data.need.trim()||!this.data.clinics[this.data.clinicIndex]){this.setData({error:'请选择门店并填写就诊需求'});return;}this.setData({busy:true,error:''});try{await request('/requests','POST',{clinic_id:this.data.clinics[this.data.clinicIndex].id,preferred_at:this.data.date+'T'+this.data.time+':00',need:this.data.need.trim(),request_key:this.requestKey,...(this.data.slotIndex>=0?((s)=>({dentist_id:s.dentist_id,chair_id:s.chair_id,duration_minutes:s.duration_minutes}))(this.data.slots[this.data.slotIndex]):{})});this.requestKey=freshKey();this.setData({need:''});await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}},
cancel(e){if(this.data.busy)return;const id=e.currentTarget.dataset.id;wx.showModal({title:'撤回预约申请？',content:'仅待确认申请可撤回；已经安排的预约请联系门诊。',success:async r=>{if(!r.confirm||this.data.busy)return;this.setData({busy:true,error:''});try{await request('/requests/'+id+'/cancel','POST');await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}}});},
selectChange(e){this.changeKey=freshKey();this.setData({changeId:Number(e.currentTarget.dataset.id),changeKind:e.currentTarget.dataset.kind,changeReason:'',error:''});},changeReason(e){this.changeKey=freshKey();this.setData({changeReason:e.detail.value});},closeChange(){if(!this.data.busy)this.setData({changeId:0,changeReason:''});},async submitChange(){if(this.data.busy)return;if(!this.data.changeReason.trim()){this.setData({error:'请填写申请原因'});return;}this.setData({busy:true,error:''});try{const d=this.data;const body={appointment_id:d.changeId,kind:d.changeKind,reason:d.changeReason,request_key:this.changeKey};if(d.changeKind==='RESCHEDULE')body.preferred_at=d.date+'T'+d.time+':00';await request('/changes','POST',body);this.setData({changeId:0,changeReason:''});await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}},withdrawChange(e){if(this.data.busy)return;const id=e.currentTarget.dataset.id;wx.showModal({title:'撤回变更申请？',content:'原预约继续保留，不会因撤回申请而取消。',success:async r=>{if(!r.confirm||this.data.busy)return;this.setData({busy:true,error:''});try{await request('/changes/'+id+'/withdraw','POST');await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}}});},
async logout(){if(this.data.busy)return;this.setData({busy:true,error:''});try{await request('/logout','POST');wx.removeStorageSync(TOKEN);wx.removeStorageSync('adc-active-patient');this.setData({patient:null,requests:[],code:'',need:'',password:'',confirmPassword:'',account:null,canManageAccount:false});}catch(e){if(!wx.getStorageSync(TOKEN))this.setData({patient:null,requests:[],account:null,canManageAccount:false});this.setData({error:e.message});}finally{this.setData({busy:false});}}
};
