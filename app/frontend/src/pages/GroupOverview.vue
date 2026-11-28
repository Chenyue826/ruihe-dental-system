<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { api, datetime, key, money } from '../api';

const search=ref('');
const storeFilter=ref('all');
const shown=computed<any[]>(()=> (report.value?.stores||[]).filter((s:any)=>(storeFilter.value==='all'||String(s.id)===storeFilter.value)&&s.name.includes(search.value.trim())));
const totals=computed(()=>shown.value.reduce((a:any,s:any)=>{for(const k of ['visits','receipt_cents','refund_cents','billed_cents','outstanding_cents'])a[k]+=s[k];for(const k of ['overdue','unbilled','pending_payments'])a[k]+=s.follow_up[k];return a;},{visits:0,receipt_cents:0,refund_cents:0,billed_cents:0,outstanding_cents:0,overdue:0,unbilled:0,pending_payments:0}));
const needsTargets=computed(()=>shown.value.filter(s=>!s.target_receipt_cents));
const report = ref<any>(null);
const selected = ref<any>(null);
const detail = ref<any[]>([]);
const error = ref('');
const loading = ref(false);
const targetStore = ref<any>(null);
const targetAmount = ref('');
const targetRequestKey = ref('');
const labels: Record<string,string> = { overdue:'预约待处理', unbilled:'治疗待出单', pending_payments:'资金待核' };

async function load() {
  loading.value = true;
  error.value = '';
  selected.value = null;
  detail.value = [];
  try {
    report.value = await api('/reports/group');
  } catch (err: any) {
    error.value = err.message;
  } finally {
    loading.value = false;
  }
}

function editTarget(store:any) {
  targetStore.value = store;
  targetAmount.value = store.target_receipt_cents==null?'':String(store.target_receipt_cents/100);
  targetRequestKey.value = key();
}

async function saveTarget() {
  const amount = Number(targetAmount.value);
  const cents = Math.round(amount*100);
  if (!Number.isFinite(amount) || cents<=0 || Math.abs(amount*100-cents)>0.00001) {
    error.value = '请输入大于零的目标金额，最多两位小数。';
    return;
  }
  loading.value = true;
  error.value = '';
  try {
    const store = targetStore.value;
    await api('/reports/store/target/'+store.id+'/'+store.month_start,'PUT',
      {receipt_cents:cents,request_key:targetRequestKey.value});
    targetStore.value = null;
    await load();
  } catch (err:any) {
    error.value = err.message;
  } finally {
    loading.value = false;
  }
}

