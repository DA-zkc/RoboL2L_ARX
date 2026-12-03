// Execute the independent stop/recovery widget with isolated HTTP and DOM fixtures.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/emergency-stop.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));
async function fixture() {
  const nodes = {}, node = id => {
    if (nodes[id]) return nodes[id];
    const element = {disabled:id==='software-stop',hidden:false,dataset:{},children:[],listeners:{},
      classList:{add(){},toggle(){}},getBoundingClientRect(){return {height:86};},style:{setProperty(){}},setAttribute(){},scrollIntoView(){this.scrolled=true;},focus(){},
      addEventListener(type,fn){this.listeners[type]=fn;},
      append(child){if(child.parentElement)child.parentElement.children=child.parentElement.children.filter(c=>c!==child);this.children.push(child);child.parentElement=this;},
      prepend(child){this.append(child);},
      querySelector(sel){if(this.id==='software-stop-viewport'&&sel==='main')return node('main');
        if(sel==='[data-stop-recovery]')return this.id==='observe-panel'?node('control-recovery'):null;return node(this.id+sel);}};
    Object.defineProperty(element,'id',{get:()=>id,set:value=>{id=value;nodes[value]=element;}});
    return nodes[id]=element;
  };
  const panels = [node('control-recovery'), node('experiment-recovery')];
  const f = {requests: [], confirms: 0, fail: false, state: {supported:true,latched:false,session_id:'s'},
    health: {session_id:'s',paused:false,busy:false,task_busy:false,faulted:false}, count:0, active:'observe-panel'};
  const body=node('body');body.children=['header','nav','main'].map(id=>Object.assign(node(id),{tagName:id.toUpperCase()}));
  let created=0;
  const ctx = vm.createContext({AbortController, setTimeout, clearTimeout, crypto:require('node:crypto').webcrypto,
    document: {createElement: () => node('created-'+created++), body, getElementById: node,
      querySelector:()=>node(f.active),querySelectorAll: () => [node('nav-control'),node('nav-experiment')],
      addEventListener(type, fn) { if(type==='keydown') f.keyboard=fn; }},
    window: {confirm() { f.confirms++; return true; }}, setInterval(fn) {f.timer=fn;},
    fetch: async (url, options={}) => {
      f.requests.push([url, options]);
      if(f.fail) throw Error('network lost');
      if(f.holdRead && !options.method) await f.holdRead;
      if(f.holdHealth && url.endsWith('/health')) await f.holdHealth;
      let value;
      if(url.endsWith('/health')) value={...f.health};
      else if(url.endsWith('/pause')) {f.health.paused=false; value={capabilities:{paused:false,motion_enabled:false}};}
      else {
        if(url.endsWith('/manual')) {
          const body=JSON.parse(options.body), row=f.state.manual_override.arms[body.side] ||= {phase:'idle'};
          if(body.action==='guide')Object.assign(row,{phase:'countdown',countdown_s:body.delay_s});
          if(body.action==='hold')row.phase=row.phase==='countdown'?'cancelled':'held';
          return {ok:true,json:async()=>({...f.state,manual_receipt:{accepted:true}})};
        }
        if(options.method==='POST') {
          if(url.endsWith('/release')) {f.state={...f.state,latched:false};f.health.paused=true;}
          else {f.state={...f.state,latched:true,receipt:{request_id:'stop'+(++f.count),targets_accepted:true}};f.health.paused=true;}
        }
        value={...f.state};
      }
      return {ok:true,json:async()=>value};
    }
  });
  vm.runInContext(source,ctx);await tick();
  f.node=node;f.panels=panels;f.posts=()=>f.requests.filter(x=>x[1].method==='POST');
  f.switchPanel=id=>{f.active=id;node('nav-experiment').listeners.click();};
  return f;
}
(async()=>{
  const f=await fixture(), node=f.node;
  assert.equal(node('software-stop').disabled,false);
  assert.equal(node('software-stop-indicator').textContent,'就绪');
  assert.notEqual(node('software-stop-details').open,true);
  assert.equal(node('software-stop-details').parentElement,node('control-recovery'));
  node('software-stop-manual').querySelector('[data-manual-delay]').value='5';
  f.switchPanel('experiment-panel');
  assert.equal(node('software-stop-bar').parentElement,node('exp-machine-heading'));
  await node('software-stop-jump').listeners.click();
  assert.equal(node('software-stop-details').parentElement,node('exp-stop-recovery'));
  assert.equal(node('software-stop-details').scrolled,true);
  assert.equal(node('software-stop-manual').querySelector('[data-manual-delay]').value,'5');
  assert.equal(f.posts().length,0,'navigation to inline details cannot send a control command');
  f.switchPanel('api-panel');
  assert.equal(node('software-stop-bar').parentElement,node('body'));
  assert.equal(node('software-stop-details').parentElement,node('main'));
  f.switchPanel('observe-panel');
  await node('software-stop').listeners.click();
  assert.equal(f.confirms,0,'stop must never confirm');
  assert.equal(node('software-stop-details').open,true);
  assert.equal(f.posts().at(-1)[1].headers['X-Session-Id'],'s');
  assert.match(node('software-stop-status').textContent,/请确认实物已停/);
  assert.equal(node('software-stop-release').hidden,false);
  assert.equal(node('software-stop-resume').hidden,true);
  f.switchPanel('experiment-panel');
  assert.equal(node('software-stop-details').parentElement,node('exp-stop-recovery'));
  await node('software-stop-release').listeners.click();
  assert.equal(f.confirms,1);
  assert.deepEqual(JSON.parse(f.posts().at(-1)[1].body),{confirmed:true,expected_stop_id:'stop1'});
  assert.match(node('software-stop-status').textContent,/仍暂停且运动关闭/);
  await f.timer();
  assert.equal(node('software-stop-indicator').textContent,'已暂停');
  assert.equal(node('software-stop-resume').hidden,false);
  assert.equal(node('software-stop-resume').disabled,false);
  assert.equal(f.posts().length,2,'polling after release must never resume');
  await node('software-stop-resume').listeners.click();
  assert.equal(f.posts().length,3);
  assert.equal(f.posts().at(-1)[0],'/api/hardware/pause');
  assert.deepEqual(JSON.parse(f.posts().at(-1)[1].body),{paused:false});
  assert.equal(f.confirms,1,'explicit enable-controls button needs no duplicate dialog');
  assert.match(node('software-stop-recovery-status').textContent,/实验不会自动继续/);
  assert.equal(node('software-stop-resume').hidden,true);
  assert(!f.posts().some(([url])=>/manual-positioning|experiment|gripper|recovery/.test(url)));

  // A new stop overrides earlier recovery success; Escape remains always available.
  let prevented=false;
  f.keyboard({key:'Escape',repeat:false,preventDefault(){prevented=true;}});await tick();
  assert(prevented);assert.equal(node('software-stop-resume').hidden,true);
  f.fail=true;await node('software-stop').listeners.click();
  assert.match(node('software-stop-status').textContent,/停止未确认/);
  assert.equal(node('software-stop').disabled,false);
  await f.timer();
  assert.equal(node('software-stop-release').disabled,true);
  assert.match(node('software-stop-recovery-status').textContent,/读取失败/);
  f.fail=false;f.state={supported:false,latched:false,session_id:'s'};await f.timer();
  assert.equal(node('software-stop').disabled,true);

  for(const key of ['busy','task_busy','faulted','recovery_requires_inspection']) {
    const b=await fixture(); b.health.paused=true;b.health[key]=true;await b.timer();
    assert.equal(b.node('software-stop-resume').disabled,true,key);
    await b.node('software-stop-resume').listeners.click();assert.equal(b.posts().length,0);
  }
  // Revalidation catches state changes since the displayed button was enabled.
  const changed=await fixture();changed.health.paused=true;await changed.timer();
  changed.state.latched=true;
  await changed.node('software-stop-resume').listeners.click();assert.equal(changed.posts().length,0);
  const session=await fixture();session.health.paused=true;await session.timer();session.state.session_id='new';
  await session.node('software-stop-resume').listeners.click();assert.equal(session.posts().length,0);
  assert.match(session.node('software-stop-recovery-status').textContent,/请刷新页面/);

  // A stop during the resume preflight invalidates it, including duplicate clicks.
  const race=await fixture();race.health.paused=true;await race.timer();
  let unblock;race.holdRead=new Promise(resolve=>unblock=resolve);
  const resume=race.node('software-stop-resume').listeners.click();await tick();
  await race.node('software-stop-resume').listeners.click();
  await race.node('software-stop').listeners.click();unblock();await resume;
  assert.equal(race.posts().length,1);assert.equal(race.posts()[0][0],'/api/hardware/emergency-stop');
  assert.equal(race.node('software-stop-resume').hidden,true);
  // Health monitoring cannot delay or disable the independent stop channel.
  const slow=await fixture();let releaseHealth;
  slow.holdHealth=new Promise(resolve=>releaseHealth=resolve);
  slow.state={...slow.state,latched:true,receipt:{request_id:'external',targets_accepted:true}};
  const poll=slow.timer();await tick();
  assert.equal(slow.node('software-stop').disabled,false);
  assert.equal(slow.node('software-stop-release').hidden,false);
  assert.equal(slow.node('software-stop-indicator').textContent,'已锁定');
  releaseHealth();await poll;
  // Human takeover stays usable while automatic dispatch is stopped or busy.
  const manual=await fixture();manual.state={...manual.state,latched:true,receipt:{request_id:'manual-stop'},
    manual_override:{version:1,arms:{left:{phase:'drag'},right:{phase:'idle'}}}};
  manual.health={...manual.health,paused:true,busy:true,task_busy:true,faulted:true};await manual.timer();
  const panel=manual.node('software-stop-manual');
  assert.equal(panel.hidden,false);
  assert.equal(panel.querySelector('[data-manual-open="left"]').disabled,false);
  assert.equal(panel.querySelector('[data-manual-open="right"]').disabled,false);
  assert.equal(panel.querySelector('[data-manual-hold="left"]').disabled,false);
  assert.equal(manual.node('software-stop-release').disabled,true);
  await panel.querySelector('[data-manual-open="left"]').listeners.click();
  assert.equal(manual.posts().at(-1)[0],'/api/hardware/emergency-stop/manual');
  assert.equal(JSON.parse(manual.posts().at(-1)[1].body).action,'open_gripper');
  assert.equal(manual.state.manual_override.arms.left.phase,'drag');
  assert.equal(manual.state.latched,true);assert.equal(manual.health.paused,true);
  panel.querySelector('[data-manual-delay]').value='5';
  await panel.querySelector('[data-manual-guide="right"]').listeners.click();
  const body=JSON.parse(manual.posts().at(-1)[1].body);
  assert.equal(body.side,'right');assert.equal(body.delay_s,5);assert.equal(body.confirmed,true);
  assert.equal(body.expected_stop_id,'manual-stop');
  await panel.querySelector('[data-manual-hold="right"]').listeners.click();
  assert.equal(manual.state.manual_override.arms.right.phase,'cancelled');
  assert(!manual.posts().some(([url])=>/release|pause|experiment/.test(url)));
  console.log('Stop/recovery UI: explicit release, paused recovery on both panels, no replay, busy/fault/offline guards, session and stop races passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
