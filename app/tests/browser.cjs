// Run against an isolated ADC_DATABASE only. PLAYWRIGHT_MODULE may point to a bundled runtime.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const base = process.env.ADC_TEST_URL || 'http://127.0.0.1:8081';
const out = path.resolve(process.env.ADC_TEST_ARTIFACTS || path.join(__dirname, '../artifacts/browser'));
fs.mkdirSync(out, { recursive: true });
const checks = [], errors = [];
let browser;
async function check(name, task) { await task(); checks.push(name); console.log('PASS ' + name); }
async function ready(p) { await p.locator('h1').waitFor(); await p.waitForTimeout(250); }
async function nav(p, name) { await p.locator('.sidebar').getByRole('button', { name, exact: true }).click(); await ready(p); }
async function login(name) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, locale: 'zh-CN' });
  const p = await context.newPage();
  p.on('pageerror', e => errors.push(name + ': ' + e.message));
  p.on('response', r => { if (r.status() >= 500) errors.push(name + ': HTTP '+r.status()+' '+r.url()); });
  await p.goto(base); await p.locator('#username').fill(name); await p.locator('#password').fill('AdcDemo2026!');
  await p.getByRole('button', {name:'登录工作区'}).click(); await p.locator('.sidebar').waitFor(); await ready(p);
  return p;
}
async function snap(p, name) { await p.screenshot({path:path.join(out,name+'.png'),fullPage:true}); }
async function noError(p) { assert.equal(await p.locator('.inline-error:visible,.form-error:visible').count(),0,await p.locator('body').innerText()); }
async function fit(p) { const size=await p.evaluate(()=>({w:innerWidth,s:document.documentElement.scrollWidth}));assert.ok(size.s<=size.w+1,JSON.stringify(size)); }
async function closed(p) { await p.locator('.overlay').waitFor({state:'hidden'});await p.waitForTimeout(150);await noError(p); }

