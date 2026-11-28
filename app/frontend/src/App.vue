<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue';
import { api, courseDemo, setCsrf, toast } from './api';
import Icon from './Icon.vue';
import Modal from './Modal.vue';
import Dashboard from './pages/Dashboard.vue';
import Appointments from './pages/Appointments.vue';
import PortalInbox from './pages/PortalInbox.vue';
import PatientServices from './pages/PatientServices.vue';
import Followups from './pages/Followups.vue';
import Patients from './pages/Patients.vue';
import Clinical from './pages/Clinical.vue';
import Billing from './pages/Billing.vue';
import Resources from './pages/Resources.vue';
import Reports from './pages/Reports.vue';
import StoreOverview from './pages/StoreOverview.vue';
import GroupOverview from './pages/GroupOverview.vue';
import CashHandoff from './pages/CashHandoff.vue';
import TemporaryAccess from './pages/TemporaryAccess.vue';
import Referrals from './pages/Referrals.vue';
const meta = ref<any>(null), route = ref('workbench'), clinic = ref(1), booting = ref(true);
const mobileNav=ref(false);
const showPassword = ref(false), rememberAccount = ref(false), connectionSlow = ref(false);
let connectionTimer: ReturnType<typeof setTimeout>;
function rememberLogin() { try { if(rememberAccount.value) localStorage.setItem('ruihe:account',username.value.trim()); else localStorage.removeItem('ruihe:account'); } catch {} }
const username = ref(''), password = ref(''), loginError = ref(''), logging = ref(false);
const demoLogin = computed(()=>username.value.trim().toLowerCase()==='demo'&&password.value==='123456');
const notice = ref(''), pageError = ref(''), search = ref(''), context = ref<any>({});
let noticeTimer: ReturnType<typeof setTimeout>;
const forcedPassword=ref(false);
const changing = ref(false), passwordDialog = ref(false), passwordError = ref(''), oldPassword = ref(''), newPassword = ref('');
const entries = [
  { id:'workbench', title:'当日工作', icon:'home', roles:['front','dentist'] },
  { id:'patientServices', title:'患者服务', icon:'people', roles:['front','manager','executive','admin'] },
  { id:'portalInbox', title:'小程序申请', icon:'calendar', roles:['front'] },
  { id:'followups', title:'后续任务', icon:'calendar', roles:['front','dentist'] },
  { id:'appointments', title:'预约排班', icon:'calendar', roles:['front','dentist'] },
  { id:'patients', title:'患者档案', icon:'people', roles:['front','dentist'] },
  { id:'referrals', title:'跨店转诊', icon:'people', roles:['front'] },
  { id:'clinical', title:'诊疗记录', icon:'tooth', roles:['dentist'] },
  { id:'billing', title:'结算收款', icon:'bill', roles:['front','finance'] },
  { id:'store', title:'本店经营', icon:'chart', roles:['manager'] },
  { id:'handoff', title:'每日交班对账', icon:'bill', roles:['front','finance','manager'] },
  { id:'resources', title:'诊所资源', icon:'settings', roles:['front','dentist','finance','manager','executive','admin'] },
  { id:'group', title:'集团经营总览', icon:'chart', roles:['executive'] },
  { id:'temporaryAccess', title:'临时跨店授权', icon:'lock', roles:['admin'] },
  { id:'reports', title:'集团季度经营', icon:'chart', roles:['finance','executive'] },
];
const allowed = computed(() => entries.filter(x=>x.roles.includes(meta.value?.user?.role)));
const current = computed(()=>({patientServices:PatientServices,portalInbox:PortalInbox,followups:Followups,workbench:Dashboard, appointments:Appointments, patients:Patients, clinical:Clinical, billing:Billing, resources:Resources, reports:Reports, store:StoreOverview, group:GroupOverview, handoff:CashHandoff, temporaryAccess:TemporaryAccess, referrals:Referrals}[route.value]));
function mayNavigate(){return window.dispatchEvent(new Event('adc:before-navigate',{cancelable:true}));}
function changeCourseRole(event: Event) {
  const select = event.target as HTMLSelectElement;
  if (!mayNavigate()) {
    select.value = meta.value.user.role;
    return;
  }
  const start = {dentist: '#clinical', manager: '#store', admin: '#resources'}[select.value] || '';
  location.assign(`/demo/?role=${encodeURIComponent(select.value)}${start}`);
}
function changeClinic(e:Event){const target=e.target as HTMLSelectElement;if(!mayNavigate()){target.value=String(clinic.value);return;}context.value={};clinic.value=Number(target.value);}
function go(id:string, payload:any = {}) { if(!mayNavigate())return; mobileNav.value=false; if(payload.clinicId&&meta.value?.clinics.some((c:any)=>c.id===payload.clinicId))clinic.value=payload.clinicId; context.value = payload; route.value = id; history.replaceState(null,'','#'+id); window.scrollTo(0,0); }
async function bootstrap(quietAuth=false) {
  meta.value = await api('/bootstrap','GET',undefined,{quietAuth}); setCsrf(meta.value.csrf_token);
  if (!meta.value.clinics.some((c:any)=>c.id===clinic.value)) clinic.value=meta.value.clinics[0]?.id;
  const requested=location.hash.slice(1);
  route.value=allowed.value.some(x=>x.id===requested)?requested:(meta.value.user.role==='executive'?'group':allowed.value[0].id);
}
async function login() {
  if(logging.value)return;
  if(demoLogin.value){
    logging.value=true;
    loginError.value='';
    try {
      await api('/demo/api/course/staff-login','POST',{username:'demo',password:'123456'},{absolute:true});
      location.assign('/demo/#portalInbox');
    } catch (error:any) {
      loginError.value=error.message;
    } finally {
      logging.value=false;
    }
    return;
  }
  if(booting.value)return;
  logging.value=true;loginError.value='';showPassword.value=false;
  try { const result=await api('/auth/login','POST',{username:username.value,password:password.value});setCsrf(result.csrf_token);rememberLogin();if(result.user.must_change_password){oldPassword.value=password.value;password.value='';forcedPassword.value=true;passwordDialog.value=true;return;}password.value='';await bootstrap(); }
  catch(e:any){loginError.value=e.message;}finally{logging.value=false;}
}
function fillDemo() { username.value='demo';password.value='123456';loginError.value=''; }
async function logout() { if(!mayNavigate())return;if(courseDemo){try{if(meta.value.csrf_token)await api('/auth/logout','POST',{});}finally{location.assign('/');}return;}try{await api('/auth/logout','POST',{});}finally{meta.value=null;setCsrf('');username.value='';password.value='';} }
function expired(){meta.value=null;setCsrf('');loginError.value='登录已失效，请重新登录。';}
function onToast(e:Event){notice.value=(e as CustomEvent).detail;clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>notice.value='',4500);}
async function changePassword(){changing.value=true;passwordError.value='';try{await api('/auth/password','POST',{old_password:oldPassword.value,new_password:newPassword.value});passwordDialog.value=false;forcedPassword.value=false;oldPassword.value='';newPassword.value='';expired();toast('密码已修改，请使用新密码登录。');}catch(e:any){passwordError.value=e.message;}finally{changing.value=false;}}
onMounted(async()=>{
  window.addEventListener('adc:expired',expired);window.addEventListener('adc:toast',onToast);
  try { const remembered=localStorage.getItem('ruihe:account');if(remembered){username.value=remembered;rememberAccount.value=true;} } catch {}
  connectionTimer=setTimeout(()=>connectionSlow.value=true,8000);
  try { await bootstrap(true); }
  catch(e:any) {
    if(e.status===403) {
      try { const me=await api('/auth/me');setCsrf(me.csrf_token);if(me.user.must_change_password){forcedPassword.value=true;passwordDialog.value=true;} }
      catch(err:any){if(err.status!==401)loginError.value=err.message;}
    } else if(e.status!==401) loginError.value=e.message;
  } finally {booting.value=false;clearTimeout(connectionTimer);connectionSlow.value=false;}
});
onUnmounted(()=>{clearTimeout(connectionTimer);window.removeEventListener('adc:expired',expired);window.removeEventListener('adc:toast',onToast);clearTimeout(noticeTimer);});
</script>
<template>
  <div v-if="!meta" class="login-page">
    <div class="login-story"><img class="login-photo" src="/assets/ruihe-login.webp" alt="瑞禾口腔诊室设计效果图" fetchpriority="high"/><span class="login-photo-caption">诊室设计效果图</span></div>
    <form class="login-form" @submit.prevent="login"><div class="brand login-brand"><span class="brand-mark"><Icon name="tooth"/></span><span><strong>瑞禾口腔</strong><small>RUIHE DENTAL</small></span></div><h1>登录门诊工作台</h1><div class="field login-account-field" :class="{'show-demo-hint':demoLogin}"><label for="username">账号</label><div class="login-input"><Icon name="people"/><input id="username" v-model="username" placeholder="请输入账号" autocomplete="username" required maxlength="80" /></div><button v-if="!courseDemo" type="button" class="login-demo-hint" @click="fillDemo"><span>演示账号 <strong>demo</strong> · 密码 <strong>123456</strong></span><span>填入</span></button></div><div class="field"><label for="password">密码</label><div class="login-input login-password"><Icon name="lock"/><input id="password" v-model="password" placeholder="请输入密码" :type="showPassword ? 'text' : 'password'" autocomplete="current-password" required maxlength="200" /><button type="button" class="login-password-toggle" :aria-label="showPassword ? '隐藏密码' : '显示密码'" aria-controls="password" :title="showPassword ? '隐藏密码' : '显示密码'" @click="showPassword=!showPassword"><Icon :name="showPassword ? 'eyeOff' : 'eye'"/></button></div></div><label class="remember-account"><input v-model="rememberAccount" type="checkbox"/>记住账号</label><div v-if="loginError" class="form-error" role="alert">{{loginError}}</div><button class="btn primary" :disabled="logging||(booting&&!demoLogin)">{{logging?'正在登录…':booting&&!demoLogin?'正在连接…':'登录'}}</button><p class="login-connection" role="status" aria-live="polite" v-if="booting||logging">{{connectionSlow?'服务启动较慢，正在连接，请稍候。':booting?'正在检查登录状态…':'正在读取工作资料…'}}</p><p class="login-help">忘记密码？请联系管理员</p></form>
  </div>
  <template v-else>
    <a class="skip-link" href="#main">跳转到主要内容</a>
    <header class="topbar workspace-topbar">
      <button class="btn mobile-menu" aria-label="打开或关闭导航" :aria-expanded="mobileNav" @click="mobileNav=!mobileNav">导航</button>
      <a class="brand workspace-brand" href="#workbench" @click.prevent="go(allowed[0].id)"><span class="brand-mark"><Icon name="tooth"/></span><span><strong>瑞禾口腔</strong><small>RUIHE DENTAL</small></span></a>
      <form v-if="['front','dentist'].includes(meta.user.role)" class="workspace-search" role="search" @submit.prevent="go('patients',{query:search})">
        <Icon name="search"/><input v-model="search" aria-label="查找患者" placeholder="搜索姓名或档案号" maxlength="100"/>
      </form>
      <div class="topbar-right">
        <div class="clinic-picker">
          <Icon name="building"/><label class="sr-only" for="clinic">当前门诊</label>
          <span v-if="['group','reports'].includes(route)" class="scope-label">全集团 · {{meta.clinics.length}} 家门诊</span>
          <select v-else id="clinic" :value="clinic" @change="changeClinic"><option v-for="c in meta.clinics" :value="c.id">{{c.name}}</option></select>
        </div>
        <span class="account-avatar">{{meta.user.display_name.slice(0,1)}}</span>
        <div class="account-label">{{meta.user.display_name}}<small>{{meta.user.role_label}}</small></div>
        <button class="text-btn logout-btn" @click="logout">{{courseDemo?'退出演示':'退出'}}</button>
      </div>
    </header>
    <aside class="sidebar" :class="{mobileOpen:mobileNav}" aria-label="系统导航"><div class="sidebar-caption">日常工作</div><nav><button v-for="entry in allowed.filter(x=>!['resources','reports','group','temporaryAccess'].includes(x.id))" :key="entry.id" :aria-label="entry.title" :title="entry.title" class="nav-item" :class="{active:route===entry.id}" :aria-current="route===entry.id?'page':undefined" @click="go(entry.id)"><Icon :name="entry.icon"/><span>{{entry.title}}</span></button></nav><div class="sidebar-caption management-caption">门诊管理</div><nav><button v-for="entry in allowed.filter(x=>['resources','reports','group','temporaryAccess'].includes(x.id))" :key="entry.id" :aria-label="entry.title" :title="entry.title" class="nav-item" :class="{active:route===entry.id}" @click="go(entry.id)"><Icon :name="entry.icon"/><span>{{entry.title}}</span></button></nav><div class="sidebar-bottom"><button v-if="!courseDemo" class="text-btn" @click="passwordDialog=true">修改本人密码 <Icon name="lock"/></button><div v-if="meta.demo_seed" class="design-label"><i></i>课程演示</div></div></aside>
    <div class="shell">
    <main id="main" tabindex="-1">
      <div v-if="courseDemo" class="course-demo-banner">
        <span>课程演示 · 虚构数据<span v-if="meta.user.role==='front'&&meta.csrf_token"> · 可处理小程序预约</span></span>
        <div class="course-demo-role">
          <label for="course-demo-role">切换岗位</label>
          <select id="course-demo-role" :value="meta.user.role" @change="changeCourseRole">
            <option v-for="role in meta.course_roles" :key="role.id" :value="role.id">{{ role.label }}</option>
          </select>
        </div>
      </div>
      <div v-if="pageError" class="form-error">{{pageError}}</div><component :is="current" :key="route+'-'+clinic" :clinic="clinic" :meta="meta" :context="context" @go="go" @refresh-meta="bootstrap()"/>
    </main></div>
  </template>
  <div v-if="notice" class="toast" role="status">{{notice}}</div>
  <Modal v-if="passwordDialog" :title="forcedPassword?'首次登录请更换初始密码':'修改本人密码'" :busy="changing" :error="passwordError" @close="!changing&&!forcedPassword&&(passwordDialog=false)"><form id="password-form" @submit.prevent="changePassword"><div class="field"><label>原密码</label><input v-model="oldPassword" type="password" autocomplete="current-password" required/></div><div class="field"><label>新密码（至少12位）</label><input v-model="newPassword" type="password" autocomplete="new-password" minlength="12" maxlength="200" required/></div></form><template #footer><button v-if="!forcedPassword" class="btn" :disabled="changing" @click="passwordDialog=false">取消</button><button form="password-form" class="btn primary" :disabled="changing">保存新密码</button></template></Modal>
</template>
