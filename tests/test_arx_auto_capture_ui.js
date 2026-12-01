const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/calibration.js', 'utf8');
const nodes = {};
const el = id => nodes[id] ||= {textContent:'', value:'left', valueAsNumber:id==='auto-window'?.5:.02,
  checked:false, querySelector:() => el('submit')};
const requests = [];
const ctx = vm.createContext({el, key:null, preparing:false, phase:'idle', automatic:null, busy:false,
  session:{id:'batch',samples:[]}, api:'/api/hardware/calibration/',
  action:async fn=>fn(), request:async (...args)=>requests.push(args), refresh:async()=>{}, message:()=>{}});
vm.runInContext(source.slice(source.indexOf('function update()'), source.indexOf('function report()')), ctx);
vm.runInContext(source.slice(source.indexOf('function renderAutomaticCapture'), source.indexOf("for (const role of ['global'")), ctx);
vm.runInContext(source.slice(source.indexOf("el('auto-capture-start').onclick"), source.indexOf("el('ack-parked').onclick")), ctx);
(async () => {
  vm.runInContext('update()',ctx);
  assert.equal(el('auto-capture-start').disabled,false,'five-second approach needs no held support checkbox');
  await el('auto-capture-start').onclick();
  assert.deepEqual(JSON.parse(JSON.stringify(requests[0])), ['/api/hardware/calibration/auto-start',
    {id:'batch',side:'left',window_s:.5,joint_range_rad:.02}]);
  ctx.automatic={active:true, mode:'auto_capture'}; ctx.phase='drag'; ctx.busy=true;
  vm.runInContext('update()',ctx);
  assert.equal(el('auto-capture-start').disabled,true);
  assert.equal(el('auto-capture-cancel').hidden,false);
  await el('auto-capture-cancel').onclick();
  assert.equal(requests[1][0],'/api/hardware/calibration/auto-cancel');
  for (const [phase,extra,text] of [['countdown',{countdown_s:4.2},'4.2'],['drag',{detection_wait_s:1.5},'1.5'],
       ['drag',{detection_wait_s:0},'首次静止'],['capturing',{},'正在采样'],
       ['held',{auto_capture:{status:'saved',count:3}},'第 3 个样本'],
       ['held',{auto_capture:{status:'failed',error:'no_board'}},'采样失败']]) {
    ctx.testState={mode:'auto_capture',side:'left',active:phase!=='held',phase,...extra};
    vm.runInContext('renderAutomaticCapture(testState)',ctx);
    assert.ok(el('auto-capture-status').textContent.includes(text));
  }
  console.log('Automatic calibration UI: 0.02 rad, click-only start, active cancel, countdown and result states passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
