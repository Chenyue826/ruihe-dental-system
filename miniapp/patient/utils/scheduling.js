// 本地课程数据的排班计算；实际号源接入后台后必须由服务器再次校验。
const DURATIONS = [60, 30, 45, 60, 60, 60];
const STARTS = ['09:00', '10:00', '14:30', '16:00'];
function minutes(time) {
  if (!/^\d{2}:\d{2}$/.test(time || '')) return NaN;
  const [h, m] = time.split(':').map(Number);
  return h < 24 && m < 60 ? h * 60 + m : NaN;
}
function clock(value) { return String(Math.floor(value / 60)).padStart(2, '0') + ':' + String(value % 60).padStart(2, '0'); }
function overlaps(a, b, c, d) { return a < d && c < b; }
function duration(needIndex) { return DURATIONS[needIndex] || 60; }
function availableSlots(appointments, storeId, date, patientId, needIndex) {
  const doctorId = 'doctor-' + storeId;
  const chairId = 'chair-' + storeId;
  const doctor = storeId === 2 ? '陈医生（演示）' : '李医生（演示）';
  const durationMinutes = duration(needIndex), cleanupMinutes = 15;
  return STARTS.flatMap(time => {
    const start = minutes(time), end = start + durationMinutes;
    if (![[540, 720], [840, 1050]].some(([a, b]) => start >= a && end + cleanupMinutes <= b)) return [];
    const conflict = appointments.some(a => {
      if (a.day !== date || !['PENDING', 'CONFIRMED'].includes(a.state)) return false;
      const from = minutes(a.time);
      // 兼容旧演示预约：旧版本未保存时长和资源编号。
      const until = from + (a.durationMinutes || 60);
      if (!Number.isFinite(from)) return true;
      const sameDoctor = a.doctorId ? a.doctorId === doctorId : Number(a.storeId) === storeId;
      const sameChair = a.chairId ? a.chairId === chairId : Number(a.storeId) === storeId;
      return (a.patientId === patientId || sameDoctor) && overlaps(start, end, from, until)
        || sameChair && overlaps(start, end + cleanupMinutes, from, until + (a.cleanupMinutes ?? 15));
    });
    return conflict ? [] : [{time, endTime: clock(end), doctor, doctorId, chairId, durationMinutes, cleanupMinutes}];
  });
}
module.exports = {availableSlots, minutes, overlaps, duration};
