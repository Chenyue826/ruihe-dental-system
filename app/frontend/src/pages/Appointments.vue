<script setup lang="ts">
import { ref,computed,onMounted,watch } from 'vue';
import { api,key,toast,stateLabel,stateColor,datetime } from '../api';
import Icon from '../Icon.vue';
import {useRefresh} from '../useRefresh';
import Modal from '../Modal.vue';
import AppointmentForm from '../AppointmentForm.vue';
const props=defineProps<{clinic:number;meta:any;context?:any}>();
const emit=defineEmits<{go:[id:string,payload?:any]}>();
const today=props.meta.now.slice(0,10);
const day=ref(today),view=ref(props.meta.user.role==='front'?'rooms':'day'),items=ref<any[]>([]),schedules=ref<any[]>([]),blocks=ref<any[]>([]),slot=ref<any>(null),loading=ref(true),error=ref(''),booking=ref(false),original=ref<any>(null),detail=ref<any>(null),event=ref(''),reason=ref(''),initiator=ref('PATIENT'),busy=ref(false),dialogError=ref(''),eventKey=ref(key());
let loadSequence=0;
const doctors=computed(()=>props.meta.dentists.filter((d:any)=>props.meta.user.role!=='dentist'||d.id===props.meta.user.dentist_id));
const currentItems=computed(()=>items.value.filter(x=>!['CANCELLED','RESCHEDULED','NO_SHOW'].includes(x.status)));
const roomView=computed(()=>view.value==='rooms');
const rooms=computed(()=>(props.meta.chairs||[]).filter((h:any)=>h.clinic_id===props.clinic&&((h.active&&h.room_active)||currentItems.value.some(a=>a.chair_id===h.id))));
const columns=computed(()=>roomView.value?rooms.value:doctors.value);
const calendarColumns=computed(()=>`62px repeat(${columns.value.length}, minmax(148px, 1fr))`);
const queue=computed(()=>currentItems.value
  .filter(a=>a.status==='CONFIRMED'||a.status==='WAITING')
  .sort((a,b)=>a.starts_at.localeCompare(b.starts_at)));
