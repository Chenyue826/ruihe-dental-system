const { TOKEN, request } = require('../../utils/portal');

Page({
  data: { signedIn: false },
  onShow() { this.setData({ signedIn: !!wx.getStorageSync(TOKEN) }); },
  book() { wx.switchTab({ url: '/pages/booking/index' }); },
  async logout() {
    try {
      await request('/logout', 'POST');
    } finally {
      wx.removeStorageSync(TOKEN);
      this.onShow();
    }
  }
});
