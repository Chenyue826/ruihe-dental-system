const assert = require('node:assert/strict');
const {availableSlots} = require('../utils/scheduling');
const date = '2026-12-01';
const appointment = {day:date, time:'09:00', durationMinutes:60, cleanupMinutes:15,
  storeId:1, patientId:'p1', doctorId:'doctor-1', chairId:'chair-1', state:'PENDING'};
const times = (rows, store=1, pid='p2') => availableSlots(rows,store,date,pid,0).map(s=>s.time);
assert.ok(!times([appointment]).includes('10:00'), '牙椅清洁未结束，不能紧接排入');
assert.ok(times([{...appointment,durationMinutes:45}]).includes('10:00'), '清洁刚好结束可以接诊');
assert.ok(!times([{...appointment,chairId:'another',durationMinutes:90}]).includes('10:00'), '不同牙椅也不能重复占用医生');
assert.ok(!times([{...appointment,durationMinutes:90}],2,'p1').includes('10:00'), '患者跨店同样不能重叠');
assert.ok(times([appointment],2).includes('09:00'), '不同患者、医生及门店资源可并行');
assert.ok(times([{...appointment,state:'CANCELLED'}]).includes('09:00'), '取消后释放资源');
assert.equal(availableSlots([],1,date,'p1',1)[0].durationMinutes,30);
assert.equal(availableSlots([],1,date,'p1',0)[0].endTime,'10:00');
assert.ok(!times([{...appointment,time:'bad'}]).length, '异常旧资源记录不能产生假空闲');
console.log('PASS: duration overlap, doctor/chair conflict, cleanup boundaries, cross-store patient overlap and cancellation');
