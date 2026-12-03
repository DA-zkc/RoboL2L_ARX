const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('robol2l_deploy/web/experiment.js','utf8');
const nodes=new Map(),$=id=>{if(!nodes.has(id))nodes.set(id,{});return nodes.get(id);};
const calls=[];let done,fail,dragging=false;
const ctx=vm.createContext({$,experiment:{session_id:'run',status:'error',attempts:0,versions:[],busy:false,
  initialization_retry_supported:true,initialization_retry_available:true},
  replayStateReady:true,handBusy:false,calling:false,state:{capabilities:{busy:false}},
  document:{querySelector:()=>dragging?{}:null},
  request:(route,body)=>{calls.push({route,body});return new Promise((resolve,reject)=>{done=resolve;fail=reject;});},
  refresh:async()=>{},notice:()=>{}
});
vm.runInContext(source.slice(source.indexOf('  let initializationRetrySubmitting'),source.indexOf('  function renderControls()')),ctx);
const render=()=>ctx.renderInitializationRetry(),button=$('exp-retry-initialization'),box=$('exp-initialization-retry');
(async()=>{
  render();assert.equal(box.hidden,false);assert.equal(button.disabled,false);
  for(const status of ['waiting_operator','paused','interrupted','error']){
    ctx.experiment.status=status;render();assert.equal(box.hidden,false);
  }
  for(const status of ['generating','executing','capturing','completed','exhausted','stopped']){
    ctx.experiment.status=status;render();assert.equal(box.hidden,true);
  }
  ctx.experiment.status='error';ctx.experiment.initial={};render();assert.equal(box.hidden,true);
  delete ctx.experiment.initial;ctx.experiment.versions=[{}];render();assert.equal(box.hidden,true);
  ctx.experiment.versions=[];ctx.experiment.active_replay={};render();assert.equal(box.hidden,true);
  delete ctx.experiment.active_replay;
  ctx.experiment.initialization_retry_available=false;
  ctx.experiment.initialization_retry_blocked='initialization_retry_recover_devices_first';
  render();assert.equal(button.disabled,true);assert.match($('exp-initialization-retry-detail').textContent,/设备恢复/);
  ctx.experiment.initialization_retry_available=true;
  for(const key of ['replayStateReady','handBusy','calling']){
    const old=ctx[key];ctx[key]=!old;render();assert.equal(button.disabled,true,key);ctx[key]=old;
  }
  dragging=true;render();assert.equal(button.disabled,true);dragging=false;
  ctx.experiment.busy=true;render();assert.equal(button.disabled,true);ctx.experiment.busy=false;
  delete ctx.experiment.initialization_retry_supported;render();
  assert.equal(button.hidden,true);assert.match($('exp-initialization-retry-detail').textContent,/结束实验/);
  ctx.experiment.initialization_retry_supported=true;render();
  const click=button.onclick,pending=click();render();await click();
  assert.equal(calls.length,1);assert.equal(button.disabled,true);
  assert.equal(calls[0].route,'experiment/retry-initialization');
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0].body)),{session_id:'run',confirmed:true,expected_retries:0});
  ctx.experiment.initialization_retry_count=1;done({accepted:true});await pending;
  render();const again=button.onclick();assert.equal(calls[1].body.expected_retries,1);
  fail(Error('unknown response'));await again;
  assert.equal(calls.length,2,'no automatic retry after an unknown response');
  ctx.experiment.initial={};ctx.experiment.status='generating';render();assert.equal(box.hidden,true);
  const html=fs.readFileSync('robol2l_deploy/web/index.html','utf8');
  assert(html.includes('id="exp-retry-initialization"'));
  assert(html.includes('重新复位并记录初态'));
  console.log('Initialization retry UI: failed start, recovered device, stale/busy/drag guards, old backend, duplicate click, explicit request and no automatic retry passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
