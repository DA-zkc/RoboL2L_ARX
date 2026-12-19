// All HTTP traffic is intercepted. This fixture never contacts a station.
const {chromium}=require('playwright-core'), fs=require('node:fs/promises'), path=require('node:path'), assert=require('node:assert/strict');
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_BIN});
  try {
    const page=await browser.newPage(), root=path.resolve(__dirname,'../static'), writes=[];
    page.setDefaultTimeout(10000);
    page.on('pageerror',e=>console.error(e));
    let supported=false, draft=null, report={errors:{left:{max_mm:2.5}}};
    await page.route('**/*',async r=>{
      const url=new URL(r.request().url()), k=url.pathname, reply=json=>r.fulfill({json});
      assert.equal(url.origin,'https://fixture.test');
      if(r.request().method()==='POST'){
        const body=r.request().postDataJSON();
        if(k==='/api/hardware/calibration/preview-solve'){
          assert.deepEqual(body,{id:'batch'}); draft='review-id'; report={errors:{left:{max_mm:0.5}}};
        }else{
          assert.equal(k,'/api/hardware/calibration/save-report');
          assert.deepEqual(body,{id:'batch',draft_id:'review-id'}); draft=null;
        }
        writes.push(k);return reply({id:'batch'});
      }
      if(k==='/api/live/state') return reply({online:true,session:'fixture',arms:{},cameras:{},busy:false,stop_latched:false,diagnosis:{stop:{supported:true,latched:false}},calibration:{batch:{id:'batch'}},cal_details:{samples:[],report,draft_id:draft,manual_report_save:supported}});
      if(k.startsWith('/api/')) return reply({});
      if(k==='/panel')return r.fulfill({contentType:'text/html',body:(await fs.readFile(path.join(root,'index.html'),'utf8')).replace('<html lang="en"','<html lang="en" data-station="operator" data-session="fixture"')});
      return r.fulfill({path:path.join(root,k),...(/\.(js|mjs)$/.test(k)?{contentType:'text/javascript'}:{})});
    });
    await page.goto('https://fixture.test/panel#calibration');
    const solve=page.locator('[data-station-action="calibration/solve"]'), save=page.getByRole('button',{name:'Save calibration result',exact:true});
    await page.getByRole('cell',{name:'2.5',exact:true}).waitFor();
    assert.equal(await save.count(),0);
    await solve.click();await page.getByText(/Manual saving is unavailable/).first().waitFor();assert.deepEqual(writes,[]);
    supported=true;await page.reload();await solve.click();
    await page.getByRole('cell',{name:'0.5',exact:true}).waitFor();await save.waitFor();
    assert.deepEqual(writes,['/api/hardware/calibration/preview-solve']);
    await save.click();await save.waitFor({state:'detached'});
    await page.getByText('Saved',{exact:true}).waitFor();
    assert.deepEqual(writes,['/api/hardware/calibration/preview-solve','/api/hardware/calibration/save-report']);
    console.log('Calibration review, manual save and old Runtime guard passed.');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
