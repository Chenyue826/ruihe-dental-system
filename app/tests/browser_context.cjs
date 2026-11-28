const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto(process.env.ADC_TEST_URL||'http://127.0.0.1:8081');
  await p.locator('#username').fill('frontdesk');await p.locator('#password').fill('AdcDemo2026!');await p.getByRole('button',{name:'登录工作区'}).click();
  await p.locator('.sidebar').getByRole('button',{name:'患者档案',exact:true}).click();await p.getByRole('textbox',{name:'检索患者'}).fill('P2026-0004');await p.locator('.patient-search button').click();
  await p.locator('.table-name',{hasText:'陆清和'}).click();await p.getByRole('button',{name:'查看结算',exact:true}).click();
  await p.locator('.invoice-info').getByText('陆清和',{exact:true}).waitFor();
  await p.getByRole('textbox',{name:'检索结算'}).fill('HISTORY-0000');await p.locator('.list-filters button').click();
  await p.locator('.invoice-info').getByText('历史患者0000',{exact:true}).waitFor();
  assert.deepEqual(errors,[]);
  await p.screenshot({path:path.resolve(__dirname,'../artifacts/v02/new-features/billing-context.png'),fullPage:true});
  fs.writeFileSync(path.resolve(__dirname,'../artifacts/v02/context-test.json'),JSON.stringify({passed:1,check:'从患者档案进入结算后，检索另一患者可正确切换单据'},null,2));
  console.log('PASS linked history navigation and subsequent billing search');
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
