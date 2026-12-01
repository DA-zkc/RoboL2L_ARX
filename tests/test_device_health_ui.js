const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const nodes={}, node=id=>nodes[id] ||= {listeners:{},dataset:{},hidden:false,checked:false,
  setAttribute(){},addEventListener(k,v){this.listeners[k]=v;}};
let timer, requests=[], fail=false;
let health={session_id:'session1',busy:false,robot:{stale:false,native_fault:false,
  arms:{left:{mode:'JOINT',holding:true,motors:{joint2:{temperature:72,current_A:5,temperature_change_60s:2}}},
        right:{mode:'IDLE',holding:false,motors:{}}}},cameras:{right_wrist:{available:false,phase:'unavailable',error:{message:'camera_disconnected'}}}};
let recovery={status:'idle'};
const ctx=vm.createContext({document:{createElement:()=>node('panel'),getElementById:node,body:{prepend(){}}},
  setInterval(fn){timer=fn;},setTimeout,clearTimeout,AbortController,Date,crypto:{randomUUID:()=>String(requests.length)},
  fetch:async(url,options)=>{requests.push([url,options]);if(fail)throw Error('offline');
    if(options.method==='POST'&&url.endsWith('/recovery'))recovery={status:'needs_support',step:'support_required',requires_support:true,requires_inspection:true};
    return {ok:true,json:async()=>url.endsWith('/health')?health:url.endsWith('/cancel')?{}:recovery};}
});
const tick=()=>new Promise(r=>setImmediate(r));
const el=id=>node('device-health-'+id);
(async()=>{
  vm.runInContext(fs.readFileSync('robol2l_deploy/web/device-health.js','utf8'),ctx);await tick();
  assert.equal(el('details').open,true);
  assert.match(el('summary').textContent,/72.0°C.*温度上升/);
  assert.match(el('warning').textContent,/未处于位置保持/);
  assert.match(el('devices').innerHTML,/相机已断开/);
  await el('recover').listeners.click();await tick();
  assert.equal(el('confirmations').hidden,false);
  assert.equal(el('support-row').hidden,false);assert.equal(el('inspection-row').hidden,false);
  const count=requests.filter(([,o])=>o.method==='POST').length;
  await el('confirm').listeners.click();
  assert.equal(requests.filter(([,o])=>o.method==='POST').length,count,'no unchecked maintenance');
  el('support').checked=true;el('inspection').checked=true;await el('confirm').listeners.click();await tick();
  const last=requests.filter(([,o])=>o.method==='POST').at(-1)[1];
  assert.equal(JSON.parse(last.body).hardware_supported,true);assert.equal(last.headers['X-Session-Id'],'session1');
  health={...health,busy:true,active_operation:{name:'get_observation',device:'right_wrist',started_s:Date.now()/1000-3}};
  await timer();assert.equal(el('recover').disabled,true);assert.equal(el('cancel').disabled,false);
  await el('cancel').listeners.click();await tick();assert(requests.some(([u])=>u.endsWith('/cancel')));
  fail=true;await timer();assert.match(el('summary').textContent,/状态未知/);assert.equal(el('recover').disabled,true);
  assert(requests.every(([,o])=>o.signal),'all requests have a deadline');
  console.log('Device health UI: native modes, temperature trend, missing camera, checked maintenance, cancel, and offline state passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
