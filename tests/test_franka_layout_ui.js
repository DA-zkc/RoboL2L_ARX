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
console.log('Franka layout: flow event compatibility, first return/capture order, unique IDs and disclosure defaults passed');
