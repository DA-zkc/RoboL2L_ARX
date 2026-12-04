const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/experiment.js', 'utf8');
function node() {
  const classes = new Set();
  return {dataset:{}, children:[], attrs:{}, classes,
    classList:{toggle(k,on){on ? classes.add(k) : classes.delete(k);}},
    append(...items){this.children.push(...items);}, replaceChildren(...items){this.children=items;},
    setAttribute(k,v){this.attrs[k]=v;}, removeAttribute(k){delete this.attrs[k];},
    querySelector(){return node();}};
}
const nodes = new Map(), $ = id => {if (!nodes.has(id)) nodes.set(id,node());return nodes.get(id);};
const groups = {}, edges = {}, timers = [];
const ctx = vm.createContext({$, nodeElements:groups, edgeElements:edges, experiment:{},
  summaryTerminal:r=>['completed','exhausted','stopped'].includes(r.status),
  setTimeout:fn=>{timers.push(fn);return timers.length;},
  el:(_tag,_class,text)=>Object.assign(node(),{textContent:text}),
  renderInitial(){},renderTrail(){},renderControls(){},renderFixedInitial(){},renderMachineStatus(){},
  renderCurrentCard(){},sizeWorkspace(){},errorText_:v=>v.message, jumpTo:null
});
function include(start,end){vm.runInContext(source.slice(source.indexOf(start),source.indexOf(end)),ctx);}
include('  const PROLOGUE', '  const make');
include('  const STAGE', '  /* ------------------------------------------------------------------ readouts */');
include('  const VERDICTS', '  const RECORDS');
include('  function renderVersions()', '  const FIELDS');
const progressStart = source.indexOf('  function modelProgressText()');
vm.runInContext(source.slice(progressStart, source.indexOf('  let fixedReturnJob', progressStart)), ctx);
for (const step of vm.runInContext('FLOW_STAGES',ctx)) groups[step.id]=node();
const original={session_id:'old',status:'completed',maximum_attempts:8,attempts:6,
  operator_summary:'',operator_summary_updated_s:123,reason:'Old completion',error_category:'model_configuration',
  versions:[{version:'v05',status:'finished',outcome:'task_complete'}],
  steps:[{node:'RUN'},{node:'POST'},{node:'END'}]};
for (const status of ['completed','exhausted','stopped']) {
  ctx.experiment=structuredClone({...original,status});
  const before=JSON.stringify(ctx.experiment);
  $('exp-versions').append(node()); // old cards must disappear as well as the count
  vm.runInContext('shown=1',ctx); // even a partly replayed old pipeline must reset
  ctx.render();
  assert.deepEqual(Object.keys(groups).filter(k=>groups[k].classes.has('is-active')),['setup']);
  assert(Object.values(groups).every(g=>!g.classes.has('is-done') && !g.dataset.trail));
  assert.equal($('exp-now').dataset.actor,'idle');
  assert.match($('exp-now-title').textContent,/填写任务/);
  assert.equal($('exp-device').textContent,'未启动 / Idle');
  assert(!$('exp-now-detail').textContent.includes('Old completion'));
  assert.equal($('exp-version-count').textContent,'0');
  assert.equal($('exp-versions').children.length,0);
  assert.equal($('exp-versions-empty').hidden,false);
  assert.equal($('exp-budget').children.length,8);
  assert($('exp-budget').children.every(n=>n.disabled && n.dataset.fill==='empty'));
  assert.equal(JSON.stringify(ctx.experiment),before,'display reset must preserve archived state');
  ctx.render(); // polling must not restore the old display
  assert(groups.setup.classes.has('is-active'));
}
ctx.experiment=structuredClone(original);delete ctx.experiment.operator_summary_updated_s;
vm.runInContext('shown=3',ctx);
assert.equal(ctx.renderFlow().node,'END','unsaved wrap-up remains at the end');
ctx.experiment={...original,status:'executing',active_replay:{status:'executing'}};
assert.equal(ctx.renderFlow().node,'RUN','independent replay keeps its live stage');
ctx.experiment={session_id:'new',status:'generating',steps:[],versions:[]};
assert.equal(ctx.renderFlow().node,'CODE','new experiment must leave the reset view');
ctx.experiment={...original};delete ctx.experiment.operator_summary_updated_s;
vm.runInContext('shown=0;replayTimer=null',ctx);
ctx.renderFlow();assert(timers.length>0);
ctx.experiment.operator_summary_updated_s=123;
timers.shift()();
assert(groups.setup.classes.has('is-active'),'pending animation cannot revive old steps');
ctx.experiment={session_id:'new',status:'generating',steps:[],versions:[],model_progress_supported:true,
 model_progress:{session_id:'new',status:'running',elapsed_s:180,timeout_s:300,quiet_s:150,waiting_unknown:true}};
ctx.render();
assert.match($('exp-now-detail').textContent,/已用 180 秒/);
assert.match($('exp-now-detail').textContent,/无法区分/);
console.log('Wrap-up UI: pipeline, progress, versions, polling, pending animation, replay and archive preservation passed');
