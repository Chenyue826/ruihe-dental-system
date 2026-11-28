<script setup lang="ts">
import {ref,onMounted,watch} from 'vue';
import {api,courseDemo,key,datetime} from '../api';
import AppointmentForm from '../AppointmentForm.vue';
import PortalChanges from './PortalChanges.vue';
const mode=ref('bookings');
const props=defineProps<{clinic:number;meta:any}>();
const items=ref<any[]>([]),error=ref(''),loading=ref(false),selected=ref<any>(null),busy=ref(false);
const labels:Record<string,string>={PENDING:'待处理',CONFIRMED:'已安排',DECLINED:'未受理',CANCELLED:'患者已撤回'};
let seq=0;
async function load(){const s=++seq;loading.value=true;error.value='';try{const r=await api('/portal-inbox?clinic_id='+props.clinic);if(s===seq)items.value=r;}catch(e:any){if(s===seq)error.value=e.message;}finally{if(s===seq)loading.value=false;}}
async function decline(row:any){const reason=window.prompt('请填写不受理原因，患者端将看到这段说明');if(!reason?.trim()||busy.value)return;busy.value=true;try{await api('/portal-inbox/'+row.id+'/decline','POST',{reason,request_key:key()});await load();}catch(e:any){error.value=e.message;}finally{busy.value=false;}}
watch(()=>props.clinic,()=>{selected.value=null;load();});onMounted(load);
</script>
<template><div class="filters"><button class="btn" @click="mode='bookings'">新预约申请</button><button v-if="!courseDemo" class="btn" @click="mode='changes'">预约变更</button></div><PortalChanges v-if="mode==='changes'" :clinic="clinic" :meta="meta"/><template v-else><div class="page-heading"><div><h1>小程序预约申请</h1><p class="subtitle">申请尚未占用号源。</p></div><button class="btn" :disabled="loading" @click="load">刷新</button></div><div v-if="error" class="inline-error">{{error}}</div><section class="panel"><div v-if="loading" class="loading-line">正在读取申请…</div><div class="table-wrap"><table><thead><tr><th>患者</th><th>期望时间</th><th>需求</th><th>处理进度</th><th>操作</th></tr></thead><tbody><tr v-for="r in items" :key="r.id"><td>{{r.patient_name}}<small class="muted"> {{r.patient_no}}</small></td><td>{{datetime(r.preferred_at)}}</td><td>{{r.need}}</td><td>{{labels[r.state]}}<p>{{r.note}}</p></td><td><template v-if="r.state==='PENDING'"><a v-if="courseDemo&&!meta.csrf_token" href="/">登录演示账号</a><button v-else class="btn small" @click="selected=r">安排预约</button><button v-if="!courseDemo" class="text-btn" :disabled="busy" @click="decline(r)">不受理</button></template></td></tr><tr v-if="!loading&&!items.length"><td colspan="5" class="empty">暂无小程序申请</td></tr></tbody></table></div></section><AppointmentForm v-if="selected" :key="selected.id" :clinic="clinic" :meta="meta" :patient-id="selected.patient_id" :portal-request="selected" :day="selected.preferred_at.slice(0,10)" :slot="{time:selected.preferred_at.slice(11,16)}" @close="selected=null" @saved="selected=null;load()"/></template></template>
