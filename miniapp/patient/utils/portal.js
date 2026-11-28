const {apiBase}=require('../config');
const TOKEN='adc-portal-session';
function networkMessage(detail=''){
  if (/domain list|合法域名/i.test(detail)) return '门诊服务的微信请求域名尚未配置，请联系开发者完成配置后重新预览。';
  if (/timeout|timed out/i.test(detail)) return '门诊服务响应超时，可能正在唤醒。请稍后重试；已提交的申请请先刷新核对。';
  if (/ssl|certificate|cert_/i.test(detail)) return '安全连接未建立，请检查网络后重试。';
  return '门诊服务暂时无法连接，请检查网络后重试。已提交的申请请先刷新核对，不要重复填写。';
}
function request(path,method='GET',data){
  const token=wx.getStorageSync(TOKEN),active=wx.getStorageSync('adc-active-patient');
  return new Promise((resolve,reject)=>wx.request({url:apiBase+'/api/portal'+path,method,data,timeout:60000,
    header:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{}),...(active?{'X-Patient-ID':String(active)}:{})},
    success:r=>{if(token!==wx.getStorageSync(TOKEN)||active!==wx.getStorageSync('adc-active-patient')){reject(Error('就诊人或登录状态已切换，请刷新后查看。'));return;}if(r.statusCode>=200&&r.statusCode<300){resolve(r.data);return;}
      if(r.statusCode===401){wx.removeStorageSync(TOKEN);wx.removeStorageSync('adc-active-patient');}
      reject(Error(typeof r.data?.detail==='string'?r.data.detail:'请检查填写内容，或刷新后重试'));},
    fail:e=>{console.warn('ADC portal request failed',e?.errMsg||'');reject(Error(networkMessage(e?.errMsg)));}}));
}
module.exports={request,TOKEN,networkMessage};