function appointmentsFor(id:number){
  return currentItems.value.filter(a=>(roomView.value?a.chair_id:a.dentist_id)===id);
}
const minutes=(s:string)=>Number(s.slice(11,13))*60+Number(s.slice(14,16));
const rangeStart=computed(()=>Math.min(480,...schedules.value.map(s=>Math.floor(minutes(s.starts_at)/60)*60),...currentItems.value.map(a=>Math.floor(minutes(a.starts_at)/60)*60)));
const rangeEnd=computed(()=>Math.max(1080,...schedules.value.map(s=>Math.ceil(minutes(s.ends_at)/60)*60),...currentItems.value.map(a=>Math.ceil((minutes(a.ends_at)+(a.cleanup_minutes||0))/60)*60)));
const halfHourHeight=42;
const gridHeight=computed(()=>(rangeEnd.value-rangeStart.value)*halfHourHeight/30);
const slots=computed(()=>Array.from({length:Math.ceil((rangeEnd.value-rangeStart.value)/30)},(_,i)=>rangeStart.value+i*30));
function clock(n:number){return String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');}
const tick=(n:number)=>(n-rangeStart.value)*halfHourHeight/30+'px';
const duration=(row:any)=>minutes(row.ends_at)-minutes(row.starts_at);
function position(row:any){return {top:tick(minutes(row.starts_at)),height:Math.max(1,duration(row)*halfHourHeight/30)+'px'};}
function openDetails(row:any){detail.value=row;dialogError.value='';}
function unavailable(did:number){const open=schedules.value.filter(s=>s.dentist_id===did&&s.active).map(s=>[Math.max(rangeStart.value,minutes(s.starts_at)),Math.min(rangeEnd.value,minutes(s.ends_at))]).sort((a,b)=>a[0]-b[0]);const segments:number[][]=[];let cursor=rangeStart.value;for(const [a,b] of open){if(a>cursor)segments.push([cursor,a]);cursor=Math.max(cursor,b);}if(cursor<rangeEnd.value)segments.push([cursor,rangeEnd.value]);return segments;}
function newAt(id:number,time:number){original.value=null;slot.value=roomView.value?{chair_id:id,operatory_id:rooms.value.find((h:any)=>h.id===id)?.operatory_id,time:clock(time)}:{dentist_id:id,time:clock(time)};booking.value=true;}
function blockedFor(id:number){return blocks.value.filter(b=>b.chair_id===id&&!b.released_at).map(b=>({...b,starts_at:b.starts_at.slice(0,10)<day.value?day.value+' 00:00:00':b.starts_at,ends_at:b.ends_at.slice(0,10)>day.value?day.value+' 23:59:00':b.ends_at}));}
async function load(){const seq=++loadSequence;loading.value=true;error.value='';try{const [a,s,b]=await Promise.all([api('/appointments?clinic_id='+props.clinic+'&day='+day.value),api('/schedules?clinic_id='+props.clinic+'&date_from='+day.value+'&date_to='+day.value),api('/chair-blocks?clinic_id='+props.clinic+'&day='+day.value)]);if(seq!==loadSequence)return;items.value=a;schedules.value=s;blocks.value=b;}catch(e:any){if(seq===loadSequence)error.value=e.message;}finally{if(seq===loadSequence)loading.value=false;}}
function shift(n:number){const d=new Date(day.value+'T12:00:00');d.setDate(d.getDate()+n);day.value=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function selectDay(e:Event){
  const input=e.target as HTMLInputElement;
  if(input.value&&input.validity.valid)day.value=input.value;
  else input.value=day.value;
}
function beginEvent(type:string){event.value=type;reason.value='';initiator.value='PATIENT';dialogError.value='';eventKey.value=key();}
async function eventSubmit(){busy.value=true;dialogError.value='';try{await api('/appointments/'+detail.value.id+'/'+event.value,'POST',{reason:reason.value,initiator:initiator.value,request_key:eventKey.value});toast(event.value==='cancel'?'已取消，原预约与原因已保留。':'爽约核实已记录。');event.value='';detail.value=null;await load();}catch(e:any){dialogError.value=e.message;}finally{busy.value=false;}}
async function arrive(){busy.value=true;dialogError.value='';try{await api('/appointments/'+detail.value.id+'/arrive','POST',{request_key:key()});toast('到诊已保存。');detail.value=null;await load();}catch(e:any){dialogError.value=e.message;}finally{busy.value=false;}}
useRefresh(load,()=>booking.value||!!detail.value||!!event.value||busy.value||loading.value);
watch(day,load);onMounted(load);
</script>
<template>
  <div class="schedule-heading page-heading">
    <h1>预约排班</h1>
    <button v-if="meta.user.role==='front'" class="btn primary" @click="original=null;slot=null;booking=true">
      <Icon name="plus"/>新增预约
    </button>
  </div>
  <div v-if="error" class="inline-error">{{error}}</div>
  <div class="schedule-toolbar">
    <div class="schedule-date">
      <button class="btn icon-only" aria-label="前一天" @click="shift(-1)"><Icon name="back"/></button>
      <label class="sr-only" for="schedule-day">预约日期</label>
      <input id="schedule-day" :value="day" type="date" required @change="selectDay"/>
      <button class="btn icon-only" aria-label="后一天" @click="shift(1)"><Icon name="next"/></button>
      <button class="btn" :disabled="day===today" @click="day=today">今天</button>
    </div>
    <div class="schedule-views segmented" aria-label="排班视图">
      <button :class="{active:view==='day'}" :aria-pressed="view==='day'" @click="view='day'">按医生</button>
      <button :class="{active:roomView}" :aria-pressed="roomView" @click="view='rooms'">按牙椅</button>
      <button :class="{active:view==='list'}" :aria-pressed="view==='list'" @click="view='list'">预约列表</button>
    </div>
    <button class="btn schedule-refresh" :disabled="loading" @click="load">刷新</button>
  </div>

  <div class="schedule-layout">
    <section class="panel schedule-panel" aria-label="排班表">
      <div v-if="loading" class="loading-line">正在读取排班…</div>
      <div v-else-if="error" class="empty">刷新后可查看该日排班。</div>
      <div v-else-if="view!=='list'" class="calendar-scroll" tabindex="0" aria-label="排班时间网格">
        <div v-if="!columns.length" class="empty">{{roomView?'暂无可显示的牙椅':'暂无可显示的医生'}}</div>
        <div v-else class="calendar" :style="{'--half-hour':halfHourHeight+'px',minWidth:(62+148*columns.length)+'px'}">
          <div class="calendar-head" :style="{gridTemplateColumns:calendarColumns}">
            <div>时间</div>
            <div v-for="d in columns" :key="d.id">
              <strong>{{d.name}}</strong>
              <small v-if="roomView">{{d.active&&d.room_active?d.operatory_name:'已停用'}}</small>
              <small v-else-if="!schedules.some(s=>s.dentist_id===d.id&&s.active)">未排班</small>
            </div>
          </div>
          <div class="calendar-body" :style="{gridTemplateColumns:calendarColumns,height:gridHeight+'px'}">
            <div class="time-ruler">
              <span v-for="n in slots" :key="n" :style="{top:tick(n)}">{{clock(n)}}</span>
            </div>
            <div v-for="d in columns" :key="d.id" class="calendar-column">
              <template v-if="meta.user.role==='front'&&(!roomView||(d.active&&d.room_active))">
                <button v-for="n in slots" :key="'slot'+n" class="calendar-slot-button"
                  :style="{top:tick(n),height:halfHourHeight+'px'}"
                  :aria-label="'预约 '+d.name+' '+clock(n)" @click="newAt(d.id,n)">
                  <span>＋ 预约</span>
                </button>
              </template>
              <div v-if="roomView&&(!d.active||!d.room_active)" class="closed-slot chair-unavailable" style="inset:0">牙椅已停用</div>
              <template v-if="roomView">
                <div v-for="b in blockedFor(d.id)" :key="'block'+b.id" class="chair-block" :style="position(b)" :title="'停用：'+b.reason">
                  <Icon name="settings"/> {{b.reason||'设备停用'}}
                </div>
                <div v-for="a in appointmentsFor(d.id).filter(a=>a.cleanup_minutes)" :key="'cleanup'+a.id" class="chair-cleanup"
                  :style="{top:tick(minutes(a.ends_at)),height:(a.cleanup_minutes*halfHourHeight/30)+'px'}">
                  <Icon name="clock"/> 消毒 {{a.cleanup_minutes}} 分钟
                </div>
              </template>
              <div v-for="segment in roomView?[]:unavailable(d.id)" :key="segment[0]" class="closed-slot"
                :style="{top:tick(segment[0]),height:(segment[1]-segment[0])*halfHourHeight/30+'px'}">
                {{segment[1]-segment[0]>=60?'未排班':''}}
              </div>
              <button v-for="a in appointmentsFor(d.id)" :key="a.id" class="appointment-block"
                :class="{'appointment-compact':duration(a)<=35,'appointment-brief':duration(a)<=20}"
                :data-status="a.status" :style="position(a)"
                :aria-label="[a.patient_name,stateLabel(a.status),a.starts_at.slice(11,16),a.ends_at.slice(11,16),roomView?a.dentist_name:a.chair_name,a.chief_complaint].join('，')"
                @click="openDetails(a)">
                <span class="schedule-card-title"><strong>{{a.patient_name}}</strong><span class="schedule-status">{{stateLabel(a.status)}}</span></span>
                <span class="appt-time">{{a.starts_at.slice(11,16)}}–{{a.ends_at.slice(11,16)}}</span>
                <small>{{roomView?a.dentist_name:a.operatory_name+' · '+a.chair_name}}<template v-if="a.chief_complaint"> · {{a.chief_complaint}}</template></small>
              </button>
            </div>
          </div>
        </div>
      </div>
      <div v-else class="table-wrap">
        <table>
          <thead><tr><th>预约时间</th><th>患者</th><th>接诊安排</th><th>就诊意向</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="a in items" :key="a.id">
              <td class="numeric">{{datetime(a.starts_at)}}</td><td>{{a.patient_name}}<small class="queue-meta">{{a.patient_no}}</small></td>
              <td>{{a.dentist_name}}<small class="queue-meta">{{a.operatory_name}} · {{a.chair_name}}</small></td><td>{{a.chief_complaint}}</td>
              <td><span class="pill" :class="stateColor(a.status)">{{stateLabel(a.status)}}</span></td>
              <td><button class="text-btn" @click="openDetails(a)">查看详情</button></td>
            </tr>
            <tr v-if="!items.length"><td colspan="6"><div class="empty">当日暂无预约</div></td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <aside class="panel schedule-queue">
      <div class="schedule-queue-heading">
        <h2>{{day===today?'今日候诊':'候诊队列'}}</h2>
        <span v-if="!loading&&!error" class="schedule-queue-count">{{queue.length}}</span>
      </div>
      <div v-if="loading" class="schedule-queue-empty">正在读取…</div>
      <div v-else-if="error" class="schedule-queue-empty">暂时无法读取候诊</div>
      <div v-else-if="!queue.length" class="schedule-queue-empty">暂无候诊患者</div>
      <div v-else v-for="a in queue" :key="a.id" class="schedule-queue-row">
        <div class="schedule-queue-patient">
          <strong>{{a.patient_name}}</strong>
          <span class="schedule-queue-state" :class="{'queue-waiting':a.status==='WAITING'}">{{stateLabel(a.status)}}</span>
        </div>
        <div class="schedule-queue-info">{{a.starts_at.slice(11,16)}} · {{a.operatory_name}}<template v-if="a.chair_name"> · {{a.chair_name}}</template></div>
        <div class="schedule-queue-detail">
          <span>{{a.chief_complaint}}</span>
          <button class="btn" @click="openDetails(a)">{{meta.user.role==='front'&&a.status==='CONFIRMED'?'办理到诊':'查看预约'}}</button>
        </div>
      </div>
    </aside>
  </div>

<AppointmentForm v-if="booking" :clinic="clinic" :meta="meta" :original="original" :day="day" :slot="slot" @close="booking=false" @saved="booking=false;detail=null;load()"/>
<Modal v-if="detail&&!booking&&!event" title="预约详情" :busy="busy" :error="dialogError" @close="!busy&&(detail=null)"><div class="plain-list"><div class="definition-line"><span>患者</span><span>{{detail.patient_name}} · {{detail.patient_no}}</span></div><div class="definition-line"><span>预约时间</span><span>{{datetime(detail.starts_at)}}—{{detail.ends_at.slice(11,16)}}</span></div><div class="definition-line"><span>接诊安排</span><span>{{detail.dentist_name}} · {{detail.operatory_name}} · {{detail.chair_name}}</span></div><div class="definition-line"><span>就诊意向</span><span>{{detail.chief_complaint}}</span></div><div class="definition-line"><span>当前状态</span><span>{{stateLabel(detail.status)}}</span></div><div v-if="detail.event_reason" class="definition-line"><span>处理原因</span><span>{{detail.event_reason}}</span></div></div><template #footer><template v-if="meta.user.role==='front'&&detail.booking_state==='CONFIRMED'"><button class="btn" :disabled="busy" @click="beginEvent('cancel')">取消预约</button><button class="btn" :disabled="busy" @click="beginEvent('no-show')">核实爽约</button><button class="btn" :disabled="busy" @click="original=detail;slot=null;booking=true">改约</button><button class="btn primary" :disabled="busy" @click="arrive">登记到诊</button></template><button v-else-if="meta.user.role==='dentist'&&detail.visit_id" class="btn primary" @click="emit('go','clinical',{visitId:detail.visit_id})">进入诊疗</button><button v-else class="btn" @click="detail=null">关闭</button></template></Modal>
<Modal v-if="event" :title="event==='cancel'?'取消预约':'核实爽约'" :busy="busy" :error="dialogError" @close="!busy&&(event='')"><form id="appointment-event" @submit.prevent="eventSubmit"><div class="field" v-if="event==='cancel'"><label>取消发起方</label><select v-model="initiator"><option value="PATIENT">患者</option><option value="CLINIC">门诊</option></select></div><div class="field"><label>核实情况与原因</label><textarea v-model="reason" required maxlength="500" placeholder="如患者明确取消、已电话核实未到诊等"></textarea></div></form><template #footer><button class="btn" :disabled="busy" @click="event=''">返回</button><button class="btn primary" form="appointment-event" :disabled="busy">确认并保留记录</button></template></Modal>
</template>
