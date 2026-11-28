const { request, TOKEN } = require('../../utils/portal');
const projects = ['常规检查演示', '洁牙预约演示', '复诊预约演示'];
const states = { PENDING: '待前台确认', CONFIRMED: '前台已确认', CANCELLED: '已撤回', DECLINED: '未受理' };
const day = offset => new Date(Date.now() + (8 + offset * 24) * 3600000).toISOString().slice(0, 10);
const newKey = () => Date.now() + '-' + Math.random().toString(36).slice(2);

Page({
  data: {
    username: '', password: '', showPassword: false, patient: null, clinics: [], clinicNames: [],
    clinicIndex: 0, start: '', end: '', date: '', slots: [], slotIndex: -1,
    projects, project: 0, requests: [], loading: false, busy: false, error: ''
  },
  onLoad() {
    this.setData({ start: day(0), end: day(14), date: day(1) });
    this.requestKey = newKey();
  },
  onShow() {
    if (wx.getStorageSync(TOKEN)) return this.refresh();
    this.setData({ patient: null, requests: [], slots: [], slotIndex: -1, password: '', error: '' });
  },
  username(e) { this.setData({ username: e.detail.value }); },
  password(e) { this.setData({ password: e.detail.value }); },
  togglePassword() { this.setData({ showPassword: !this.data.showPassword }); },
  fillDemo() { this.setData({ username: 'demo', password: '123456', error: '' }); },
  async login() {
    if (this.data.busy) return;
    this.setData({ busy: true, error: '' });
    try {
      const response = await request('/login', 'POST', {
        username: this.data.username.trim().toLowerCase(), password: this.data.password
      });
      wx.setStorageSync(TOKEN, response.token);
      await this.refresh();
    } catch (error) {
      this.setData({ error: error.message });
    } finally {
      this.setData({ password: '', showPassword: false, busy: false });
    }
  },
  async refresh() {
    if (!wx.getStorageSync(TOKEN)) return;
    this.setData({ error: '' });
    try {
      const [me, requests] = await Promise.all([request('/me'), request('/requests')]);
      const clinicIndex = Math.min(this.data.clinicIndex, Math.max(me.clinics.length - 1, 0));
      this.setData({
        patient: me.patient, clinics: me.clinics, clinicIndex,
        clinicNames: me.clinics.map(clinic => clinic.name),
        requests: requests.map(row => ({ ...row, status: states[row.state] || row.state }))
      });
      await this.loadSlots();
    } catch (error) {
      if (!wx.getStorageSync(TOKEN)) this.setData({ patient: null, requests: [], slots: [], slotIndex: -1 });
      this.setData({ error: error.message });
    }
  },
  onPullDownRefresh() {
    return this.refresh().finally(() => wx.stopPullDownRefresh());
  },
  clinic(e) { this.setData({ clinicIndex: Number(e.detail.value) }); return this.loadSlots(); },
  date(e) { this.setData({ date: e.detail.value }); return this.loadSlots(); },
  project(e) { this.requestKey = newKey(); this.setData({ project: Number(e.detail.value) }); },
  chooseSlot(e) {
    this.requestKey = newKey();
    this.setData({ slotIndex: Number(e.currentTarget.dataset.index) });
  },
  async loadSlots() {
    const clinic = this.data.clinics[this.data.clinicIndex];
    if (!clinic) return;
    const sequence = this.slotSequence = (this.slotSequence || 0) + 1;
    this.setData({ loading: true, slots: [], slotIndex: -1, error: '' });
    try {
      const result = await request('/availability?clinic_id=' + clinic.id + '&day=' + this.data.date + '&duration_minutes=30');
      if (this.slotSequence === sequence) {
        this.setData({ slots: result.slots.map(slot => ({ ...slot, time: slot.starts_at.slice(11, 16) })) });
      }
    } catch (error) {
      if (this.slotSequence === sequence) this.setData({ error: error.message });
    } finally {
      if (this.slotSequence === sequence) this.setData({ loading: false });
    }
  },
  async submit() {
    const slot = this.data.slots[this.data.slotIndex];
    const clinic = this.data.clinics[this.data.clinicIndex];
    if (this.data.busy || !slot || !clinic) return;
    this.setData({ busy: true, error: '' });
    try {
      await request('/requests', 'POST', {
        clinic_id: clinic.id, preferred_at: slot.starts_at.replace(' ', 'T'), need: projects[this.data.project],
        dentist_id: slot.dentist_id, chair_id: slot.chair_id, duration_minutes: slot.duration_minutes,
        request_key: this.requestKey
      });
      this.requestKey = newKey();
      await this.refresh();
      wx.showToast({ title: '已提交给演示前台', icon: 'success' });
    } catch (error) {
      this.setData({ error: error.message });
    } finally {
      this.setData({ busy: false });
    }
  },
  cancel(e) {
    const id = Number(e.currentTarget.dataset.id);
    wx.showModal({
      title: '撤回这条演示预约？',
      success: async result => {
        if (!result.confirm || this.data.busy) return;
        this.setData({ busy: true, error: '' });
        try {
          await request('/requests/' + id + '/cancel', 'POST');
          await this.refresh();
        } catch (error) {
          this.setData({ error: error.message });
        } finally {
          this.setData({ busy: false });
        }
      }
    });
  }
});
