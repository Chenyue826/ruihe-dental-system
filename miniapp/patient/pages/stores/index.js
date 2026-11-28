const {request}=require('../../utils/portal');
const stores = require('../../data/stores');
const { validPoint, listStores } = require('../../utils/geo');
Page({
  data: { storeError:'',storeLoading:false,stores: [], query: '', locating: false, locationState: '', locationError: false, selectedId: null },
  onLoad() { this.catalog=!wx.getStorageSync('adc-portal-session')&&wx.getStorageSync('adc-local-demo')?stores:[];this.location = null; this.setData({ selectedId: wx.getStorageSync('adc-selected-store-id') || null }); this.refresh();if(wx.getStorageSync('adc-portal-session')||!wx.getStorageSync('adc-local-demo'))return this.loadRemote(); },
  async loadRemote(){if(this.data.storeLoading)return;this.setData({storeLoading:true,storeError:''});try{this.catalog=await request('/stores');this.refresh();}catch(e){this.setData({storeError:e.message});}finally{this.setData({storeLoading:false});}},
  refresh() { this.setData({ stores: listStores(this.catalog||[], this.location, this.data.query) }); },
  search(e) { this.setData({ query: e.detail.value }); this.refresh(); },
  locate() {
    if (this.data.locating) return;
    this.setData({ locating: true, locationError: false, locationState: '正在请求定位…' });
    // 只在用户主动操作时取一次坐标；不写本地存储、不上传服务器。
    const run = () => {
      this.setData({ locating: true, locationError: false, locationState: '正在定位…' });
      wx.getLocation({ type: 'gcj02', success: p => {
        if (!validPoint(p)) { this.locationFailed(); return; }
        this.location = { latitude: p.latitude, longitude: p.longitude };
        this.setData({ locationState: '已定位，已按距离排序', locationError: false }); this.refresh();
      }, fail: () => this.locationFailed(), complete: () => this.setData({ locating: false }) });
    };
    if (wx.requirePrivacyAuthorize) wx.requirePrivacyAuthorize({ success: run, fail: () => this.locationFailed() });
    else run();
  },
  locationFailed() {
    this.location = null;
    this.setData({ locating: false, locationError: true, locationState: '定位失败，可手动选店。' });
    this.refresh();
  },
  settings() { wx.openSetting({}); },
  find(e) { return (this.catalog||[]).find(s => s.id === Number(e.currentTarget.dataset.id)); },
  choose(e) {
    const s = this.find(e); if (!s) return;
    wx.setStorageSync('adc-selected-store-id', s.id); wx.setStorageSync('adc-selected-store-name', s.name);
    this.setData({ selectedId: s.id }); wx.showToast({ title: '已选择' + s.name, icon: 'none' });
  },
  navigate(e) {
    const s = this.find(e); if (!validPoint(s)) return;
    wx.openLocation({ latitude: s.latitude, longitude: s.longitude, name: s.name, address: s.address, scale: 16,
      fail: () => wx.showToast({ title: '地图打开失败，请重试', icon: 'none' }) });
  },
  phone(e) { const s = this.find(e); if (s && s.phone) wx.makePhoneCall({ phoneNumber: s.phone }); }
});