(async()=>{
  browser=await chromium.launch({channel:'msedge',headless:true,args:base.includes('adc-http.test')?['--no-proxy-server','--host-resolver-rules=MAP adc-http.test 127.0.0.1']:[]});
  const front=await login('frontdesk');
  if(base.includes('adc-http.test'))await check('普通 HTTP 主机名可登录和产生提交编号',async()=>{assert.equal(await front.evaluate(()=>isSecureContext),false);});
  await check('前台工作台与真实登录',async()=>{await noError(front);await snap(front,'01-workbench');assert.equal(await front.locator('.sidebar').getByRole('button',{name:'诊疗记录',exact:true}).count(),0);});
  for (const [label,file] of [['预约排班','02-appointments'],['患者档案','03-patients'],['结算收款','05-billing'],['诊所资源','06-resources']]) {
    await check('前台页面 '+label,async()=>{await nav(front,label);await noError(front);await snap(front,file);await fit(front);});
  }
  await nav(front,'患者档案');
  const patientName='浏览器联调患者';
  await check('患者建档保存到服务器',async()=>{
    await front.getByRole('button',{name:'患者建档',exact:true}).click();
    const f=front.locator('#patient-form');
    await f.locator('#patient-name').fill(patientName);await f.locator('input[type=date]').fill('1995-03-12');
    await f.locator('input[type=tel]').nth(0).fill('13900001234');
    await f.locator('.field').filter({has:front.locator('label',{hasText:'账单地址'})}).locator('input').fill('广州市课程测试地址');
    await f.locator('.field').filter({has:front.locator('label',{hasText:'紧急联系人'})}).locator('input').fill('测试家属');
    await f.locator('input[type=tel]').nth(1).fill('13900004321');await f.locator('input[type=checkbox]').check();
    await front.getByRole('button',{name:'保存患者资料',exact:true}).click();await closed(front);
    await front.locator('.patient-identity h2',{hasText:patientName}).waitFor();
  });
  const front2=await login('frontdesk');
  await check('第二个独立浏览器会话看到同一份新档案',async()=>{await nav(front2,'患者档案');await front2.getByRole('textbox',{name:'检索患者'}).fill(patientName);await front2.locator('.patient-search').getByRole('button',{name:'查找'}).click();await front2.locator('.table-name',{hasText:patientName}).waitFor();});
  await check('为新患者预约并显示在日历中',async()=>{
    await front.getByRole('button',{name:'为此患者预约'}).click();
    const now=await front.evaluate(async()=> (await (await fetch('/api/bootstrap')).json()).now);
    const tomorrow=new Date(now.slice(0,10)+'T12:00:00Z');tomorrow.setUTCDate(tomorrow.getUTCDate()+1);
    const day=tomorrow.toISOString().slice(0,10);
    await front.locator('#appt-date').fill(day);await front.locator('#appt-time').fill('15:00');
    await front.locator('#appt-doctor').selectOption('2');await front.locator('#appt-room').selectOption('3');
    await front.locator('#appt-service').fill('口腔检查');await front.getByRole('button',{name:'确认预约',exact:true}).click();await closed(front);
    await nav(front,'预约排班');await front.locator('#schedule-day').fill(day);await front.locator('.appointment-block',{hasText:patientName}).waitFor();
    await snap(front,'08-new-appointment');await front.reload();await front.locator('.sidebar').waitFor();
    await front.locator('#schedule-day').fill(day);await front.locator('.appointment-block',{hasText:patientName}).waitFor();
  });
  const doctor=await login('dentist_lin');
  let clinicalName;
  await check('医生专属诊疗、草稿保存与确认',async()=>{
    await nav(doctor,'诊疗记录');await doctor.locator('.patient-identity h2').waitFor();clinicalName=await doctor.locator('.patient-identity h2').innerText();
    await doctor.getByRole('textbox',{name:'本次诊疗记录',exact:true}).fill('浏览器联调：已核实过敏情况，本次实际完成超声洁牙与牙面抛光。');
    await doctor.locator('.sidebar').getByRole('button',{name:'患者档案',exact:true}).click();
    assert.equal(await doctor.locator('h1').innerText(),'本次诊疗');
    await doctor.getByRole('button',{name:'保存草稿',exact:true}).click();await doctor.getByRole('status').filter({hasText:'诊疗草稿已保存'}).waitFor();
    await snap(doctor,'04-clinical');
    await doctor.getByRole('button',{name:'确认治疗并提交'}).click();await doctor.getByRole('button',{name:'确认并交前台结算'}).click();await closed(doctor);
    await doctor.getByRole('button',{name:'追加治疗更正'}).waitFor();
    assert.equal(await doctor.locator('.sidebar').getByRole('button',{name:'结算收款',exact:true}).count(),0);
  });
  await check('前台出单、待核收款和足额核验',async()=>{
    await nav(front2,'结算收款');await front2.locator('.invoice-choice',{hasText:clinicalName}).click();
    await front2.getByRole('button',{name:'核对并正式出单'}).click();
    await front2.getByRole('button',{name:'登记 / 核验收款'}).click();
    const form=front2.locator('#payment-form');
    await form.locator('#payment-evidence').fill('BROWSER-PAY-001');
    await form.locator('select').last().selectOption({label:'待核实，暂不计入实收'});
    await front2.locator('button[form=payment-form]').click();await closed(front2);
    await front2.getByRole('button',{name:'办理核验'}).click();await front2.locator('#verify-payment textarea').fill('测试凭据已到账');
    await front2.getByRole('button',{name:'保存核验结果'}).click();await closed(front2);
    await front2.getByText('本次已结清',{exact:true}).waitFor();await snap(front2,'09-paid-invoice');
  });
  const finance=await login('finance');
  await check('财务季度核对与经营报表',async()=>{await nav(finance,'经营统计');await noError(finance);await finance.getByRole('button',{name:'核对本季度来源'}).click();await finance.locator('#quarter-confirm input[type=checkbox]').check();await finance.getByRole('button',{name:'完成本次来源核对'}).click();await closed(finance);await snap(finance,'07-reports');});
  const manager=await login('manager');
  for(const tab of ['治疗项目','医生与资质','出诊安排','诊室','门诊资料'])await check('管理资源 '+tab,async()=>{await manager.locator('.resource-tabs').getByRole('button',{name:tab,exact:true}).click();await manager.waitForTimeout(200);await noError(manager);});
  const admin=await login('admin');
  for(const tab of ['账号与授权','业务参数与备份','操作记录'])await check('系统管理 '+tab,async()=>{await admin.locator('.resource-tabs').getByRole('button',{name:tab,exact:true}).click();await admin.waitForTimeout(200);await noError(admin);});
  await check('管理员从界面创建完整备份',async()=>{await admin.locator('.resource-tabs').getByRole('button',{name:'业务参数与备份'}).click();await admin.getByRole('button',{name:'备份当前数据库'}).click();await admin.getByRole('status').filter({hasText:'数据库备份已完成'}).waitFor();await noError(admin);assert.ok(await admin.locator('a[href^="/api/backups/"]').count()>0);});
  await check('各核心页面在笔记本和窄屏中可用',async()=>{
    for(const width of [1366,1024,390])for(const [p,label] of [[front2,'当日工作'],[front2,'预约排班'],[front2,'患者档案'],[front2,'结算收款'],[doctor,'诊疗记录'],[finance,'经营统计'],[admin,'诊所资源']]){
      await p.setViewportSize({width,height:900});await nav(p,label);await fit(p);await noError(p);
    }
    await snap(front2,'10-mobile-billing');
  });
  await check('全部页面无未捕获脚本异常或服务器错误',async()=>assert.deepEqual(errors,[]));
  fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({base,passed:checks.length,checks,errors},null,2));
  console.log(JSON.stringify({passed:checks.length,errors}));
})().catch(async e=>{
  console.error(e.stack);if(browser)for(const [i,c] of browser.contexts().entries())for(const [j,p] of c.pages().entries())await snap(p,`failure-${i}-${j}`).catch(()=>{});
  fs.writeFileSync(path.join(out,'failure.json'),JSON.stringify({checks,errors,error:String(e)},null,2));process.exitCode=1;
}).finally(async()=>{if(browser)await browser.close();});
