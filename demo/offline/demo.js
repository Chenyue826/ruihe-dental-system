(() => {
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __commonJS = (cb, mod) => function __require() {
    try {
      return mod || (0, cb[__getOwnPropNames(cb)[0]])((mod = { exports: {} }).exports, mod), mod.exports;
    } catch (e) {
      throw mod = 0, e;
    }
  };

  // adc-miniprogram/utils/scheduling.js
  var require_scheduling = __commonJS({
    "adc-miniprogram/utils/scheduling.js"(exports, module) {
      var DURATIONS = [60, 30, 45, 60, 60, 60];
      var STARTS = ["09:00", "10:00", "14:30", "16:00"];
      function minutes(time) {
        if (!/^\d{2}:\d{2}$/.test(time || "")) return NaN;
        const [h, m] = time.split(":").map(Number);
        return h < 24 && m < 60 ? h * 60 + m : NaN;
      }
      function clock(value) {
        return String(Math.floor(value / 60)).padStart(2, "0") + ":" + String(value % 60).padStart(2, "0");
      }
      function overlaps(a, b, c, d) {
        return a < d && c < b;
      }
      function duration(needIndex) {
        return DURATIONS[needIndex] || 60;
      }
      function availableSlots(appointments, storeId, date, patientId, needIndex) {
        const doctorId = "doctor-" + storeId;
        const chairId = "chair-" + storeId;
        const doctor = storeId === 2 ? "\u9648\u533B\u751F\uFF08\u6F14\u793A\uFF09" : "\u674E\u533B\u751F\uFF08\u6F14\u793A\uFF09";
        const durationMinutes = duration(needIndex), cleanupMinutes = 15;
        return STARTS.flatMap((time) => {
          const start = minutes(time), end = start + durationMinutes;
          if (![[540, 720], [840, 1050]].some(([a, b]) => start >= a && end + cleanupMinutes <= b)) return [];
          const conflict = appointments.some((a) => {
            if (a.day !== date || !["PENDING", "CONFIRMED"].includes(a.state)) return false;
            const from = minutes(a.time);
            const until = from + (a.durationMinutes || 60);
            if (!Number.isFinite(from)) return true;
            const sameDoctor = a.doctorId ? a.doctorId === doctorId : Number(a.storeId) === storeId;
            const sameChair = a.chairId ? a.chairId === chairId : Number(a.storeId) === storeId;
            return (a.patientId === patientId || sameDoctor) && overlaps(start, end, from, until) || sameChair && overlaps(start, end + cleanupMinutes, from, until + (a.cleanupMinutes ?? 15));
          });
          return conflict ? [] : [{ time, endTime: clock(end), doctor, doctorId, chairId, durationMinutes, cleanupMinutes }];
        });
      }
      module.exports = { availableSlots, minutes, overlaps, duration };
    }
  });

  // adc-miniprogram/utils/service.js
  var require_service = __commonJS({
    "adc-miniprogram/utils/service.js"(exports, module) {
      var KEY2 = "adc-patient-demo-v2";
      var { availableSlots } = require_scheduling();
      var NEEDS2 = ["\u7259\u9F7F\u4E0D\u9002", "\u68C0\u67E5\u6D01\u7259", "\u513F\u7AE5\u770B\u7259", "\u4FEE\u590D\u54A8\u8BE2", "\u77EB\u6B63\u54A8\u8BE2", "\u4E0D\u786E\u5B9A\uFF0C\u8BF7\u534F\u52A9"];
      var STATUS2 = { PENDING: "\u5F85\u95E8\u5E97\u786E\u8BA4", CANCELLED: "\u5DF2\u53D6\u6D88" };
      function day2(n, now) {
        const d = new Date(now || Date.now());
        d.setDate(d.getDate() + n);
        return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
      }
      function initial(now) {
        return { version: 2, active: "p1", patients: [{ id: "p1", name: "\u6797\u5973\u58EB\uFF08\u6F14\u793A\uFF09", relation: "\u672C\u4EBA" }, { id: "p2", name: "\u5C0F\u6797\uFF08\u6F14\u793A\uFF09", relation: "\u76D1\u62A4\u4EBA\u4EE3\u529E" }], appointments: [], requests: [], messages: [], feedback: [], followups: [{ id: "f1", patientId: "p1", storeId: 1, doctor: "\u674E\u533B\u751F\uFF08\u6F14\u793A\uFF09", due: day2(8, now) }], records: [{ id: "v1", patientId: "p1", storeId: 1, date: day2(-6, now), doctor: "\u674E\u533B\u751F\uFF08\u6F14\u793A\uFF09", summary: "\u53E3\u8154\u68C0\u67E5\u8BB0\u5F55\uFF08\u6F14\u793A\uFF09", instructions: "\u8FD9\u91CC\u5C55\u793A\u533B\u751F\u5DF2\u786E\u8BA4\u5E76\u53D1\u5E03\u7684\u4E2A\u4F53\u5316\u533B\u5631\u3002\u5F53\u524D\u4EC5\u6F14\u793A\u7ED3\u6784\uFF0C\u4E0D\u6784\u6210\u533B\u7597\u5EFA\u8BAE\u3002", published: true }], bills: [{ id: "b1", patientId: "p1", storeId: 1, title: "\u53E3\u8154\u68C0\u67E5\uFF08\u6F14\u793A\u8D26\u5355\uFF09", total: 1e4, paid: 1e4 }] };
      }
      function repository2(storage, clock) {
        const now = clock || (() => Date.now());
        const read = () => {
          const s = storage.get(KEY2);
          return s && s.version === 2 ? JSON.parse(JSON.stringify(s)) : initial(now());
        };
        const write = (s) => storage.set(KEY2, s);
        const uid = (p) => p + now().toString(36) + Math.random().toString(36).slice(2, 9);
        function patient(s, id) {
          if (!s.patients.some((p) => p.id === id)) throw Error("\u8BF7\u9009\u62E9\u6709\u6548\u5C31\u8BCA\u4EBA");
        }
        function slots2(storeId, date, pid, fid, need) {
          const s = read();
          patient(s, pid);
          if (![1, 2].includes(Number(storeId))) return [];
          const f = fid ? s.followups.find((f2) => f2.id === fid && f2.patientId === pid) : null;
          if (fid && !f) throw Error("\u590D\u8BCA\u4EFB\u52A1\u4E0D\u5C5E\u4E8E\u5F53\u524D\u5C31\u8BCA\u4EBA");
          if (f && f.storeId !== Number(storeId)) return [];
          if (date <= day2(0, now()) || date > day2(14, now())) return [];
          return availableSlots(s.appointments, Number(storeId), date, pid, NEEDS2.indexOf(need));
        }
        function notify(s, title, body) {
          s.messages.unshift({ id: uid("m"), patientId: s.active, title, body, read: false });
        }
        return {
          read,
          slots: slots2,
          reset() {
            write(initial(now()));
          },
          active(pid) {
            const s = read();
            patient(s, pid);
            s.active = pid;
            write(s);
          },
          addPatient(name, child) {
            const s = read();
            name = (name || "").trim();
            if (!name || name.length > 30) throw Error("\u8BF7\u8F93\u51651\u201330\u5B57\u7684\u865A\u6784\u59D3\u540D");
            if (s.patients.length >= 10) throw Error("\u6F14\u793A\u6700\u591A\u6DFB\u52A010\u4F4D");
            const p = { id: uid("p"), name: name + "\uFF08\u6F14\u793A\uFF09", relation: child ? "\u76D1\u62A4\u4EBA\u4EE3\u529E" : "\u672C\u4EBA" };
            s.patients.push(p);
            write(s);
            return p;
          },
          book(b) {
            const s = read();
            patient(s, b.patientId);
            if (b.patientId !== s.active) throw Error("\u5C31\u8BCA\u4EBA\u5DF2\u53D8\u5316\uFF0C\u8BF7\u91CD\u65B0\u6838\u5BF9");
            const prior = s.appointments.find((a2) => a2.requestKey === b.requestKey);
            if (prior) return prior;
            if (!b.requestKey || !NEEDS2.includes(b.need)) throw Error("\u9884\u7EA6\u4FE1\u606F\u4E0D\u5B8C\u6574");
            const slot = slots2(b.storeId, b.day, b.patientId, b.followupId, b.need).find((t) => t.time === b.time);
            if (!slot) throw Error("\u8BE5\u6F14\u793A\u65F6\u6BB5\u5DF2\u4E0D\u53EF\u7528\uFF0C\u8BF7\u91CD\u65B0\u9009\u62E9");
            if (b.followupId && s.appointments.some((a2) => a2.followupId === b.followupId && a2.state === "PENDING")) throw Error("\u8BE5\u590D\u8BCA\u4EFB\u52A1\u5DF2\u6709\u9884\u7EA6");
            const a = { ...b, id: uid("a"), storeId: Number(b.storeId), doctor: slot.doctor, doctorId: slot.doctorId, chairId: slot.chairId, durationMinutes: slot.durationMinutes, cleanupMinutes: slot.cleanupMinutes, endTime: slot.endTime, state: "PENDING" };
            s.appointments.unshift(a);
            notify(s, "\u6F14\u793A\u9884\u7EA6\u5DF2\u63D0\u4EA4", "\u4EC5\u4FDD\u5B58\u672C\u673A\uFF0C\u672A\u9001\u8FBE\u95E8\u5E97\uFF0C\u4E0D\u4EE3\u8868\u771F\u5B9E\u9884\u7EA6\u6210\u529F\u3002");
            write(s);
            return a;
          },
          cancel(id, reason) {
            const s = read();
            const a = s.appointments.find((a2) => a2.id === id && a2.patientId === s.active);
            if (!a || a.state !== "PENDING") throw Error("\u5F53\u524D\u9884\u7EA6\u4E0D\u53EF\u53D6\u6D88");
            if (!String(reason || "").trim()) throw Error("\u8BF7\u586B\u5199\u53D6\u6D88\u539F\u56E0");
            a.state = "CANCELLED";
            a.reason = reason;
            notify(s, "\u6F14\u793A\u9884\u7EA6\u5DF2\u53D6\u6D88", "\u53D6\u6D88\u8BB0\u5F55\u4EC5\u5728\u672C\u673A\u751F\u6548\uFF0C\u4E0D\u4EA7\u751F\u9000\u6B3E\u3002");
            write(s);
          },
          request(type, body, aid) {
            const s = read();
            patient(s, s.active);
            body = String(body || "").trim();
            if (body.length < 2 || body.length > 500) throw Error("\u8BF7\u586B\u51992\u2013500\u5B57\u7684\u6F14\u793A\u8BF4\u660E");
            if (aid && !s.appointments.some((a) => a.id === aid && a.patientId === s.active && a.state === "PENDING")) throw Error("\u9884\u7EA6\u4E0D\u53EF\u7533\u8BF7\u53D8\u66F4");
            const r = { id: uid("r"), patientId: s.active, type, body, appointmentId: aid || "", state: "\u4EC5\u4FDD\u5B58\u5728\u672C\u673A\u6F14\u793A" };
            if (type === "feedback") s.feedback.unshift(r);
            else s.requests.unshift(r);
            notify(s, "\u6F14\u793A\u8BB0\u5F55\u5DF2\u4FDD\u5B58", "\u672A\u53D1\u9001\u7ED9\u95E8\u5E97\uFF0C\u771F\u5B9E\u4F7F\u7528\u9700\u63A5\u901A\u5458\u5DE5\u4EFB\u52A1\u3002");
            write(s);
            return r;
          },
          markRead(id) {
            const s = read();
            const m = s.messages.find((m2) => m2.id === id && m2.patientId === s.active);
            if (m) m.read = true;
            write(s);
          }
        };
      }
      var current = () => repository2({ get: (k) => wx.getStorageSync(k), set: (k, v) => wx.setStorageSync(k, v) });
      module.exports = { repository: repository2, current, day: day2, NEEDS: NEEDS2, STATUS: STATUS2, KEY: KEY2 };
    }
  });

  // 课程演示交付/瑞禾口腔课程演示/demo-source.js
  var { repository, day, NEEDS, STATUS, KEY } = require_service();
  var $ = (id) => document.getElementById(id);
  var fields = Object.fromEntries(["patient", "store", "need", "day", "time"].map((id) => [id, $(id)]));
  var booking = $("booking");
  var status = $("status");
  var entries = $("entries");
  var tabs = [...document.querySelectorAll("[data-view]")];
  var storageKey = "ruihe-course-h5:" + KEY;
  var memory;
  var view = "appointments";
  var slots = [];
  var demo = repository({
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
      }
    }
  });
  function options(element, items, selected) {
    element.replaceChildren(...items.map(([value, label]) => new Option(label, value)));
    if (items.some(([value]) => String(value) === selected)) element.value = selected;
  }
  function renderSlotInfo() {
    const selected = slots.find((slot) => slot.time === fields.time.value);
    $("slot-info").textContent = selected ? `${selected.doctor} \xB7 \u6F14\u793A\u7259\u6905 ${fields.store.value} \xB7 \u7EA6 ${selected.durationMinutes} \u5206\u949F` : "\u5F53\u5929\u6682\u65E0\u53EF\u7528\u7684\u6F14\u793A\u65F6\u6BB5\uFF0C\u8BF7\u66F4\u6362\u65E5\u671F\u6216\u95E8\u5E97\u3002";
    booking.querySelector('[type="submit"]').disabled = !selected;
  }
  function refreshSlots() {
    slots = demo.slots(Number(fields.store.value), fields.day.value, fields.patient.value, "", fields.need.value);
    options(fields.time, slots.map((slot) => [slot.time, `${slot.time}\u2013${slot.endTime}`]), fields.time.value);
    renderSlotInfo();
  }
  function switchView(next) {
    view = next;
    tabs.forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.view === view)));
    renderEntries();
  }
  function renderEntries() {
    const s = demo.read();
    const items = s[view].filter((item) => item.patientId === s.active);
    entries.replaceChildren();
    if (!items.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = view === "appointments" ? "\u5F53\u524D\u5C31\u8BCA\u4EBA\u6682\u65E0\u9884\u7EA6\u3002\u53EF\u5728\u8868\u5355\u4E2D\u63D0\u4EA4\u4E00\u6761\u6F14\u793A\u9884\u7EA6\u3002" : "\u5F53\u524D\u5C31\u8BCA\u4EBA\u6682\u65E0\u8BE5\u7C7B\u6F14\u793A\u8D44\u6599\u3002";
      entries.append(empty);
    }
    for (const item of items) {
      const article = document.createElement("article");
      article.className = "entry";
      const title = document.createElement("h4");
      const meta = document.createElement("p");
      const detail = document.createElement("p");
      meta.className = "muted";
      if (view === "appointments") {
        title.textContent = item.need;
        meta.textContent = `${item.day} ${item.time} \xB7 \u95E8\u5E97${item.storeId === 1 ? "\u4E00" : "\u4E8C"}`;
        detail.textContent = `${item.doctor} \xB7 ${STATUS[item.state]}`;
        if (item.state === "PENDING") {
          const cancel = document.createElement("button");
          cancel.type = "button";
          cancel.className = "secondary";
          cancel.textContent = "\u53D6\u6D88\u8FD9\u6761\u6F14\u793A\u9884\u7EA6";
          cancel.addEventListener("click", () => {
            try {
              demo.cancel(item.id, "\u8BFE\u7A0B\u6F14\u793A\u53D6\u6D88");
              renderEntries();
              refreshSlots();
              status.textContent = "\u6F14\u793A\u9884\u7EA6\u5DF2\u53D6\u6D88\u3002";
              status.focus({ preventScroll: true });
            } catch (error) {
              status.textContent = error.message;
            }
          });
          article.append(title, meta, detail, cancel);
        }
      } else if (view === "records") {
        title.textContent = item.summary;
        meta.textContent = `${item.date} \xB7 ${item.doctor}`;
        detail.textContent = item.instructions;
      } else {
        title.textContent = item.title;
        meta.textContent = "\u793A\u4F8B\u8D26\u5355\uFF0C\u91D1\u989D\u4EC5\u7528\u4E8E\u5C55\u793A";
        detail.textContent = `\u5E94\u4ED8 \xA5${(item.total / 100).toFixed(2)} \xB7 \u5DF2\u4ED8 \xA5${(item.paid / 100).toFixed(2)}`;
      }
      if (!article.firstChild) article.append(title, meta, detail);
      entries.append(article);
    }
  }
  function loadForm() {
    const s = demo.read();
    options(fields.patient, s.patients.map((patient) => [patient.id, patient.name]), s.active);
    fields.day.min = day(1);
    fields.day.max = day(14);
    fields.day.value = day(1);
    refreshSlots();
    switchView("appointments");
  }
  options(fields.need, NEEDS.slice(0, -1).map((need) => [need, need]));
  fields.patient.addEventListener("change", () => {
    demo.active(fields.patient.value);
    renderEntries();
    refreshSlots();
  });
  for (const name of ["store", "need", "day"]) fields[name].addEventListener("change", refreshSlots);
  fields.time.addEventListener("change", renderSlotInfo);
  tabs.forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view)));
  booking.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!booking.reportValidity()) return;
    try {
      demo.book({
        patientId: fields.patient.value,
        storeId: Number(fields.store.value),
        day: fields.day.value,
        time: fields.time.value,
        need: fields.need.value,
        requestKey: "web-demo-" + Date.now() + "-" + Math.random().toString(36).slice(2)
      });
      switchView("appointments");
      refreshSlots();
      status.textContent = "\u5DF2\u63D0\u4EA4\u6F14\u793A\u9884\u7EA6\u3002\u53EF\u5728\u300C\u6211\u7684\u9884\u7EA6\u300D\u67E5\u770B\u6216\u53D6\u6D88\u3002";
    } catch (error) {
      status.textContent = error.message;
    }
  });
  $("reset").addEventListener("click", () => {
    if (!window.confirm("\u91CD\u7F6E\u8FD9\u4E2A\u6D4F\u89C8\u5668\u4E2D\u7684\u8BFE\u7A0B\u6F14\u793A\u8BB0\u5F55\uFF1F")) return;
    demo.reset();
    loadForm();
    status.textContent = "\u5DF2\u6062\u590D\u5230\u521D\u59CB\u6F14\u793A\u6570\u636E\u3002";
  });
  var galleries = {
    entry: [["01-home", "\u9996\u9875"], ["02-login", "\u60A3\u8005\u767B\u5F55"], ["03-bind", "\u626B\u7801\u5173\u8054"], ["04-stores", "\u9644\u8FD1\u95E8\u5E97"]],
    visits: [["05-booking", "\u9884\u7EA6\u8868\u5355"], ["05b-booking-slots", "\u53EF\u9009\u65F6\u6BB5"], ["06-visits", "\u590D\u8BCA\u4E0E\u9884\u7EA6"], ["07-records", "\u5C31\u8BCA\u8BB0\u5F55"], ["08-bills", "\u8D39\u7528\u5217\u8868"], ["14-bill-detail", "\u8D39\u7528\u660E\u7EC6"], ["12-files", "\u8D44\u6599\u9644\u4EF6"]],
    services: [["09-mine", "\u4E2A\u4EBA\u4E2D\u5FC3"], ["10-family", "\u5BB6\u5EAD\u5C31\u8BCA\u4EBA"], ["11-services", "\u95E8\u8BCA\u534F\u52A9"], ["13-messages", "\u5C31\u8BCA\u6D88\u606F"]],
    local: [["15-demo-patients", "\u5C31\u8BCA\u4EBA\u7BA1\u7406"], ["16-demo-detail", "\u9884\u7EA6\u8BE6\u60C5"], ["17-demo-help", "\u672C\u673A\u534F\u52A9"], ["18-demo-messages", "\u672C\u673A\u6D88\u606F"]],
    staff: [["frontdesk-desktop", "\u524D\u53F0\u5DE5\u4F5C\u53F0"], ["schedule-desktop", "\u6309\u533B\u751F\u67E5\u770B\u6392\u73ED"], ["chair-desktop", "\u6309\u7259\u6905\u67E5\u770B\u6392\u73ED"], ["doctor-desktop", "\u533B\u751F\u8BCA\u7597\u5DE5\u4F5C\u53F0"]]
  };
  for (const [group, pictures] of Object.entries(galleries)) {
    const gallery = document.querySelector(`[data-gallery="${group}"]`);
    for (const [file, label] of pictures) {
      const figure = document.createElement("figure");
      const link = document.createElement("a");
      const image = document.createElement("img");
      const caption = document.createElement("figcaption");
      link.href = image.src = `\u754C\u9762\u622A\u56FE/${file}.png`;
      link.target = "_blank";
      link.rel = "noopener";
      image.alt = label;
      image.loading = "lazy";
      caption.textContent = label;
      link.append(image);
      figure.append(link, caption);
      gallery.append(figure);
    }
  }
  loadForm();
})();
