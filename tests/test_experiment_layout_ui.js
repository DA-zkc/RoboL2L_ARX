// Validate the reference flow renderer with this project's event IDs.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/experiment.js', 'utf8');
const node = tag => ({tag,attrs:{},children:[],setAttribute(k,v){this.attrs[k]=v;},append(...v){this.children.push(...v);},replaceChildren(...v){this.children=v;}});
const flow = node('div');
const ctx = vm.createContext({NS:'http://www.w3.org/2000/svg',document:{createElementNS:(_,tag)=>node(tag)},$:()=>flow});
vm.runInContext(source.slice(source.indexOf('  const NODES ='), source.indexOf('  /* Status →'))+'\nbuildFlow();',ctx);
assert.equal(flow.children.length,1);
assert.equal(flow.children[0].attrs.viewBox,'0 0 360 590');
const stages=vm.runInContext('FLOW_STAGES',ctx);
assert(stages.findIndex(x=>x.nodes.includes('RETURN')) < stages.findIndex(x=>x.nodes.includes('SNAP')));
assert(stages.some(x=>x.nodes.includes('RUN')) && stages.some(x=>x.nodes.includes('POST')));
const html=fs.readFileSync('robol2l_deploy/web/index.html','utf8');
const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
assert.equal(new Set(ids).size,ids.length,'DOM IDs must remain unique after moving controls');
for(const id of ['exp-settings','exp-records-card','exp-prompt-card','exp-skills-card','exp-initial-card','exp-fixed-initial']){
 const tag=html.match(new RegExp('<details\\b[^>]*\\bid="'+id+'"[^>]*>'))?.[0];
 assert(tag,id+' must remain an accessible disclosure');
 assert(!/\bopen\b/.test(tag),id+' must be collapsed by default');
}
for(const id of ['exp-start-card','exp-reset-card','exp-versions-card'])
 assert(html.match(new RegExp('<article\\b[^>]*\\bid="'+id+'"')),id+' must stay expanded');
console.log('Experiment layout: flow event compatibility, first return/capture order, unique IDs and disclosure defaults passed');

// The workspace highlight must refer to a card in the middle column, even
// during execution or after a failed run is explicitly ended.
const cardIds = ['exp-start-card', 'exp-summary-card', 'exp-reset-card', 'exp-manual-positioning',
  'exp-current-card', 'exp-initial-card', 'exp-prompt-card', 'exp-settings'];
const cards = new Map(cardIds.map(id => [id, {
  id, hidden: false, dataset: {}, attrs: {}, active: false,
  classList: {toggle(_, active) {cards.get(id).active = active;}},
  setAttribute(k, v) {this.attrs[k] = v;}, removeAttribute(k) {delete this.attrs[k];}
}]));
const highlight = vm.createContext({
  experiment: {}, summaryTerminal: record => ['completed', 'exhausted', 'stopped'].includes(record.status),
  $: id => id === 'exp-editor' ? {querySelectorAll: () => [...cards.values()]} : cards.get(id)
});
const cardStart = source.indexOf('  function renderCurrentCard()');
vm.runInContext(source.slice(cardStart, source.indexOf('  function render() {', cardStart)), highlight);
function checkHighlight(experiment, expected) {
  highlight.experiment = experiment;
  highlight.renderCurrentCard();
  assert.deepEqual([...cards.values()].filter(c => c.active).map(c => c.id), [expected]);
  assert.equal(cards.get(expected).attrs['aria-current'], 'step');
  assert([...cards.values()].filter(c => !c.active).every(c => !c.attrs['aria-current']));
}
for (const [status, expected] of Object.entries({
  idle: 'exp-start-card', capturing: 'exp-initial-card', observing: 'exp-prompt-card', generating: 'exp-prompt-card',
  returning: 'exp-reset-card', waiting_reset: 'exp-reset-card', paused: 'exp-reset-card',
  interrupted: 'exp-reset-card', waiting_operator: 'exp-reset-card', error: 'exp-reset-card',
  executing: 'exp-current-card', feedback: 'exp-current-card', reviewing: 'exp-current-card', finalizing: 'exp-current-card',
  completed: 'exp-summary-card', exhausted: 'exp-summary-card', stopped: 'exp-summary-card'
})) checkHighlight({status}, expected);
checkHighlight({status: 'error', error_category: 'model_configuration'}, 'exp-settings');
checkHighlight({status: 'stopped', error_category: 'model_configuration'}, 'exp-summary-card');
for (const status of ['completed', 'exhausted', 'stopped']) {
  checkHighlight({status, operator_summary: '', operator_summary_updated_s: 123}, 'exp-start-card');
}
checkHighlight({status: 'generating', operator_summary_updated_s: 123}, 'exp-prompt-card');
checkHighlight({status: 'completed', operator_summary_updated_s: 123, active_replay: {status: 'returning'}}, 'exp-reset-card');
checkHighlight({status: 'completed', active_replay: {status: 'returning'}}, 'exp-reset-card');
checkHighlight({status: 'completed', active_replay: {status: 'executing'}}, 'exp-current-card');
cards.get('exp-manual-positioning').dataset.positioningActive = 'true';
checkHighlight({status: 'completed', operator_summary_updated_s: 123}, 'exp-manual-positioning');
console.log('Workspace highlight: live stages, terminal summary, replay and manual positioning passed');
