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
vm.runInContext(source.slice(source.indexOf('  function appendPlayerRecords('), source.indexOf('  const FIELDS')),ctx);
ctx.renderBudget();
assert.equal(nodes['exp-budget'].children.length,8);
assert.match(nodes['exp-budget-note'].textContent,/已用 0 \/ 8 次 · 2 份程序/);
assert.equal(ctx.verdict(ctx.experiment.versions[0]),'repairing');
const history=ctx.programHistory(ctx.experiment.versions[0]);
assert.equal(history.children.filter(n=>n.tag==='section').length,2);
assert.match(JSON.stringify(history),/c001/);
assert.match(JSON.stringify(history),/c002/);
assert.match(JSON.stringify(history),/1\/0/);
ctx.experiment.attempts=1;
ctx.experiment.versions[0].counted=true;
ctx.renderBudget();
assert.match(nodes['exp-budget-note'].textContent,/已用 1 \/ 8 次/);
assert(source.includes('version.programs) versionBox.append(programHistory(version))'));
assert(source.includes('else appendProgramRecords(versionBox, version)'));
const archive=ctx.programHistory({version:'v00',programs:[
  {program_id:'c001',pre_a:'explicit A',source:"print('pre_a ignored')\nprint('pre_b：saved B')"},
  {program_id:'c002',feedback:{stdout:'pre_a second A\nPRE-B: second B'},source:"print('pre_b duplicate')"},
  {program_id:'c003',source:"print('pre_a ' + variable)"},
  {program_id:'c004',player_pre:{pre_a:{known:'real evidence'},pre_b:{risks:[],source_sha256:'exact'}},
    source:"print('pre_a ignored')"}
]});
const [first,second,third,fourth]=archive.children.slice(1);
const field=(row,key)=>row.children.find(n=>n.dataset.kind===key);
assert.equal(field(first,'pre_a').children[1].text,'explicit A');
assert.equal(field(first,'pre_b').children[1].text,'saved B');
assert.match(field(first,'pre_b').children[0].text,/源码标注/);
assert.equal(field(second,'pre_b').children[1].text,'second B');
assert.match(field(second,'pre_b').children[0].text,/执行输出/);
assert.equal(field(third,'pre_a').dataset.missing,'yes');
assert(fourth.children.some(n=>n.text?.includes('real evidence')));
assert(first.children.some(n=>n.tag==='details'));
assert(source.includes('Reset & replay ${entry.program_id}'));
console.log('Motion attempts UI: exact budget, multiple programs, history and replay identity passed');
