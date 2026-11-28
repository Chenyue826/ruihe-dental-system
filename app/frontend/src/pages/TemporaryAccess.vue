<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { api, datetime, key } from '../api';

defineProps<{meta:any}>();
const users = ref<any[]>([]);
const grants = ref<any[]>([]);
const account = ref(0), clinic = ref(0), expires = ref(''), reason = ref('');
const error = ref(''), busy = ref(false);

async function run(action:()=>Promise<void>) {
  busy.value = true;
  error.value = '';
  try {
    await action();
    grants.value = await api('/temporary-access');
  } catch (err:any) {
    error.value = err.message;
  } finally {
    busy.value = false;
  }
}

function grant() {
  return run(async()=>{
    await api('/temporary-access','POST',{account_id:account.value,clinic_id:clinic.value,
      expires_at:expires.value,reason:reason.value,request_key:key()});
    expires.value = '';
    reason.value = '';
  });
}
function revoke(id:number) {
  return run(async()=>{ await api('/temporary-access/'+id+'/revoke','POST',{request_key:key()}); });
}
onMounted(()=>run(async()=>{
  users.value = (await api('/users')).filter((user:any)=>user.enabled&&['front','dentist','manager'].includes(user.role));
}));
</script>

<template>
  <div class="page-heading"><div><p class="eyebrow">系统管理</p><h1>临时跨店授权</h1><p class="subtitle">员工可按原岗位在额外门店工作，授权到期自动失效。</p></div></div>
  <p v-if="error" class="inline-error" role="alert">{{error}}</p>
  <form class="panel panel-body" @submit.prevent="grant">
    <label class="field">员工<select v-model="account" required><option disabled :value="0">请选择</option><option v-for="user in users" :key="user.id" :value="user.id">{{user.display_name}} · {{user.login_name}}</option></select></label>
    <label class="field">门店<select v-model="clinic" required><option disabled :value="0">请选择</option><option v-for="store in meta.clinics" :key="store.id" :value="store.id">{{store.name}}</option></select></label>
    <label class="field">到期时间（北京时间）<input v-model="expires" type="datetime-local" required></label>
    <label class="field">授权原因<textarea v-model="reason" required maxlength="500"></textarea></label>
    <button class="btn primary" :disabled="busy||!account||!clinic">授予临时权限</button>
  </form>
  <section class="panel table-wrap" style="margin-top:16px">
    <div class="panel-header"><h2>授权记录</h2><button class="btn small" :disabled="busy" @click="run(async()=>{})">刷新</button></div>
    <table><thead><tr><th>员工</th><th>门店</th><th>到期</th><th>原因</th><th>状态</th><th>操作</th></tr></thead>
      <tbody><tr v-for="row in grants" :key="row.id">
        <td>{{row.display_name}}</td><td>{{row.clinic_name}}</td><td>{{datetime(row.expires_at)}}</td>
        <td>{{row.reason}}</td><td>{{row.active?'有效':row.revoked_at?'已撤回':'已到期'}}</td>
        <td><button v-if="row.active" class="btn small" :disabled="busy" @click="revoke(row.id)">撤回</button></td>
      </tr></tbody>
    </table>
  </section>
</template>
