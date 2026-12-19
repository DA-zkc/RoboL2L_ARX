// Browser-independent checks exercise the actual file selection and list handlers.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/experiment.js', 'utf8');
const nodes = new Map(), requests = [], notices = [], callbacks = {};
const el = (tag, cls='', text='') => ({tag,cls,text,children:[],value:'',files:[],scrollTop:0,
  classList:{toggle(){},remove(){}},setAttribute(k,v){this[k]=v;},contains(){return false;},
  append(...nodes){this.children.push(...nodes);},replaceChildren(...nodes){this.children=nodes;},
  querySelector(selector){return this.children.find(x=>x.cls===selector.slice(1)) || null;}});
const $ = id => { if (!nodes.has(id)) nodes.set(id, el('div')); return nodes.get(id); };
const context = vm.createContext({$, el, TextDecoder, Uint8Array, DataView, btoa,
  experiment:{independent_reset_speed_supported:true},
  pendingReference:null, referenceFormBusy:false, TEXT_SUFFIX:/\.(md|txt)$/i,skillSet:{libraries:[]},
  locked:()=>context.referenceFormBusy, renderControls(){context.renderSkillChoice();},renderPresets(){},
  notice:e=>notices.push(String(e)),bind:(id,fn)=>callbacks[id]=fn,
  async request(route,body){requests.push({route,body}); return route.endsWith('/presets') ? {presets:[{id:'saved',name:body.name}]} : {active:'content-id'};},
  renderSkills:(v,chosen)=>{$('exp-skills-pick').value=chosen;},
  presets:[],selectedPreset:null,recordWanted:new Set(), chosenLibrary:()=>$('exp-skills-pick').value,
});
vm.runInContext(source.slice(source.indexOf('  function readZipEntries('),source.indexOf('  /* -------------------------------------------------------- stored libraries */')),context);
vm.runInContext(source.slice(source.indexOf("  bind('exp-preset-save'"), source.indexOf('  /* ------------------------------------------------- reference material')),context);
const file=(name,content)=>{const bytes=Buffer.from(content);return {name,size:bytes.length,arrayBuffer:async()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};};
const select=async files=>{$('exp-skills-file').files=files;await $('exp-skills-file').onchange();};
const list=()=>$('exp-skills-preview').querySelector('.exp-skills-list');
(async()=>{
  await select([file('first.md','first')]);
  await select([file('second.md','second'),file('third.md','third')]);
  assert.equal(context.pendingReference.files.length,3,'separate selections must append');
  await select([]); assert.equal(context.pendingReference.files.length,3,'cancel keeps previous files');
  await select([file('first.md','different')]);
  assert(notices.at(-1).includes('Duplicate'));
  assert.equal(context.pendingReference.files.length,3,'duplicates cannot replace previous files');
  assert.equal(await context.pendingReference.files[0].arrayBuffer().then(x=>new TextDecoder().decode(x)),'first');
  const removeSecond=list().children[1].children[2];
  context.referenceFormBusy=true;removeSecond.onclick();assert.equal(context.pendingReference.files.length,3);
  context.referenceFormBusy=false;removeSecond.onclick();
  assert.deepEqual(Array.from(context.pendingReference.files,f=>f.name),['first.md','third.md']);
  let prevented=false;
  await $('exp-skills-drop').ondrop({preventDefault(){prevented=true;},dataTransfer:{files:[file('dropped.md','drop')]}});
  assert(prevented);assert.equal(context.pendingReference.files[2].name,'dropped.md');
  await select([file('switch.zip','bad')]);
  assert(notices.at(-1).includes('Clear the Markdown'));assert.equal(context.pendingReference.files.length,3);
  // Validate the combined size rather than just the newest batch, without allocating 24 MiB.
  context.pendingReference=context.markdownSelection(Array.from({length:96},(_,i)=>({name:i+'.md',size:256*1024})));
  await select([file('overflow.md','x')]);
  assert(notices.at(-1).includes('Combined selection'));assert.equal(context.pendingReference.files.length,96);
  context.pendingReference=null;
  await select(Array.from({length:450},(_,i)=>file(i+'.md','# 中文 '+i)));
  assert.equal(context.pendingReference.keep.length,450);
  assert.equal(list().children.length,450,'all files remain accessible for individual removal');
  list().scrollTop=850;context.renderSkillChoice();assert.equal(list().scrollTop,850,'polling must preserve scroll');
  assert.equal(requests.length,0,'selection and removal must stay local');
  $('exp-preset-name').value='任务'; $('exp-goal').value='goal';$('exp-criteria').value='criteria';$('exp-speed').value='.1';
  $('exp-reset-speed').value='.3';
  await callbacks['exp-preset-save']();
  assert.equal(requests[0].body.markdown_files.length,450);
  assert.equal(requests[0].body.markdown_files[449].content,'# 中文 449');
  assert.equal(requests[1].body.skills,'content-id','save actual persisted library identity');
  assert.equal(requests[1].body.reset_speed_multiplier,.3);
  assert.equal(context.pendingReference,null);
  await select([file('a.md','a'),file('b.zip','b')]);assert(notices.at(-1).includes('only .md'));
  await select([file('a.md','a'),file('a.md','b')]);assert(notices.at(-1).includes('Duplicate'));
  await select([{name:'bad.md',size:1,arrayBuffer:async()=>new Uint8Array([255]).buffer}]);
  await assert.rejects(context.uploadPendingReference(),/UTF-8/);
  assert.equal(requests.length,2,'invalid UTF-8 cannot be submitted');
  context.removeMarkdownFile('bad.md');assert.equal(context.pendingReference,null,'last removal clears selection');
  context.pendingReference={label:'old.zip',bytes:new Uint8Array(),keep:[],drop:[],size:0};
  await select([file('new.md','x')]);assert(notices.at(-1).includes('Clear the ZIP'));
  assert.equal(context.pendingReference.label,'old.zip');
  context.pendingReference=null;
  const archive=fs.readFileSync('references/meta/bimanual-handover-v01.zip');
  await $('exp-skills-drop').ondrop({preventDefault(){},dataTransfer:{files:[file('bimanual-handover-v01.zip',archive)]}});
  assert.equal(context.pendingReference.keep.length,1);
  assert.equal(context.pendingReference.keep[0].name,'空中交接-v01.md');
  await context.uploadPendingReference();
  assert.deepEqual(Buffer.from(requests.at(-1).body.archive_base64,'base64'),archive);
  assert.equal(context.pendingReference,null);
  const html=fs.readFileSync('robol2l_deploy/web/index.html','utf8');
  assert.match(html,/<input[^>]+id="exp-skills-file"[^>]+accept="[^"]*\.md[^>]+multiple/);
  console.log('Markdown UI: incremental batches, drag/drop, individual removal, cancellation, duplicates, combined limits, 450 files, scroll retention, UTF-8 and saved-task identity passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
