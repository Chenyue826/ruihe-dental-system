const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const base=process.env.ADC_TEST_URL||'http://127.0.0.1:8081';
const out=path.resolve(__dirname,'../artifacts/v02/new-features');fs.mkdirSync(out,{recursive:true});
const checks=[],errors=[];let browser;
async function check(name,fn){await fn();checks.push(name);console.log('PASS '+name);}
async function login(name,password='AdcDemo2026!'){
 const c=await browser.newContext({viewport:{width:1440,height:1000},locale:'zh-CN'}),p=await c.newPage();
 p.on('pageerror',e=>errors.push(e.message));p.on('response',r=>{if(r.status()>=500)errors.push(r.status()+' '+r.url());});
 await p.goto(base);await p.locator('#username').fill(name);await p.locator('#password').fill(password);await p.getByRole('button',{name:'登录工作区'}).click();await p.locator('.sidebar').waitFor();return p;
}
async function nav(p,name){await p.locator('.sidebar').getByRole('button',{name,exact:true}).click();await p.waitForTimeout(250);}
async function api(p,url,body){return p.evaluate(async({url,body})=>{const me=await(await fetch('/api/auth/me')).json();const r=await fetch('/api'+url,{method:body?'POST':'GET',headers:{'Content-Type':'application/json','X-CSRF-Token':me.csrf_token},body:body?JSON.stringify({...body,request_key:crypto.randomUUID()}):undefined});return {status:r.status,body:await r.json()};},{url,body});}
async function closed(p){await p.locator('.overlay').waitFor({state:'hidden'});assert.equal(await p.locator('.form-error:visible,.inline-error:visible').count(),0);}
(async()=>{
 browser=await chromium.launch({channel:'msedge',headless:true});
 const front=await login('frontdesk'),admin=await login('admin'),restricted=await login('frontdesk_yuexiu');
 await check('患者历史超过200条可分页检索',async()=>{await nav(front,'患者档案');await front.getByRole('textbox',{name:'检索患者'}).fill('历史患者');await front.locator('.patient-search button').click();await front.getByText('共 215 条 · 第 1 / 11 页',{exact:true}).waitFor();const old=await front.locator('.table-name').first().innerText();await front.getByRole('button',{name:'下一页'}).click();await front.getByText('共 215 条 · 第 2 / 11 页',{exact:true}).waitFor();assert.notEqual(await front.locator('.table-name').first().innerText(),old);});
 await check('收费历史按就诊号与日期筛选',async()=>{await nav(front,'结算收款');await front.getByRole('textbox',{name:'检索结算'}).fill('HISTORY-');await front.locator('.list-filters button').click();await front.getByText('共 215 条 · 第 1 / 11 页',{exact:true}).waitFor();await front.getByRole('button',{name:'下一页'}).click();await front.getByText('共 215 条 · 第 2 / 11 页',{exact:true}).waitFor();await front.getByRole('textbox',{name:'检索结算'}).fill('HISTORY-0000');await front.locator('.list-filters button').click();await front.getByText('共 1 条 · 第 1 / 1 页',{exact:true}).waitFor();await front.screenshot({path:path.join(out,'billing-history.png'),fullPage:true});});
 const doctor=await login('dentist_lin');
 await check('医生检索100条以外的旧就诊',async()=>{await nav(doctor,'诊疗记录');await doctor.getByRole('textbox',{name:'检索诊疗'}).fill('HISTORY-0000');await doctor.locator('.list-filters button').click();await doctor.getByText('共 1 条 · 第 1 / 1 页',{exact:true}).waitFor();await doctor.locator('.patient-identity h2',{hasText:'历史患者0000'}).waitFor();});
 await check('管理员重置会话即时失效且本人必须改密',async()=>{
  const row=admin.locator('tbody tr').filter({hasText:'frontdesk_yuexiu'});await row.getByRole('button',{name:'重置密码'}).click();
  await admin.locator('#field-password').fill('TempE2E2026!');await admin.locator('#field-reason').fill('浏览器验收：本人忘记密码');await admin.getByRole('button',{name:'确认保存'}).click();await closed(admin);
  assert.equal((await api(restricted,'/auth/me')).status,401);await restricted.reload();await restricted.locator('#username').fill('frontdesk_yuexiu');await restricted.locator('#password').fill('TempE2E2026!');await restricted.getByRole('button',{name:'登录工作区'}).click();
  await restricted.getByRole('heading',{name:'首次登录请更换初始密码'}).waitFor();await restricted.locator('#password-form input').nth(1).fill('TeacherLocalChanged2026!');await restricted.getByRole('button',{name:'保存新密码'}).click();await restricted.locator('.overlay').waitFor({state:'hidden'});
  await restricted.locator('#username').fill('frontdesk_yuexiu');await restricted.locator('#password').fill('TeacherLocalChanged2026!');await restricted.getByRole('button',{name:'登录工作区'}).click();await restricted.locator('.sidebar').waitFor();assert.equal(await restricted.locator('#clinic option').count(),1);
 });
 await check('操作日志可检索重置记录',async()=>{await admin.locator('.resource-tabs').getByRole('button',{name:'操作记录'}).click();await admin.getByRole('textbox',{name:'检索操作记录'}).fill('user.password_reset:7');await admin.locator('.list-filters button').click();await admin.getByText('共 1 条 · 第 1 / 1 页',{exact:true}).waitFor();});
 await check('备份计划保存和恢复副本不切换当前库',async()=>{await admin.locator('.resource-tabs').getByRole('button',{name:'业务参数与备份'}).click();const panel=admin.locator('section.panel').filter({hasText:'自动备份计划'});await panel.locator('input[type=number]').nth(0).fill('2');await panel.locator('input[type=number]').nth(1).fill('5');await panel.getByRole('button',{name:'保存备份计划'}).click();await admin.getByRole('status').filter({hasText:'自动备份计划已保存'}).waitFor();await admin.getByRole('button',{name:'生成恢复副本'}).first().click();await admin.locator('.backup-status').filter({hasText:'当前数据库未切换'}).waitFor();assert.equal((await api(admin,'/auth/me')).status,200);await admin.screenshot({path:path.join(out,'backup-policy.png'),fullPage:true});});
 const finance=await login('finance');
 await check('Excel真实下载且文件有效',async()=>{await nav(finance,'经营统计');const wait=finance.waitForEvent('download');await finance.getByRole('button',{name:'导出 Excel'}).click();const file=await wait;await file.saveAs(path.join(out,'quarter.xlsx'));const b=fs.readFileSync(path.join(out,'quarter.xlsx'));assert.equal(b.subarray(0,2).toString(),'PK');assert.ok(b.length>3000);});
 const xu=await login('dentist_xu');
 await check('前台到诊后医生列表在15秒轮询内自动更新',async()=>{await nav(xu,'诊疗记录');const before=await xu.locator('select[aria-label="选择本人就诊"] option').count();const r=await api(front,'/appointments/5/arrive',{});assert.equal(r.status,200);await xu.waitForFunction(n=>document.querySelectorAll('select[aria-label="选择本人就诊"] option').length>n,before,{timeout:22000});});
 await check('新增筛选与备份页面窄屏不溢出',async()=>{for(const p of [front,doctor,admin]){await p.setViewportSize({width:390,height:900});const s=await p.evaluate(()=>({w:innerWidth,s:document.documentElement.scrollWidth}));assert.ok(s.s<=s.w+1,JSON.stringify(s));}});
 await check('新增流程无未捕获脚本异常和5xx',async()=>assert.deepEqual(errors,[]));
 fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({passed:checks.length,checks,errors},null,2));
})().catch(async e=>{console.error(e.stack);if(browser)for(const[i,c]of browser.contexts().entries())for(const p of c.pages())await p.screenshot({path:path.join(out,`failure-${i}.png`),fullPage:true}).catch(()=>{});fs.writeFileSync(path.join(out,'failure.json'),JSON.stringify({checks,errors,error:String(e)},null,2));process.exitCode=1;}).finally(async()=>{if(browser)await browser.close();});
