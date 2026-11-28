<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { api, datetime, key, money } from '../api';

const props = defineProps<{clinic:number;meta:any}>();
const day = ref(props.meta.now.slice(0,10));
const report = ref<any>(null);
const editing = ref<any>(null);
const counted = ref('');
const note = ref('');
const error = ref('');
const busy = ref(false);
const requestKey = ref('');
const url = computed(() => '/cash-handoff/'+props.clinic+'/'+day.value);
let sequence = 0;

async function load() {
  const current = ++sequence;
  editing.value = null;
  report.value = null;
  error.value = '';
  if (!day.value) return;
  try {
    const result = await api(url.value);
    if (current===sequence) report.value = result;
  } catch (err:any) {
    if (current===sequence) error.value = err.message;
  }
}

function begin(channel:any) {
  editing.value = channel;
  counted.value = '';
  note.value = '';
  error.value = '';
  requestKey.value = key();
}

async function save() {
  const amount = Number(counted.value);
  const cents = Math.round(amount*100);
  if (!String(counted.value).trim() || !Number.isFinite(amount) || Math.abs(amount*100-cents)>0.00001) {
    error.value = '请输入有效金额，最多两位小数。';
    return;
  }
  busy.value = true;
  error.value = '';
  try {
    await api(url.value,'POST',{channel:editing.value.channel,
      expected_cents:editing.value.receipt_cents-editing.value.refund_cents,
      counted_cents:cents,note:note.value,request_key:requestKey.value});
    await load();
  } catch (err:any) {
    error.value = err.message;
  } finally {
    busy.value = false;
  }
}
watch(day,load,{immediate:true});
</script>

<template>
  <div class="page-heading">
    <div><p class="eyebrow">结算管理</p><h1>每日交班对账</h1><p class="subtitle">按核实日期汇总各支付方式的收款和退款。</p></div>
    <label>交班日期 <input v-model="day" type="date" :max="meta.now.slice(0,10)" :disabled="busy"></label>
    <button class="btn" :disabled="busy" @click="load">刷新</button>
  </div>
  <p v-if="error" class="inline-error" role="alert">{{error}}</p>
  <template v-if="report">
    <section class="panel table-wrap">
      <table><thead><tr><th>支付方式</th><th>已核收款</th><th>已核退款</th><th>账面净额</th><th>交班操作</th></tr></thead>
        <tbody><tr v-for="row in report.channels" :key="row.channel">
          <td>{{row.channel}}</td><td>{{money(row.receipt_cents)}}</td><td>{{money(row.refund_cents)}}</td>
          <td>{{money(row.receipt_cents-row.refund_cents)}}</td>
          <td><button v-if="meta.user.role!=='manager'" class="btn small" :disabled="busy" @click="begin(row)">登记实点</button><span v-else>店长查阅</span></td>
        </tr></tbody>
      </table>
      <p v-if="!report.channels.length" class="empty">当日暂无已核资金流水。</p>
    </section>
    <form v-if="editing" class="panel panel-body" style="margin-top:16px" @submit.prevent="save">
      <h2>{{editing.channel}}交班登记</h2>
      <label class="field">实际净额（元）<input v-model="counted" type="number" step="0.01" required></label>
      <label class="field">差额原因<textarea v-model="note" maxlength="500"></textarea></label>
      <button class="btn primary" :disabled="busy">保存交班记录</button>
    </form>
    <section class="panel table-wrap" style="margin-top:16px">
      <div class="panel-header"><h2>交班记录</h2></div>
      <table><thead><tr><th>登记记录</th><th>方式</th><th>当时账面</th><th>实际净额</th><th>差额</th><th>备注</th></tr></thead>
        <tbody><tr v-for="row in report.history" :key="row.id">
          <td>{{datetime(row.created_at)}} · {{row.display_name}}</td><td>{{row.channel}}</td>
          <td>{{money(row.expected_cents)}}</td><td>{{money(row.counted_cents)}}</td>
          <td>{{money(row.counted_cents-row.expected_cents)}}</td><td>{{row.note}}</td>
        </tr></tbody>
      </table>
      <p v-if="!report.history.length" class="empty">当日暂无交班记录。</p>
    </section>
  </template>
</template>
