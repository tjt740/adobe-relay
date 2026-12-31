const {chromium} = require('playwright')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
;(async()=>{
  const browser = await chromium.launch({channel:'chrome',headless:true})
  try {
    const ctx = await browser.newContext({locale:'en-US'})
    const site = 'https://mount.test'
    const requests = []
    await ctx.route('**/*', route=>{
      const u=new URL(route.request().url())
      if(u.origin!==site)return route.abort()
      const p=u.pathname
      requests.push(p)
      if(p==='/')return route.fulfill({body:'<html>Original home</html>',contentType:'text/html'})
      if(p.startsWith('/ai/api/')) {
        const ok=p==='/ai/api/status'
        const data= ok ? {setup:true,system_name:'New API',version:'fixture',server_address:site+'/ai',register_enabled:false,password_login_enabled:true,quota_per_unit:500000} : {}
        return route.fulfill({json:{success:ok,data}})
      }
      if(!p.startsWith('/ai/'))return route.fulfill({status:404,body:'outside'})
      const types={'.js':'application/javascript','.html':'text/html','.css':'text/css','.png':'image/png','.svg':'image/svg+xml','.ico':'image/x-icon','.woff2':'font/woff2'}
      let file=path.join('dist',p.slice(4))
      if(!fs.existsSync(file)||!fs.statSync(file).isFile()) file='dist/index.html'
      return route.fulfill({path:file,contentType:types[path.extname(file)]||'application/octet-stream'})
    })
    const page=await ctx.newPage()
    page.on('pageerror',e=>console.log('Browser error',e.message.slice(0,140)))
    await page.goto(site+'/')
    await page.evaluate(()=>{
      localStorage.setItem('auth_token','unchanged')
      localStorage.setItem('user','untouched')
      localStorage.setItem('status','primary')
      sessionStorage.setItem('tab','first')
    })
    await page.goto(site+'/ai/')
    await page.locator('a[href^="/ai/sign-in"]').first().waitFor({state:'attached',timeout:18000})
    await page.locator('a[href^="/ai/sign-in"]:visible').first().click({timeout:7000})
    await page.locator('input[type="password"]').waitFor({timeout:12000})
    await page.reload()
    await page.locator('input[type="password"]').waitFor({timeout:12000})
    await page.locator('input[type="password"]').fill('fixture-password')
    await page.locator('form input:not([type="password"]):not([type="hidden"])').first().fill('fixture-user')
    await page.locator('input[type="password"]').press('Enter')
    await page.waitForRequest(()=>false,{timeout:750}).catch(()=>{})
    assert.ok(requests.includes('/ai/api/status')&&requests.includes('/ai/api/user/login'),requests)
    assert.equal(await page.evaluate(()=>localStorage.getItem('auth_token')),null)
    await page.evaluate(()=>{localStorage.clear();sessionStorage.clear()})
    await page.goto(site+'/')
    assert.deepEqual(await page.evaluate(()=>[localStorage.auth_token,localStorage.user,localStorage.status,sessionStorage.tab]),['unchanged','untouched','primary','first'])
    assert.deepEqual(requests.filter(p=>p!=='/'&&!p.startsWith('/ai/')&&p!=='/favicon.ico'),[])
    console.log('PASS mounted links, direct navigation, API login path, status and original browser state')
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
