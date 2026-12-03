const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('robol2l_deploy/web/experiment.js','utf8');
const nodes=new Map(),requests=[];
const $=id=>{if(!nodes.has(id))nodes.set(id,{});return nodes.get(id);};
let done,clock=0,tick,cleared=0;
const context=vm.createContext({$,apiTestBusy:false,
  Date:{now:()=>clock},setInterval:fn=>{tick=fn;return 1;},clearInterval:()=>{cleared++;},
  settings:{api_test_supported:true,api_test_mode:'cli_smoke_v1',api_test_timeout_s:30,profile_id:'saved',profiles:{saved:{name:'Saved',model:'model-A'}}},
  draft:{id:'unsaved'},request:(route,body)=>{requests.push({route,body});return new Promise(resolve=>{done=resolve;});}});
vm.runInContext(source.slice(source.indexOf("  $('exp-test-api').onclick"),source.indexOf('  function renderSettings()')),context);
(async()=>{
 const click=$('exp-test-api').onclick;
 const pending=click();assert.equal(context.apiTestBusy,true);assert.equal($('exp-test-api').disabled,true);
 assert.match($('exp-api-test-result').textContent,/最多等待 30 秒/);
 clock=5000;tick();assert.match($('exp-api-test-result').textContent,/5 s/);
 await click();assert.equal(requests.length,1);assert.equal(requests[0].route,'experiment/test-api');
 assert.equal(requests[0].body.profile_id,'saved','test saved default, never silently save a draft');
 done({ok:true,code:'ok',profile_name:'Saved',model:'model-A',elapsed_ms:120});await pending;
 assert.match($('exp-api-test-result').textContent,/Passed.*Saved.*model-A/);
 assert.match($('exp-api-test-result').textContent,/官方 CLI 已正常返回/);
 assert.equal(cleared,1);
 assert.equal(context.apiTestBusy,false);assert.equal($('exp-test-api').disabled,false);
 context.settings.api_test_supported=false;await click();assert.equal(requests.length,1);
 const html=fs.readFileSync('robol2l_deploy/web/index.html','utf8');
 assert(html.includes('href="#exp-settings">API 测试'));
 assert(html.includes('id="exp-api-test-result" role="status" aria-live="polite"'));
 console.log('API probe UI: saved profile, progress/result, duplicate prevention, old-backend guard and direct entry passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
