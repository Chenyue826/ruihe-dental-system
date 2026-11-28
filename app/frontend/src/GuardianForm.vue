<script setup lang="ts">
import {ref} from 'vue';
import {api,key,toast} from './api';
const props=defineProps<{clinic:number}>();
const form=ref({caregiver_no:'',child_no:'',evidence:'',request_key:key()}),busy=ref(false),error=ref('');
async function submit(){if(busy.value)return;busy.value=true;error.value='';try{await api('/family/guardian','POST',{...form.value,clinic_id:props.clinic});form.value={caregiver_no:'',child_no:'',evidence:'',request_key:key()};toast('监护人代办关系已办理');}catch(e:any){error.value=e.message;}finally{busy.value=false;}}
</script>
<template><section class="panel panel-body"><h2>办理儿童监护代办</h2><p class="form-hint">先核实成年监护人、儿童身份及监护关系。双方需已在当前门店建档，监护人已设置本人患者账号。核验依据仅供门店留档，不向患者公开。</p><div v-if="error" class="inline-error">{{error}}</div><form @submit.prevent="submit" style="max-width:650px"><div class="field"><label for="caregiver-no">监护人档案号</label><input id="caregiver-no" v-model="form.caregiver_no" maxlength="80" required/></div><div class="field"><label for="child-no">儿童档案号</label><input id="child-no" v-model="form.child_no" maxlength="80" required/></div><div class="field"><label for="guardian-evidence">已核实的关系及依据</label><textarea id="guardian-evidence" v-model="form.evidence" maxlength="500" required placeholder="记录核验方式及结果，请勿录入完整证件号码"/></div><button class="btn primary" :disabled="busy">确认已核验并办理授权</button></form></section></template>
