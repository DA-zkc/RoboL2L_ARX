const fs = require('fs');
const vm = require('vm');
const assert = require('assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/experiment.js', 'utf8');
function el(tag, cls, text) {
  return {tag, cls, text, dataset:{}, children:[], append(...items){this.children.push(...items);},
    replaceChildren(...items){this.children=items;}};
}
const nodes = Object.fromEntries(['exp-budget', 'exp-budget-note'].map(k=>[k,el('div')]));
const ctx = vm.createContext({el, $:id=>nodes[id], workflowReset:()=>false,
  experiment:{session_id:'fixture', attempts:0, maximum_attempts:8, versions:[{
    version:'v00', status:'awaiting_program', counted:false, programs:[
      {program_id:'c001',source:'result = 1/0',counted:false,feedback:{ok:false}},
      {program_id:'c002',source:'result = 2',counted:false,feedback:{ok:true}}
    ]}]}, feedbackBody:(_, feedback)=>el('pre','',JSON.stringify(feedback)),
  RECORDS:[['pre_a','PRE-A'],['pre_b','PRE-B'],['post','POST']]});
vm.runInContext(source.slice(source.indexOf('  const VERDICTS'), source.indexOf('  const RECORDS')),ctx);
vm.runInContext(source.slice(source.indexOf('  function programHistory('), source.indexOf('  const FIELDS')),ctx);
ctx.renderBudget();
assert.equal(nodes['exp-budget'].children.length,8);
assert.match(nodes['exp-budget-note'].textContent,/已用 0 \/ 8 次 · 2 份程序/);
assert.equal(ctx.verdict(ctx.experiment.versions[0]),'repairing');
const history=ctx.programHistory(ctx.experiment.versions[0]);
assert.equal(history.children.filter(n=>n.tag==='details').length,2);
assert.match(JSON.stringify(history),/c001/);
assert.match(JSON.stringify(history),/c002/);
assert.match(JSON.stringify(history),/1\/0/);
ctx.experiment.attempts=1;
ctx.experiment.versions[0].counted=true;
ctx.renderBudget();
assert.match(nodes['exp-budget-note'].textContent,/已用 1 \/ 8 次/);
assert(source.includes('version.programs) versionBox.append(programHistory(version))'));
assert(source.includes('Reset & replay ${entry.program_id}'));
console.log('Motion attempts UI: exact budget, multiple programs, history and replay identity passed');
