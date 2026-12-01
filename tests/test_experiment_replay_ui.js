// Exercise the real replay controls without a browser or network.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const src = fs.readFileSync(__dirname + '/../robol2l_deploy/web/experiment.js', 'utf8');
const all = [];
function node(tag, cls, text) {
  const n = {tag, className:cls, textContent:text, children:[], dataset:{}, disabled:false,
    append(...children) { for (const c of children) { this.children.push(c); c.parentElement=this; } },
    querySelector(tag) { return this.children.find(c=>c.tag===tag) || this.children.map(c=>c.querySelector?.(tag)).find(Boolean); }};
  all.push(n); return n;
}
let experiment={session_id:'run-a', attempts:1, status:'exhausted', busy:false, replays:[], version_replay_supported:true};
const requests=[];
let release;
const context=vm.createContext({el:node, document:{createElement:tag=>node(tag), createTextNode:text=>node('text','',text),
  querySelectorAll:()=>all.filter(n=>n.dataset.versionReplay)},
  experiment,state:{capabilities:{}},handBusy:false,calling:false,
  replayStateReady:true,replaySubmitting:false,replayVideoChoices:new Map(),
  request:async(path,body)=>{requests.push({path,body});await new Promise(r=>release=r);},
  refresh:async()=>{},notice:()=>{},fold:()=>{},URLSearchParams});
vm.runInContext(src.slice(src.indexOf('  const REPLAY_LABELS'),src.indexOf('  function renderVersions()')),context);
context.entry={version:'v00',status:'finished'};
const row=vm.runInContext('replayControls(entry, experiment)',context);
const button=row.querySelector('button'),checkbox=row.querySelector('input');
const render=()=>vm.runInContext('renderReplayControls()',context);
render();assert.equal(button.disabled,false);assert.equal(checkbox.checked,false);
checkbox.checked=true;checkbox.onchange();
const again=vm.runInContext('replayControls(entry, experiment)',context);
assert.equal(again.querySelector('input').checked,true);
// A later poll replaces the state object without rebuilding unchanged v00.
context.experiment=experiment={...experiment, attempts:8};
(async()=>{
  const click={preventDefault(){},stopPropagation(){}};
  const pending=button.onclick(click);
  assert.equal(button.disabled,true);
  await button.onclick(click);assert.equal(requests.length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(requests[0])),{path:'experiment/replay',body:{session_id:'run-a',version:'v00',confirmed:true,expected_attempt:8,expected_replays:0,record_global:true}});
  release();await pending;render();assert.equal(button.disabled,false);
  context.replayStateReady=false;render();assert.equal(button.disabled,true);
  context.replayStateReady=true;context.state.capabilities.paused=true;render();assert.equal(button.disabled,true);
  context.state.capabilities.paused=false;experiment.busy=true;render();assert.equal(button.disabled,true);
  experiment.busy=false;experiment.version_replay_supported=false;render();assert.equal(button.disabled,true);
  console.log('Replay UI: optional video, preserved selection, exact request, duplicate prevention, stale/paused/busy/old backend states passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
