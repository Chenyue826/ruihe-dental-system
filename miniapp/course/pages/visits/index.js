const { TOKEN, load } = require('../../utils/overview');

Page({
  data: { filter: 'records', signedIn: false, live: null, liveLoading: false, liveError: '' },
  onShow() {
    if (!wx.getStorageSync(TOKEN)) {
      this.liveSequence = (this.liveSequence || 0) + 1;
      this.setData({ signedIn: false, live: null, liveError: '' });
      return;
    }
    this.setData({ signedIn: true });
    return load(this);
  },
  onPullDownRefresh() { return Promise.resolve(this.onShow()).finally(() => wx.stopPullDownRefresh()); },
  filter(e) { this.setData({ filter: e.currentTarget.dataset.filter }); },
  book() { wx.switchTab({ url: '/pages/booking/index' }); }
});