async function openStore(store: any) {
  loading.value = true;
  error.value = '';
  selected.value = null;
  try {
    detail.value = await api('/reports/store/follow-up?clinic_id=' + store.id);
    selected.value = store;
  } catch (err: any) {
    error.value = err.message;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
</script>

<template>
 <div class="page-heading"><div><p class="eyebrow">总部管理 · 连锁牙科门诊</p><h1>集团工作台</h1><p class="subtitle" v-if="report">本月至今 · 数据截至 {{datetime(report.as_of)}}</p></div><button class="btn" :disabled="loading" @click="load">{{loading?'更新中…':'刷新数据'}}</button></div>
 <p v-if="error" class="inline-error" role="alert">{{error}}</p>
 <form class="workbench-toolbar" @submit.prevent="load"><label>统计期间<input value="本月至今" readonly aria-label="统计期间"></label><label>门诊<select v-model="storeFilter"><option value="all">全部门诊</option><option v-for="s in report?.stores||[]" :key="s.id" :value="String(s.id)">{{s.name}}</option></select></label><label>查找门诊<input v-model="search" placeholder="输入门诊名称"></label><button type="button" class="btn" @click="search='';storeFilter='all'">重置筛选</button></form>
 <p v-if="loading&&!report" class="loading-line">正在读取经营数据…</p>
 <template v-if="report">
 <div class="workbench-summary"><span>到诊 <b>{{totals.visits}}</b> 人次</span><span>已核收款 <b>{{money(totals.receipt_cents)}}</b></span><span>当前未收 <b>{{money(totals.outstanding_cents)}}</b></span><span>已核退款 <b>{{money(totals.refund_cents)}}</b></span></div>
 <section class="panel"><div class="panel-header"><div><h2>门诊经营与诊疗结算</h2><p>当前显示 {{shown.length}} 家门诊；收款、退款按核实时间统计</p></div></div><div class="table-wrap"><table class="group-table"><thead><tr><th>门诊</th><th>到诊人次</th><th>诊疗出单金额</th><th>已核收款</th><th>已核退款</th><th>当前未收</th><th>月收款目标</th><th>操作</th></tr></thead><tbody><tr v-for="s in shown" :key="s.id"><td>{{s.name}}</td><td>{{s.visits}}</td><td class="amount">{{money(s.billed_cents)}}</td><td class="amount">{{money(s.receipt_cents)}}</td><td class="amount">{{money(s.refund_cents)}}</td><td class="amount">{{money(s.outstanding_cents)}}</td><td>{{s.target_receipt_cents?money(s.target_receipt_cents):'未设置'}}<small v-if="s.target_receipt_cents" style="display:block">完成 {{(100*s.receipt_cents/s.target_receipt_cents).toFixed(1)}}%</small></td><td><button class="text-btn" :disabled="loading" @click="openStore(s)">查看待办</button><button class="text-btn" :disabled="loading" @click="editTarget(s)">设置目标</button></td></tr><tr v-if="!shown.length"><td colspan="8" class="empty">未找到匹配门诊，请调整或重置筛选。</td></tr></tbody><tfoot v-if="shown.length"><tr><td>合计</td><td>{{totals.visits}}</td><td class="amount">{{money(totals.billed_cents)}}</td><td class="amount">{{money(totals.receipt_cents)}}</td><td class="amount">{{money(totals.refund_cents)}}</td><td class="amount">{{money(totals.outstanding_cents)}}</td><td colspan="2">当前筛选范围</td></tr></tfoot></table></div></section>
 <div class="workbench-bottom"><section class="panel"><div class="panel-header"><h2>待完善事项</h2></div><div v-for="s in needsTargets" :key="s.id" class="attention-row"><span>{{s.name}} · 月收款目标未设置</span><button class="btn small" :disabled="loading" @click="editTarget(s)">设置</button></div><p v-if="!needsTargets.length" class="empty">当前门诊均已设置本月目标。</p></section><section class="panel"><div class="panel-header"><h2>门诊业务待办</h2></div><div class="attention-row"><span>到期预约待核实</span><b>{{totals.overdue}}</b></div><div class="attention-row"><span>已确认治疗待出单</span><b>{{totals.unbilled}}</b></div><div class="attention-row"><span>资金记录待核验</span><b>{{totals.pending_payments}}</b></div></section></div>
 <form v-if="targetStore" class="panel panel-body" style="margin-top:20px" @submit.prevent="saveTarget"><h2>{{targetStore.name}} · {{targetStore.month_start.slice(0,7)}}收款目标</h2><label class="field">目标金额（元）<input v-model="targetAmount" type="number" min="0.01" step="0.01" required></label><div class="row-actions"><button type="button" class="btn" :disabled="loading" @click="targetStore=null">取消</button><button class="btn primary" :disabled="loading">保存目标</button></div></form>
 <section v-if="selected" class="panel" style="margin-top:20px"><div class="panel-header"><div><h2>{{selected.name}} · 待办明细</h2><p>最多显示最早的100条；请由对应岗位处理，管理者不代替业务核验</p></div></div><div class="table-wrap" v-if="detail.length"><table><thead><tr><th>事项</th><th>业务编号</th><th>等待起始时间</th><th>责任岗位</th></tr></thead><tbody><tr v-for="row in detail" :key="row.kind+row.reference"><td>{{labels[row.kind]}}</td><td>{{row.reference}}</td><td>{{datetime(row.since)}}</td><td>{{row.kind==='pending_payments'?'财务':'前台'}}</td></tr></tbody></table></div><p class="empty" v-else>暂无待办。</p></section>
 <p class="data-note">当前未收包含往期有效诊疗账单。目标与本月已核收款比较；出单金额、收款及退款分别统计。</p>
 </template>
</template>
