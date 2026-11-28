<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { api, datetime, money } from '../api';

const props = defineProps<{ clinic: number; meta: any }>();
const report = ref<any>(null);
const error = ref('');
const loading = ref(false);
const followUp = ref<any[]>([]);
const activeFollowUp = ref('');
const followUpLabels: Record<string,string> = {
  overdue: '到期预约未处理',
  unbilled: '治疗确认后未出单',
  pending_payments: '资金记录待核',
};
const clinicName = computed(() => props.meta.clinics.find((clinic: any) => clinic.id === props.clinic)?.name);
const trendMetric = ref<'visits' | 'receipt_cents'>('visits');
const trendMax = computed(() => Math.max(1, ...(report.value?.trend ?? []).map((row: any) => row[trendMetric.value])));

function trendValue(row: any) {
  return trendMetric.value === 'visits' ? row.visits + ' 人次' : money(row.receipt_cents);
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    [report.value, followUp.value] = await Promise.all([
      api('/reports/store?clinic_id=' + props.clinic),
      api('/reports/store/follow-up?clinic_id=' + props.clinic),
    ]);
  } catch (err: any) {
    report.value = null;
    error.value = err.message;
  } finally {
    loading.value = false;
  }
}
onMounted(load);
</script>

<template>
  <div class="page-heading">
    <div><h1>本店经营</h1><p class="subtitle">{{ clinicName }}</p></div>
    <button class="btn" :disabled="loading" @click="load">刷新</button>
  </div>
  <p v-if="error" class="inline-error" role="alert">{{ error }}</p>
  <p v-else-if="!report" class="loading-line">正在读取本店经营数据…</p>
  <div v-else class="store-overview">
  <section class="panel">
    <div class="panel-header"><div><h2>本月至今</h2><p>{{ report.month_start }} 至 {{ datetime(report.as_of) }}</p></div></div>
    <div class="store-metrics">
      <div><span>到诊人次</span><strong>{{ report.visits }} 人次</strong></div>
      <div><span>已出单金额</span><strong>{{ money(report.billed_cents) }}</strong></div>
      <div><span>已核收款</span><strong>{{ money(report.receipt_cents) }}</strong></div>
      <div><span>已核退款</span><strong>{{ money(report.refund_cents) }}</strong></div>
      <div><span>当前未收余额</span><strong>{{ money(report.outstanding_cents) }}</strong></div>
    </div>
    <div class="store-definitions muted">上月同期 {{ report.comparison.visits }} 人次 · 已核收款 {{ money(report.comparison.receipt_cents) }}</div>
    <div class="store-definitions">
      月收款目标
      <strong v-if="report.target_receipt_cents">{{ money(report.target_receipt_cents) }} · 已完成 {{ (100*report.receipt_cents/report.target_receipt_cents).toFixed(1) }}%</strong>
      <span v-else>待总部设置</span>
    </div>
    <details class="store-definitions"><summary>查看统计口径</summary>
    <div class="table-wrap">
      <table>
        <thead><tr><th>指标</th><th>本店</th><th>统计口径</th></tr></thead>
        <tbody>
          <tr><td>到诊人次</td><td>{{ report.visits }} 人次</td><td>按实际到诊时间</td></tr>
          <tr><td>已出单金额</td><td>{{ money(report.billed_cents) }}</td><td>本月首次出单的有效账单，按当前版本金额</td></tr>
          <tr><td>已核收款</td><td>{{ money(report.receipt_cents) }}</td><td>按收款核实时间，含以前月份账单</td></tr>
          <tr><td>已核退款</td><td>{{ money(report.refund_cents) }}</td><td>按退款核实时间</td></tr>
          <tr><td>当前未收余额</td><td>{{ money(report.outstanding_cents) }}</td><td>截至当前，包含以前月份的有效账单</td></tr>
        </tbody>
      </table>
    </div>
    </details>
  </section>
  <section class="panel">
    <div class="panel-header"><div><h2>需要跟进</h2><p>截至 {{ datetime(report.as_of) }}，含以前月份未完成的事项</p></div></div>
    <div class="store-metrics">
      <div><span>到期预约未处理</span><strong>{{ report.follow_up.overdue }} 条</strong><small>由前台核实是否到诊或爽约</small></div>
      <div><span>治疗确认后未出单</span><strong>{{ report.follow_up.unbilled }} 笔</strong><small>由前台核对治疗明细并出单</small></div>
      <div><span>资金记录待核</span><strong>{{ report.follow_up.pending_payments }} 笔</strong><small>由财务核实收款或退款</small></div>
    </div>
    <div class="store-definitions">
      <button v-for="(label, kind) in followUpLabels" :key="kind" class="btn small"
        :aria-pressed="activeFollowUp===kind" @click="activeFollowUp=activeFollowUp===kind?'':kind">{{ label }}</button>
      <div v-if="activeFollowUp" class="table-wrap">
        <table><thead><tr><th>业务编号</th><th>记录时间</th><th>责任岗位与办理方式</th></tr></thead><tbody>
          <tr v-for="row in followUp.filter(item=>item.kind===activeFollowUp)" :key="row.reference">
            <td>{{ row.reference }}</td><td>{{ datetime(row.since) }}</td><td>{{row.kind==='pending_payments'?'财务：在结算流水中核实':row.kind==='unbilled'?'前台：核对治疗并出单':'前台：核实到诊或爽约'}}</td>
          </tr>
        </tbody></table>
        <p v-if="!followUp.some(item=>item.kind===activeFollowUp)" class="muted">当前明细没有此类记录。</p>
        <p v-if="followUp.length===100" class="muted">当前显示最早的 100 条待办。</p>
      </div>
    </div>
  </section>
  <section class="panel">
    <div class="panel-header">
      <div><h2>近 14 天趋势</h2><p>按实际到诊或收款核实日期统计</p></div>
      <div class="segmented" aria-label="趋势指标">
        <button :class="{active:trendMetric==='visits'}" :aria-pressed="trendMetric==='visits'" @click="trendMetric='visits'">到诊</button>
        <button :class="{active:trendMetric==='receipt_cents'}" :aria-pressed="trendMetric==='receipt_cents'" @click="trendMetric='receipt_cents'">收款</button>
      </div>
    </div>
    <div class="store-trend-scroll">
      <ul class="store-trend">
        <li v-for="row in report.trend" :key="row.day">
          <span class="store-trend-value">{{ trendValue(row) }}</span>
          <div class="store-trend-track" aria-hidden="true">
            <div class="store-trend-bar" :style="{height:(100*row[trendMetric]/trendMax)+'%'}"></div>
          </div>
          <time :datetime="row.day">{{ row.day.slice(5) }}</time>
        </li>
      </ul>
    </div>
  </section>
  </div>
</template>

<style scoped>
.store-overview { display: grid; gap: 20px; }
.store-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 12px; padding: 16px 20px; }
.store-metrics > div { display: grid; gap: 5px; padding: 14px; background: #f2f6f3; border-radius: 8px; }
.store-metrics strong { font-size: 22px; font-variant-numeric: tabular-nums; }
.store-metrics small { color: #54685c; }
.store-definitions { margin: 0 20px 16px; }
.store-definitions summary { cursor: pointer; }
.store-trend-scroll { overflow-x: auto; padding: 16px 20px; }
.store-trend { display: grid; grid-template-columns: repeat(14, minmax(68px, 1fr)); min-width: 952px; gap: 6px; list-style: none; padding: 0; margin: 0; text-align: center; }
.store-trend-value { font-size: 11px; white-space: nowrap; }
.store-trend-track { display: flex; align-items: flex-end; justify-content: center; height: 86px; border-bottom: 1px solid #c9d7ce; margin: 5px 0; }
.store-trend-bar { width: 48%; background: #45765c; border-radius: 4px 4px 0 0; }
.store-trend time { font-size: 12px; }
</style>
