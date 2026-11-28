<script setup lang="ts">
import { computed,ref,onMounted,watch } from 'vue';
import qrcode from 'qrcode-generator';
import { api,money,datetime,key } from '../api';
import Icon from '../Icon.vue';
import Pager from '../Pager.vue';
import PatientForm from '../PatientForm.vue';
import AppointmentForm from '../AppointmentForm.vue';
const props=defineProps<{clinic:number;meta:any;context?:any}>();
const emit=defineEmits<{go:[id:string,payload?:any]}>();
const items=ref<any[]>([]),total=ref(0),query=ref(props.context?.query||''),error=ref(''),loading=ref(false),patient=ref<any>(null),editing=ref(false),creating=ref(false),booking=ref(false);
const connectionCode=ref(''),issuing=ref(false),copyStatus=ref('');
const connectionQr=computed(()=>{
  if(!connectionCode.value)return '';
  const qr=qrcode(0,'M');
  qr.addData('ruihe-patient:'+connectionCode.value);
  qr.make();
  return qr.createDataURL(5);
});
watch(patient,()=>{connectionCode.value='';copyStatus.value='';});
async function connectPatient(){
  const currentPatient=patient.value;
  if(issuing.value||!currentPatient||!window.confirm('请先核实本人身份。此二维码允许患者进入已核对的就诊档案，确定生成？'))return;
  issuing.value=true;
  connectionCode.value='';
  copyStatus.value='';
  error.value='';
  try{
    const result=await api('/portal/invites/'+currentPatient.id,'POST',{request_key:key()});
    if(patient.value===currentPatient)connectionCode.value=result.code;
  }catch(e:any){
    if(patient.value===currentPatient)error.value=e.message;
  }finally{issuing.value=false;}
}
async function copyConnectionCode(){
  const code=connectionCode.value;
  if(!code)return;
  let status;
  try{
    await navigator.clipboard.writeText(code);
    status='已复制，可单独发给已核实身份的患者。';
  }catch{
    status='无法自动复制，请选中下方关联码手动复制。';
  }
  if(connectionCode.value===code)copyStatus.value=status;
}
const page=ref(1),size=20;
function search(){page.value=1;load();}
function changePage(n:number){page.value=n;load();}
function age(p:any){const t=props.meta.now.slice(0,10),b=p.birth_date;return Number(t.slice(0,4))-Number(b.slice(0,4))-(t.slice(5)<b.slice(5)?1:0);}
let listSequence=0;
async function load(){const seq=++listSequence;loading.value=true;error.value='';try{const r=await api('/patients?clinic_id='+props.clinic+'&q='+encodeURIComponent(query.value)+'&limit='+size+'&offset='+((page.value-1)*size));if(seq!==listSequence)return;items.value=r.items;total.value=r.total;}catch(e:any){if(seq===listSequence)error.value=e.message;}finally{if(seq===listSequence)loading.value=false;}}
async function open(id:number){connectionCode.value='';error.value='';try{patient.value=await api('/patients/'+id);}catch(e:any){error.value=e.message;}}
async function saved(id:number){editing.value=false;creating.value=false;page.value=1;await load();await open(id);}
watch(()=>props.context,async v=>{if(v?.patientId)await open(v.patientId);else{patient.value=null;query.value=v?.query||'';page.value=1;await load();}});
onMounted(async()=>{await load();if(props.context?.patientId)await open(props.context.patientId);});
</script>
<template><button v-if="patient" class="back-link text-btn" @click="patient=null"><Icon name="back"/>返回患者列表</button><div class="page-heading"><div><h1>{{patient?'患者详情':'患者档案'}}</h1></div><div class="heading-actions" v-if="meta.user.role==='front'"><button v-if="patient" class="btn" :disabled="issuing" @click="connectPatient">生成档案关联二维码</button><button v-if="patient" class="btn" @click="editing=true">维护资料</button><button v-if="patient" class="btn primary" @click="booking=true"><Icon name="calendar"/>为此患者预约</button><button v-else class="btn primary" @click="creating=true"><Icon name="plus"/>患者建档</button></div></div><div v-if="error" class="inline-error">{{error}}</div>
<section v-if="patient&&connectionCode" class="panel" style="padding:20px">
  <h2>扫码关联就诊档案</h2>
  <p>请本人在瑞禾口腔小程序打开「关联档案」，点击「扫码关联」扫描下方二维码。10 分钟内有效，只能使用一次。</p>
  <img :src="connectionQr" width="205" height="205" alt="就诊档案关联二维码" style="display:block;object-fit:contain"/>
  <div class="row-actions">
    <button class="btn small" @click="copyConnectionCode">复制关联码</button>
    <button class="text-btn" @click="connectionCode='';copyStatus=''">关闭</button>
  </div>
  <p v-if="copyStatus" role="status">{{copyStatus}}</p>
  <details>
    <summary>查看备用关联码</summary>
    <input :value="connectionCode" readonly aria-label="患者关联码" style="width:100%"/>
  </details>
