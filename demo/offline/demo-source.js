const { repository, day, NEEDS, STATUS, KEY } = require('../../adc-miniprogram/utils/service');

const $ = id => document.getElementById(id);
const fields = Object.fromEntries(['patient', 'store', 'need', 'day', 'time'].map(id => [id, $(id)]));
const booking = $('booking');
const status = $('status');
const entries = $('entries');
const tabs = [...document.querySelectorAll('[data-view]')];
const storageKey = 'ruihe-course-h5:' + KEY;
let memory;
let view = 'appointments';
let slots = [];
const demo = repository({
  get() {
    try {
      return JSON.parse(localStorage.getItem(storageKey)) || memory;
    } catch {
      return memory;
    }
  },
  set(_, value) {
    memory = value;
    try {
      localStorage.setItem(storageKey, JSON.stringify(value));
    } catch {
      // Keep the demo usable in browsers that disallow file storage.
    }
  }
});

function options(element, items, selected) {
  element.replaceChildren(...items.map(([value, label]) => new Option(label, value)));
  if (items.some(([value]) => String(value) === selected)) element.value = selected;
}

function renderSlotInfo() {
  const selected = slots.find(slot => slot.time === fields.time.value);
  $('slot-info').textContent = selected
    ? `${selected.doctor} · 演示牙椅 ${fields.store.value} · 约 ${selected.durationMinutes} 分钟`
    : '当天暂无可用的演示时段，请更换日期或门店。';
  booking.querySelector('[type="submit"]').disabled = !selected;
}

function refreshSlots() {
  slots = demo.slots(Number(fields.store.value), fields.day.value, fields.patient.value, '', fields.need.value);
  options(fields.time, slots.map(slot => [slot.time, `${slot.time}–${slot.endTime}`]), fields.time.value);
  renderSlotInfo();
}

function switchView(next) {
  view = next;
  tabs.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.view === view)));
  renderEntries();
}

function renderEntries() {
  const s = demo.read();
  const items = s[view].filter(item => item.patientId === s.active);
  entries.replaceChildren();
  if (!items.length) {
    const empty = document.createElement('p');
    empty.className = 'muted';
    empty.textContent = view === 'appointments' ? '当前就诊人暂无预约。可在表单中提交一条演示预约。' : '当前就诊人暂无该类演示资料。';
    entries.append(empty);
  }
  for (const item of items) {
    const article = document.createElement('article');
    article.className = 'entry';
    const title = document.createElement('h4');
    const meta = document.createElement('p');
    const detail = document.createElement('p');
    meta.className = 'muted';
    if (view === 'appointments') {
      title.textContent = item.need;
      meta.textContent = `${item.day} ${item.time} · 门店${item.storeId === 1 ? '一' : '二'}`;
      detail.textContent = `${item.doctor} · ${STATUS[item.state]}`;
      if (item.state === 'PENDING') {
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'secondary';
        cancel.textContent = '取消这条演示预约';
        cancel.addEventListener('click', () => {
          try {
            demo.cancel(item.id, '课程演示取消');
            renderEntries();
            refreshSlots();
            status.textContent = '演示预约已取消。';
            status.focus({ preventScroll: true });
          } catch (error) {
            status.textContent = error.message;
          }
        });
        article.append(title, meta, detail, cancel);
      }
    } else if (view === 'records') {
      title.textContent = item.summary;
      meta.textContent = `${item.date} · ${item.doctor}`;
      detail.textContent = item.instructions;
    } else {
      title.textContent = item.title;
      meta.textContent = '示例账单，金额仅用于展示';
      detail.textContent = `应付 ¥${(item.total / 100).toFixed(2)} · 已付 ¥${(item.paid / 100).toFixed(2)}`;
    }
    if (!article.firstChild) article.append(title, meta, detail);
    entries.append(article);
  }
}

function loadForm() {
  const s = demo.read();
  options(fields.patient, s.patients.map(patient => [patient.id, patient.name]), s.active);
  fields.day.min = day(1);
  fields.day.max = day(14);
  fields.day.value = day(1);
  refreshSlots();
  switchView('appointments');
}

options(fields.need, NEEDS.slice(0, -1).map(need => [need, need]));
fields.patient.addEventListener('change', () => {
  demo.active(fields.patient.value);
  renderEntries();
  refreshSlots();
});
for (const name of ['store', 'need', 'day']) fields[name].addEventListener('change', refreshSlots);
fields.time.addEventListener('change', renderSlotInfo);
tabs.forEach(button => button.addEventListener('click', () => switchView(button.dataset.view)));
booking.addEventListener('submit', event => {
  event.preventDefault();
  if (!booking.reportValidity()) return;
  try {
    demo.book({
      patientId: fields.patient.value,
      storeId: Number(fields.store.value),
      day: fields.day.value,
      time: fields.time.value,
      need: fields.need.value,
      requestKey: 'web-demo-' + Date.now() + '-' + Math.random().toString(36).slice(2)
    });
    switchView('appointments');
    refreshSlots();
    status.textContent = '已提交演示预约。可在「我的预约」查看或取消。';
  } catch (error) {
    status.textContent = error.message;
  }
});
$('reset').addEventListener('click', () => {
  if (!window.confirm('重置这个浏览器中的课程演示记录？')) return;
  demo.reset();
  loadForm();
  status.textContent = '已恢复到初始演示数据。';
});

const galleries = {
  entry: [['01-home', '首页'], ['02-login', '患者登录'], ['03-bind', '扫码关联'], ['04-stores', '附近门店']],
  visits: [['05-booking', '预约表单'], ['05b-booking-slots', '可选时段'], ['06-visits', '复诊与预约'], ['07-records', '就诊记录'], ['08-bills', '费用列表'], ['14-bill-detail', '费用明细'], ['12-files', '资料附件']],
  services: [['09-mine', '个人中心'], ['10-family', '家庭就诊人'], ['11-services', '门诊协助'], ['13-messages', '就诊消息']],
  local: [['15-demo-patients', '就诊人管理'], ['16-demo-detail', '预约详情'], ['17-demo-help', '本机协助'], ['18-demo-messages', '本机消息']],
  staff: [['frontdesk-desktop', '前台工作台'], ['schedule-desktop', '按医生查看排班'], ['chair-desktop', '按牙椅查看排班'], ['doctor-desktop', '医生诊疗工作台']]
};
for (const [group, pictures] of Object.entries(galleries)) {
  const gallery = document.querySelector(`[data-gallery="${group}"]`);
  for (const [file, label] of pictures) {
    const figure = document.createElement('figure');
    const link = document.createElement('a');
    const image = document.createElement('img');
    const caption = document.createElement('figcaption');
    link.href = image.src = `界面截图/${file}.png`;
    link.target = '_blank';
    link.rel = 'noopener';
    image.alt = label;
    image.loading = 'lazy';
    caption.textContent = label;
    link.append(image);
    figure.append(link, caption);
    gallery.append(figure);
  }
}
loadForm();
