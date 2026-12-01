// Isolated HTTP/DOM fixture: these tests cannot send commands to hardware.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('robol2l_deploy/web/device-health.js','utf8');
const tick=()=>new Promise(r=>setImmediate(r));
const healthy=()=>({session_id:'s1',busy:false,task_busy:false,faulted:false,robot:{stale:false,native_fault:false,arms:{left:{available:true,mode:'JOINT',holding:true,motors:{j2:{temperature:47,temperature_change_60s:3}}},right:{available:true,mode:'JOINT',holding:true,motors:{}}}},cameras:{global:{available:true}}});
const trajectory=()=>({result_ok:false,error:'sdk_reference_update_failed',diagnostics:{per_arm:{right:{native_reference:{reference_error:{type:'RuckigError',message:'error in step 2',observed_s:123}}}}}});
async function fixture(initial=healthy(),storage=new Map()) {
 const nodes={},node=id=>nodes[id] ||= {id,hidden:false,disabled:false,checked:false,listeners:{},dataset:{},textContent:'',
  setAttribute(){},addEventListener(k,v){this.listeners[k]=v;},append(v){v.parent=this;},prepend(v){v.parent=this;},before(v){v.parent='outside-main';},scrollIntoView(){this.scrolled=true;}};
 let timer,health=structuredClone(initial),feedback=trajectory(),jobs={},coordinator={status:'idle'},posts=[],gets=[],offline=false,loseResponse=false,coordinatorMissing=true,uid=0;
 const ctx=vm.createContext({document:{createElement:t=>node(t==='a'?'alert':'panel'),querySelector:()=>node('main'),querySelectorAll:s=>s==='[data-device-fault-hint]'?[node('hint')]:[],getElementById:id=>node(id),body:node('body')},
  sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
  setInterval:f=>timer=f,setTimeout,clearTimeout,AbortController,Date,crypto:{randomUUID:()=>`request-${++uid}`},
  fetch:async(url,options)=>{
   if(offline)throw Error('offline');
   const path=url.replace('/api/hardware/','');
   let value,status=200;
   if(options.method==='POST') {
    const body=JSON.parse(options.body);posts.push({path,body,headers:options.headers});
    if(path==='recovery/devices') {
     value=jobs[body.request_id]={id:body.request_id,status:'running'};
     if(loseResponse)throw Error('lost response');
    } else if(path==='recovery')value=coordinator={request_id:body.request_id,status:'running'};
    else if(path==='cancel') {health.busy=false;health.task_busy=false;value={};}
   } else {
    gets.push(path);
    if(path==='health')value=structuredClone(health);
    else if(path==='state')value={last_execution:structuredClone(feedback),jobs};
    else if(path==='recovery') {if(coordinatorMissing){status=404;value={error:'not_found'};}else value=coordinator;}
   }
   return {ok:status===200,status,json:async()=>value};
  }});
 vm.runInContext(source,ctx);await tick();
 return {node,el:id=>node('device-health-'+id),poll:()=>timer(),posts,gets,storage,
  setHealth:v=>health=structuredClone(v),setFeedback:v=>feedback=v,setOffline:v=>offline=v,setLost:v=>loseResponse=v,
  setCoordinator:v=>{coordinatorMissing=false;coordinator=v;},
  complete:()=>{jobs[posts.at(-1).body.request_id].status='completed';health=healthy();},
  pending:()=>Object.values(jobs),health:()=>health};
}
(async()=>{
 const normal=await fixture();assert.equal(normal.node('panel').hidden,true,'normal temperatures and warming do not open monitoring');
 assert(!normal.gets.includes('state'));assert(!normal.gets.includes('recovery'),'healthy UI does not depend on launcher');
 const bad=healthy();bad.faulted=true;bad.recovery_requires_inspection=true;
 const f=await fixture(bad);
 assert.equal(f.node('panel').parent,f.node('exp-device-health'),'recovery stays compact in the sidebar');
 assert.equal(f.node('panel').hidden,false);assert.equal(f.node('alert').hidden,false);
 assert.match(f.el('devices').innerHTML,/右臂.*Ruckig/);assert.match(f.el('impact').textContent,/左右松爪/);
 assert.equal(f.el('inspection-row').hidden,false);assert.equal(f.el('support-row').hidden,true);
 assert.equal(f.node('hint').hidden,false);assert.equal(f.el('recover').disabled,false,'software fault recoverable without launcher');
 await f.el('recover').listeners.click();assert.equal(f.posts.length,0,'requires actual inspection confirmation');
 await f.poll();assert.match(f.el('recovery').textContent,/请先勾选/,'missing confirmation message survives polling');
 f.el('inspection').checked=true;await f.el('recover').listeners.click();
 assert.equal(f.posts.length,1);assert.equal(f.posts[0].path,'recovery/devices');
 assert.deepEqual(f.posts[0].body,{request_id:'request-1',inspection_confirmed:true,hardware_supported:false,restore_hold:false});
 assert.equal(f.posts[0].headers['X-Session-Id'],'s1');
 await f.el('recover').listeners.click();assert.equal(f.posts.length,1,'pending work cannot be duplicated');
 f.complete();await f.poll();assert.match(f.el('recovery').textContent,/恢复完成/);assert.equal(f.node('hint').hidden,true);
 assert.equal(f.node('alert').hidden,true);f.el('dismiss').listeners.click();assert.equal(f.node('panel').hidden,true);
 assert(!f.posts.some(p=>/open|execute|reset|prepare/.test(p.path)),'local recovery never opens grippers or resumes/interrupts an experiment');
 const loss=await fixture(bad);loss.setLost(true);loss.el('inspection').checked=true;await loss.el('recover').listeners.click();
 assert.equal(loss.posts.length,1);await loss.poll();assert.equal(loss.posts.length,1,'lost response reconciles original job');assert.equal(loss.storage.size,1);
 loss.complete();await loss.poll();assert.equal(loss.storage.size,0);
 const native=structuredClone(bad);native.robot.native_fault=true;native.robot.arms.right.fault='under_voltage';native.robot.arms.right.holding=false;
 const n=await fixture(native);assert.equal(n.el('recover').disabled,true,'missing maintenance service is not silently bypassed');
 assert.match(n.el('recovery').textContent,/尚未加载/);
 n.setCoordinator({status:'idle'});await n.poll();assert.equal(n.el('recover').disabled,false);
 n.el('inspection').checked=true;await n.el('recover').listeners.click();assert.equal(n.posts.length,0,'native recovery requires physical support confirmation');
 n.el('support').checked=true;await n.el('recover').listeners.click();assert.equal(n.posts[0].path,'recovery');assert.equal(n.posts[0].body.hardware_supported,true);
 const camera=healthy();camera.cameras.global={available:false,error:{message:'camera_disconnected'}};
 const c=await fixture(camera);assert.match(c.el('devices').innerHTML,/相机已断开/);await c.el('recover').listeners.click();assert.equal(c.posts[0].body.restore_hold,false);
 const hot=healthy();hot.robot.thermal_alerts=[{arm:'left',motor:'joint2',temperature:76,level:'critical'}];
 const t=await fixture(hot);assert.equal(t.node('panel').hidden,false);assert.match(t.el('devices').innerHTML,/76°C/);
 const running=structuredClone(bad);running.task_busy=true;const b=await fixture(running);
 assert.equal(b.el('recover').disabled,true);assert.equal(b.el('cancel').hidden,false);await b.el('cancel').listeners.click();assert.equal(b.posts[0].path,'cancel');
 const changed=await fixture(bad);changed.el('inspection').checked=true;changed.setHealth(native);await changed.el('recover').listeners.click();assert.equal(changed.posts.length,0,'recheck prevents changed fault from using an old confirmation');assert.equal(changed.el('support').checked,false);
 const off=await fixture();off.setOffline(true);await off.poll();assert.equal(off.node('panel').hidden,false);assert.equal(off.el('recover').disabled,true);assert.equal(off.node('alert').hidden,false);
 const malicious=structuredClone(camera);malicious.cameras.global.error.message='<img src=x onerror=alert(1)>';
 const x=await fixture(malicious);assert(!x.el('devices').innerHTML.includes('<img'),'errors rendered as text');
 const rejected=await fixture(bad);rejected.el('inspection').checked=true;await rejected.el('recover').listeners.click();
 Object.assign(rejected.pending()[0],{operation:'device_recovery',status:'failed',error:'safety_interlock: invalid_joint_feedback_right',error_details:{details:{reason:'invalid_joint_feedback_right',dispatch:'not_sent'}}});
 await rejected.poll();assert.match(rejected.el('recovery').textContent,/右臂.*未派发保持/);
 assert.equal((rejected.el('recovery').textContent.match(/右臂/g)||[]).length,1,'same reason is shown only once');
 assert.match(rejected.el('raw').textContent,/invalid_joint_feedback_right/);assert.equal(rejected.posts.length,1);
 console.log('Fault recovery UI: quiet normal state, global Ruckig explanation, checked local recovery, maintenance routing, missing service, no replay, changed state, cameras, heat, cancel and offline passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