</section>
<section v-if="!patient" class="panel"><div class="toolbar"><form class="patient-search" role="search" @submit.prevent="search"><Icon name="search"/><input v-model="query" placeholder="输入姓名、电话或档案号" aria-label="检索患者" maxlength="100"/><button class="text-btn">查找</button></form><span class="tiny muted">{{total}} 份授权范围内的档案</span></div><div v-if="loading" class="loading-line">正在读取患者档案…</div><div v-else class="table-wrap"><table><thead><tr><th>患者</th><th>基本信息</th><th>联系电话</th><th>过敏信息</th><th></th></tr></thead><tbody><tr v-for="p in items"><td><div class="patient-cell"><span class="avatar" :class="p.id%2?'green':'rose'">{{p.name[0]}}</span><button class="table-name" @click="open(p.id)"><strong>{{p.name}}</strong><small>{{p.patient_no}}</small></button></div></td><td>{{p.sex}} · {{age(p)}} 岁</td><td class="numeric">{{p.phone}}</td><td><span v-if="!p.allergy_reviewed_at" class="pill amber">待核实</span><span v-else-if="p.allergies.length" class="pill red">{{p.allergies.map((x:any)=>x.name).join('、')}}</span><span v-else class="tiny muted">无已知过敏</span></td><td><button class="text-btn" @click="open(p.id)">打开档案 <Icon name="arrow"/></button></td></tr><tr v-if="!items.length"><td colspan="5"><div class="empty">未找到匹配患者。</div></td></tr></tbody></table></div><Pager :page="page" :total="total" :size="size" :busy="loading" @change="changePage"/></section>
<div v-else class="patient-layout"><aside class="panel patient-sidebar"><div class="patient-identity"><span class="avatar rose">{{patient.name[0]}}</span><h2>{{patient.name}}</h2><div class="id">{{patient.patient_no}}</div><span class="pill">{{patient.sex}} · {{age(patient)}} 岁</span><dl class="patient-meta"><dt>联系电话</dt><dd>{{patient.phone}}</dd><dt>出生日期</dt><dd>{{patient.birth_date}}</dd><dt>紧急联系人</dt><dd>{{patient.emergency_name}}</dd><dt>紧急电话</dt><dd>{{patient.emergency_phone}}</dd></dl></div><div class="patient-side-section"><h3>过敏与接诊提示</h3><div class="allergy-alert" :class="{pending:!patient.allergy_reviewed_at,neutral:patient.allergy_reviewed_at&&!patient.allergies.length}"><Icon name="alert"/><div>{{!patient.allergy_reviewed_at?'过敏信息待核实':patient.allergies.length?patient.allergies.map((x:any)=>x.name).join('、'):'已核实，无已知过敏'}}<small v-if="patient.allergy_reviewed_at">核对时间：{{datetime(patient.allergy_reviewed_at)}}</small></div></div></div><div class="patient-side-section"><h3>账单与联系资料</h3><p>{{patient.billing_address}}</p><p>{{patient.email||'未留电子邮箱'}}</p></div></aside><section class="panel"><div class="panel-header"><div><h2>就诊记录</h2><p>只显示当前岗位与门诊范围内可访问的记录</p></div><span class="pill green">{{patient.visits.length}} 次</span></div><div class="timeline"><div v-for="v in patient.visits" :key="v.id" class="timeline-item"><div class="timeline-top"><time>{{datetime(v.arrived_at)}} · {{v.clinic_name}}</time><span class="pill" :class="v.treatment_confirmed_at?'green':'blue'">{{v.treatment_confirmed_at?'治疗已确认':v.started_at?'诊疗中':'候诊中'}}</span></div><h3>{{v.chief_complaint}}</h3><p>接诊医生：{{v.dentist_name}} · {{v.visit_no}}</p><p v-if="v.invoice_id&&meta.user.role==='front'">应收 {{money(v.total_cents)}} · 余额 {{money(v.outstanding_cents)}}</p><div class="row-actions" style="margin-top:12px"><button v-if="meta.user.role==='dentist'" class="btn small soft" @click="emit('go','clinical',{visitId:v.id,clinicId:v.clinic_id})">打开诊疗记录 <Icon name="arrow"/></button><button v-if="meta.user.role==='front'&&v.treatment_confirmed_at" class="btn small soft" @click="emit('go','billing',{visitId:v.id,clinicId:v.clinic_id})">查看结算</button></div></div><div v-if="!patient.visits.length" class="empty">暂无已到诊记录，可先安排预约。</div></div></section></div>
<PatientForm v-if="creating||editing" :clinic="clinic" :patient="editing?patient:undefined" @close="editing=false;creating=false" @saved="saved"/><AppointmentForm v-if="booking" :clinic="clinic" :meta="meta" :patient-id="patient.id" @close="booking=false" @saved="booking=false"/>
</template>
