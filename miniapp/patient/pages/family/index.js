const {request,TOKEN}=require('../../utils/portal');
Page({data:{owner:null,members:[],outgoing:[],active:0,code:'',invite:'',error:'',busy:false},
onLoad(){},onShow(){return this.refresh();},
async refresh(){if(!wx.getStorageSync(TOKEN)){this.setData({members:[],outgoing:[],owner:null,error:'请先登录患者账号'});return;}
try{const r=await request('/family');this.setData({...r,active:Number(wx.getStorageSync('adc-active-patient')||r.owner.id),error:''});}catch(e){this.setData({error:e.message});}},
async select(e){if(this.data.busy)return;const id=Number(e.currentTarget.dataset.id);if(!this.data.members.some(m=>m.id===id))return;wx.setStorageSync('adc-active-patient',id);this.setData({active:id,invite:'',code:'',error:''});wx.showToast({title:'已切换就诊人',icon:'none'});},
code(e){this.setData({code:e.detail.value});},
issue(){if(this.data.busy)return;wx.showModal({title:'授权家属代办？',content:'家属将可以查看你的预约、已发布就诊摘要和账单，并提交预约申请。授权仅属于当前登录账号本人，可随时撤销。',success:async r=>{if(!r.confirm||this.data.busy)return;this.setData({busy:true,error:''});try{const i=await request('/family/invite','POST');this.setData({invite:i.code});}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}}});},
async accept(){if(this.data.busy)return;this.setData({busy:true,error:''});try{await request('/family/accept','POST',{code:this.data.code.trim()});this.setData({code:''});await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}},
revoke(e){if(this.data.busy)return;const id=Number(e.currentTarget.dataset.id);wx.showModal({title:'撤销家庭代办授权？',content:'撤销后立即失去该档案的访问权，已提交的业务记录仍保留。',success:async r=>{if(!r.confirm||this.data.busy)return;this.setData({busy:true,error:''});try{await request('/family/'+id+'/revoke','POST');wx.removeStorageSync('adc-active-patient');await this.refresh();}catch(e){this.setData({error:e.message});}finally{this.setData({busy:false});}}});},
connect(){wx.navigateTo({url:'/pages/portal/index'});}
});
