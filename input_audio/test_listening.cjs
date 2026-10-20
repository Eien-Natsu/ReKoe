/* Static-file browser checks; no server, remote upload or training job. */
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');

(async()=>{
  const folder=path.resolve(process.argv[2]);
  const output=path.join(folder,'browser-check');fs.mkdirSync(output,{recursive:true});
  const report=JSON.parse(fs.readFileSync(path.join(folder,'report.json'),'utf8'));
  const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM});
  const errors=[];
  for(const [name,viewport] of [['desktop',{width:1365,height:900}],['mobile',{width:390,height:844}]]){
    const context=await browser.newContext({viewport,acceptDownloads:true});
    const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
    await page.goto(pathToFileURL(path.join(folder,'index.html')).href);
    assert.equal(await page.title(),'ReKoe 输入筛选对照');
    assert.equal(await page.locator('section').count(),report.recordings.length);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    assert.equal(await page.locator('canvas').first().evaluate(c=>{
      const a=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
      return a.some((v,i)=>i%4===3&&v>0);
    }),true);
    const players=page.locator('section').first().locator('audio');
    for(let i=0;i<await players.count();i++){
      await players.nth(i).evaluate(a=>a.load());
      await page.waitForFunction(i=>{
        const a=document.querySelector('section').querySelectorAll('audio')[i];
        return a.readyState>=2&&Number.isFinite(a.duration)&&a.duration>0;
      },i);
    }
    const first=page.locator('.rating').first();
    await first.locator('[data-field=speech]').selectOption('完整');
    await first.locator('[data-field=breath]').selectOption('少量残留');
    await first.locator('[data-field=notes]').fill('Browser fixture only');
    await page.reload();
    assert.equal(await first.locator('[data-field=speech]').inputValue(),'完整');
    const downloadEvent=page.waitForEvent('download');
    await page.getByRole('button',{name:'下载评分'}).click();
    const download=await downloadEvent;const receipt=path.join(output,name+'-ratings.json');await download.saveAs(receipt);
    const ratings=JSON.parse(fs.readFileSync(receipt,'utf8'));
    assert.equal(ratings.manifest_sha256,report.manifest_sha256);
    assert.equal(Object.values(ratings.ratings)[0].notes,'Browser fixture only');
    await page.evaluate(()=>localStorage.clear());await page.reload();
    await page.screenshot({path:path.join(output,name+'.png'),fullPage:false});
    await context.close();
  }
  assert.deepEqual(errors,[]);
  await browser.close();
  fs.writeFileSync(path.join(output,'report.json'),JSON.stringify({checks:['static_file_loading','audio_decoding','waveform_nonblank','mobile_no_page_overflow','rating_persistence','rating_export'],errors},null,2));
  console.log('Desktop/mobile static listening checks passed');
})().catch(e=>{console.error(e);process.exit(1)});
