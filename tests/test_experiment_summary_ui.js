const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/experiment.js', 'utf8');
const nodes = new Map();
function el(tag, className='', textContent='') {
  return {tag, className, textContent, value:'', dataset:{}, children:[],
    append(...v) {this.children.push(...v);}, replaceChildren(...v) {this.children=v;},
    setAttribute(k,v) {this[k]=v;}, querySelectorAll() {return [];}};
}
const $ = id => { if (!nodes.has(id)) nodes.set(id, el('div')); return nodes.get(id); };
let succeed, fail;
let highlightUpdates = 0;
const calls=[];
const context=vm.createContext({$,el,Map,Date,JSON,
  experiment:{session_id:'one',status:'stopped',operator_summary_supported:true},
  recordRows:[],state:{capabilities:{execution_abort_supported:true}},
  request:(route,body)=>{calls.push({route,body});return new Promise((resolve,reject)=>{succeed=resolve;fail=reject;});},
  errorText_:String,renderRecords(){},render(){highlightUpdates++;},
  referenceFormBusy:false,resetOnlySubmitting:false,resetOnlyRequest:null,handBusy:false,
  showingActiveResetSpeed:false,
  renderRecordCameras(){},renderSkillChoice(){},renderPresets(){},renderResetOnlyControls(){},renderModelControls(){},renderReplayControls(){}
});
vm.runInContext(source.slice(source.indexOf('  const summaryDrafts'),source.indexOf('  function renderResetOnlyControls()')),context);
const form=()=>$('exp-summary-editor').children[0];
const input=f=>f.children[0].children[0], button=f=>f.children[1];
const event={preventDefault(){}};
(async()=>{
  context.renderControls();
  assert.equal($('exp-summary-card').hidden,false);
  assert.equal($('exp-summary-title').textContent,'本次实验总结');
  const first=form();input(first).value='第一次总结';input(first).oninput();
  context.renderControls();assert.equal(form(),first,'poll must preserve focused input');
  const saving=first.onsubmit(event);await first.onsubmit(event);
  assert.equal(calls.length,1);assert.equal(button(first).disabled,true);
  assert.equal(calls[0].route,'experiment/summary');assert.equal(calls[0].body.summary,'第一次总结');
  succeed({operator_summary:'第一次总结',operator_summary_updated_s:1});await saving;
  assert.equal(input(form()).value,'第一次总结');
  assert.equal($('exp-summary-title').textContent,'上次实验总结');
  assert.equal($('exp-summary-title-en').textContent,'Previous experiment summary');
  context.renderControls();
  assert.equal($('exp-summary-title').textContent,'上次实验总结','polling retains saved summary title');
  assert.equal(highlightUpdates,1,'saving current summary updates the workflow immediately');
  input(form()).value='重试文字';input(form()).oninput();
  const failed=form().onsubmit(event);fail(new Error('offline'));await failed;
  assert.equal(input(form()).value,'重试文字');assert.match(form().children[2].textContent,/Save failed/);
  assert.equal(highlightUpdates,1,'failed save must not advance the workflow');
  const historical=context.summaryEditor({session_id:'old',status:'completed'});
  const historicalSave=historical.onsubmit(event);
  succeed({operator_summary:'',operator_summary_updated_s:2});await historicalSave;
  assert.equal(highlightUpdates,1,'saving history must not advance the current workflow');
  context.experiment={session_id:'two',status:'stopped',operator_summary_supported:true};context.renderControls();
  assert.equal(input(form()).value,'');
  assert.equal($('exp-summary-title').textContent,'本次实验总结','next finished experiment has its own summary');
  for (const status of ['returning','capturing','generating','executing']) {
    context.experiment={session_id:'new',status,operator_summary_supported:true};context.renderControls();
    assert.equal($('exp-summary-card').hidden,true,'new experiment hides previous summary: '+status);
  }
  context.experiment={session_id:'one',status:'stopped',operator_summary_supported:true};context.renderControls();
  assert.equal(input(form()).value,'重试文字','draft follows its experiment');
  context.experiment.operator_summary_supported=false;context.renderControls();assert.equal(button(form()).disabled,true);
  context.experiment={session_id:'one',status:'generating',busy:true,operator_summary_supported:true};context.renderControls();
  assert.equal($('exp-summary-card').hidden,true);assert.equal($('exp-end').disabled,false);
  context.experiment.end_requested=true;context.renderControls();assert.equal($('exp-end').disabled,true);
  context.experiment.end_requested=false;context.state.capabilities.execution_abort_supported=false;
  context.renderControls();assert.equal($('exp-end').disabled,true,'unsupported busy backend stays disabled');
  vm.runInContext(source.slice(source.indexOf('  function recordFacts('),source.indexOf('  const RECORD_STATUS')),context);
  vm.runInContext(source.slice(source.indexOf('  function filteredRecords()'),source.indexOf('  function renderRecordBulk()')),context);
  context.recordRows=[{session_id:'one',operator_summary:'右爪 V01 成功',goal:'杯子',tags:['夜间']},
                      {session_id:'two',goal:'苹果',tags:[]}];
  $('exp-records-search').value='右爪 v01';assert.equal(context.filteredRecords().length,1);
  $('exp-records-search').value='夜间';assert.equal(context.filteredRecords()[0].session_id,'one');
  $('exp-records-search').value='two';assert.equal(context.filteredRecords()[0].goal,'苹果');
  $('exp-records-search').value='not here';assert.equal(context.filteredRecords().length,0);
  console.log('Summary UI: terminal entry, stable drafts, session isolation, save/failure, old backend, search and End capability passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
