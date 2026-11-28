<script setup lang="ts">
import {ref,onMounted} from 'vue';
import {api,key,toast} from './api';
import Modal from './Modal.vue';
import PatientFiles from './PatientFiles.vue';
const props=defineProps<{visitId:number}>(),emit=defineEmits<{close:[]}>();
const summary=ref(''),instructions=ref(''),revision=ref(0),busy=ref(false),loading=ref(true),error=ref('');
const requestKey=ref(key());
onMounted(async()=>{try{const r=await api('/visits/'+props.visitId+'/patient-publication');if(r){summary.value=r.summary;instructions.value=r.instructions;revision.value=r.revision;}}catch(e:any){error.value=e.message;}finally{loading.value=false;}});
async function save(){if(busy.value||loading.value)return;busy.value=true;error.value='';try{await api('/visits/'+props.visitId+'/patient-publication','POST',{summary:summary.value,instructions:instructions.value,expected_revision:revision.value,request_key:requestKey.value});toast('已发布到患者小程序。');emit('close');}catch(e:any){error.value=e.message;}finally{busy.value=false;}}
</script>
<template><Modal title="发布给患者的就诊摘要" :busy="busy" :error="error" @close="!busy&&emit('close')"><p class="form-hint">发布后，患者可查看以下摘要和医嘱。</p><div v-if="loading">正在读取已发布内容…</div><form v-else id="publish-patient" @submit.prevent="save"><div class="field"><label>就诊摘要</label><textarea v-model="summary" required maxlength="500"/></div><div class="field"><label>医嘱与后续安排</label><textarea v-model="instructions" required maxlength="4000"/></div></form><PatientFiles v-if="!loading" :visit-id="visitId"/><template #footer><button class="btn" :disabled="busy" @click="emit('close')">取消</button><button class="btn primary" form="publish-patient" :disabled="busy||loading">确认发布给患者</button></template></Modal></template>
