let csrf = '';
export const courseDemo = location.pathname==='/demo/';
const courseRole = new URLSearchParams(location.search).get('role') || 'front';
const apiBase = courseDemo?'/demo/api':'/api';
export function setCsrf(value: string) { csrf = value; }
export function key() {
  // getRandomValues also works on an HTTP LAN address, unlike randomUUID.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const h = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
}
export async function api(path: string, method = 'GET', body?: unknown, options: {quietAuth?:boolean, absolute?:boolean} = {}): Promise<any> {
  const response = await fetch(options.absolute ? path : apiBase + path, {
    method, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(courseDemo ? { 'X-Course-Role': courseRole } : {}), ...(method !== 'GET' ? { 'X-CSRF-Token': csrf } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => { throw new Error('网络连接失败，当前结果未更新。请检查网络后重试；如已提交资金记录，请先刷新核对结果。'); });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (!options.quietAuth && response.status === 401 && path !== '/auth/login' && path !== '/auth/me')
      window.dispatchEvent(new CustomEvent('adc:expired'));
    const message = Array.isArray(result.detail)
      ? '请检查填写内容：' + result.detail.map((x: any) => x.loc?.slice(1).join('.') + ' ' + x.msg).join('；')
      : result.detail || '操作未完成，请稍后重试。';
    throw Object.assign(new Error(message), {status:response.status});
  }
  return result;
}
export function toast(message: string) { window.dispatchEvent(new CustomEvent('adc:toast', { detail: message })); }
export function money(cents: number | null | undefined) {
  return cents == null ? '待核' : '¥' + (cents / 100).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
export function datetime(value: string) { return value?.replace('T', ' ').slice(0, 16) || '—'; }
export function nowLocal(seconds = false) {
  const parts = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', ...(seconds ? { second: '2-digit' as const } : {}), hour12: false }).format(new Date());
  return parts.replace(' ', 'T');
}
export const states: Record<string, [string, string]> = {
  CONFIRMED: ['待到诊', ''], ARRIVED: ['已到诊', 'green'], WAITING: ['候诊中', 'amber'],
  IN_TREATMENT: ['诊疗中', 'blue'], AWAIT_BILLING: ['待出单', 'green'],
  AWAIT_PAYMENT: ['待收款', 'amber'], COMPLETED: ['已完成', ''],
  CANCELLED: ['已取消', ''], RESCHEDULED: ['已改约', ''], NO_SHOW: ['已爽约', 'red'],
};
export function stateLabel(s: string) { return states[s]?.[0] || s; }
export function stateColor(s: string) { return states[s]?.[1] || ''; }

export async function download(path:string,filename:string){
 const response=await fetch(apiBase+path,{credentials:'same-origin',headers:courseDemo?{'X-Course-Role':courseRole}:{}});
 if(!response.ok){const data=await response.json().catch(()=>({}));if(response.status===401)window.dispatchEvent(new CustomEvent('adc:expired'));throw new Error(data.detail||'导出未完成。');}
 const url=URL.createObjectURL(await response.blob());const a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
