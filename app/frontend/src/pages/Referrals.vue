<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { api, datetime, key } from '../api';

const props = defineProps<{clinic:number}>();
const data = ref<any>(null);
const patientQuery=ref(''),patientMatches=ref<any[]>([]);
async function findPatients(){try{patientMatches.value=(await api('/patients?clinic_id='+props.clinic+'&q='+encodeURIComponent(patientQuery.value)+'&limit=20')).items;}catch(e:any){error.value=e.message;}}
const patientNo = ref(''), destination = ref(0), reason = ref('');
const decision = ref<any>(null), resolution = ref('');
const error = ref(''), busy = ref(false);
const states: Record<string,string> = { PENDING:'待接收', ACCEPTED:'已接收', DECLINED:'已拒绝' };

async function update(action?:()=>Promise<void>) {
  busy.value = true;
  error.value = '';
  try {
    await action?.();
    data.value = await api('/referrals?clinic_id='+props.clinic);
  } catch (err:any) {
    error.value = err.message;
  } finally {
    busy.value = false;
  }
}
function send() {
  return update(async()=>{
    await api('/referrals','POST',{patient_no:patientNo.value,from_clinic_id:props.clinic,
      to_clinic_id:destination.value,reason:reason.value,request_key:key()});
    patientNo.value = '';
    reason.value = '';
  });
}
function resolve() {
  return update(async()=>{
    await api('/referrals/'+decision.value.id+'/resolve','POST',
      {accept:decision.value.accept,resolution:resolution.value,request_key:key()});
    decision.value = null;
  });
}
onMounted(()=>update());
</script>

<template>
  <div class="page-heading">
    <div><p class="eyebrow">门诊服务</p><h1>跨店转诊</h1><p class="subtitle">接收门店确认后，可用原档案号继续预约。</p></div>
    <button class="btn" :disabled="busy" @click="update()">刷新</button>
  </div>
  <p v-if="error" class="inline-error" role="alert">{{error}}</p>
  <template v-if="data">
    <form class="panel panel-body" @submit.prevent="send">
      <div class="field"><label for="referral-query">查找本店患者</label><div class="form-row"><input id="referral-query" v-model="patientQuery" placeholder="姓名、电话或档案号"><button class="btn" type="button" @click="findPatients">查找</button></div><button v-for="p in patientMatches" :key="p.id" type="button" class="btn" @click="patientNo=p.patient_no">{{p.name}} · {{p.patient_no}} · 选择</button></div><label class="field">本店患者档案号<input v-model="patientNo" maxlength="80" required></label>
      <label class="field">接收门店<select v-model="destination" required><option :value="0" disabled>请选择</option><option v-for="store in data.destinations" :key="store.id" :value="store.id">{{store.name}}</option></select></label>
      <label class="field">交接事项<textarea v-model="reason" placeholder="请填写接诊安排所需的交接事项" maxlength="500" required></textarea></label>
      <button class="btn primary" :disabled="busy||!destination">发起转诊</button>
    </form>
    <section class="panel table-wrap" style="margin-top:16px">
      <div class="panel-header"><h2>转诊记录</h2></div>
      <table><thead><tr><th>时间</th><th>门店</th><th>档案号</th><th>交接事项</th><th>处理进度</th><th>操作</th></tr></thead>
        <tbody><tr v-for="row in data.records" :key="row.id">
          <td>{{datetime(row.created_at)}}</td><td>{{row.source}} → {{row.destination}}</td><td>{{row.patient_no||'—'}}</td>
          <td>{{row.reason}}</td><td>{{states[row.state]}} {{row.resolution}}</td>
          <td v-if="row.to_clinic_id===clinic&&row.state==='PENDING'">
            <button class="btn small" :disabled="busy" @click="decision={id:row.id,accept:true}; resolution=''">接收</button>
            <button class="btn small" :disabled="busy" @click="decision={id:row.id,accept:false}; resolution=''">拒绝</button>
          </td><td v-else>—</td>
        </tr></tbody>
      </table>
      <p v-if="!data.records.length" class="empty">暂无转诊记录。</p>
    </section>
    <form v-if="decision" class="panel panel-body" style="margin-top:16px" @submit.prevent="resolve">
      <h2>{{decision.accept?'接收转诊':'拒绝转诊'}}</h2>
      <label class="field">回执<textarea v-model="resolution" required maxlength="500"></textarea></label>
      <button type="button" class="btn" :disabled="busy" @click="decision=null">取消</button>
      <button class="btn primary" :disabled="busy">确认提交</button>
    </form>
  </template>
</template>
