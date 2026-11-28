const TOKEN = 'ruihe-course-session';
const api = 'https://adc-clinic.onrender.com/demo/api/portal';
const connectionError = '课程服务器暂时无法连接，请稍后重试。';
const sessionError = '登录状态已变化，请刷新。';
const retryDelays = [2000, 5000, 10000, 15000, 24000];
const temporaryStatuses = new Set([502, 503, 504]);

function sendRequest(path, method, data, token, timeout) {
  return new Promise((resolve, reject) => wx.request({
    url: api + path,
    method,
    data,
    timeout,
    header: token ? { Authorization: 'Bearer ' + token } : {},
    success: resolve,
    fail: reject
  }));
}

async function request(path, method = 'GET', data) {
  const token = wx.getStorageSync(TOKEN);
  // Only replay reads, sign-in, and bookings with the original request key.
  const canRetry = method === 'GET' || (method === 'POST' && (
    path === '/login' || (path === '/requests' && !!data?.request_key)
  ));
  const delays = canRetry ? [0, ...retryDelays] : [0];
  const deadline = Date.now() + (canRetry ? 70000 : 60000);
  let errorMessage = connectionError;

  for (const delay of delays) {
    if (Date.now() + delay >= deadline) break;
    if (delay) await new Promise(resolve => setTimeout(resolve, delay));
    if (token !== wx.getStorageSync(TOKEN)) throw new Error(sessionError);

    const remaining = deadline - Date.now();
    if (remaining <= 0) break;
    const timeout = Math.min(remaining, canRetry ? 30000 : 60000);
    let response;
    try {
      response = await sendRequest(path, method, data, token, timeout);
    } catch {
      errorMessage = connectionError;
      continue;
    }
    if (token !== wx.getStorageSync(TOKEN)) throw new Error(sessionError);

    const { statusCode, data: body } = response;
    const detail = typeof body?.detail === 'string' ? body.detail : '';
    if (statusCode >= 200 && statusCode < 300) {
      // The hosting platform can respond with a startup page before the API is ready.
      if (typeof body !== 'string' || !/^\s*</.test(body)) return body;
      errorMessage = connectionError;
      continue;
    }
    if (temporaryStatuses.has(statusCode)) {
      errorMessage = detail || connectionError;
      continue;
    }
    if (statusCode === 401) wx.removeStorageSync(TOKEN);
    throw new Error(detail || '操作未完成，请重试。');
  }

  throw new Error(errorMessage);
}

module.exports = { TOKEN, request };
