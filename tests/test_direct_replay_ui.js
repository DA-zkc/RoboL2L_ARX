const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const source=fs.readFileSync('robol2l_deploy/web/experiment.js','utf8').split('/* Single-task physical experiment console.')[0];
const sid='a03b41f9162c4ed598421341a80a933b';
const hardware={session_id:'runtime-current',capabilities:{busy:false,faulted:false,paused:false,software_stop:{latched:false}},health:{}};
const experiment={session_id:sid,status:'completed',busy:false,version_replay_supported:true,attempts:2,versions:[{version:'v01',status:'finished'}],replays:[{id:'old',version:'v01',status:'finished'}]};
let posted=[], timers=[], snapshotBusy=false, lost=false;
const nodes=new Map();
function node(id){if(!nodes.has(id))nodes.set(id,{id,disabled:false,checked:false,textContent:'',append(){},prepend(){}});return nodes.get(id);}
const document={body:{classList:{add(){}}},head:{append(){}},createElement:()=>node('panel'),querySelector:()=>node('main'),getElementById:node};
const fetch=async(url,opt={})=>{
 if(opt.method==='POST'){posted.push({url,opt});if(lost)throw Error('network response lost');return {ok:true,json:async()=>({accepted:true,replay_id:'new'})};}
 let data=url.endsWith('/state')&&!url.includes('/experiment/') ? hardware :url.includes('manual-positioning')?{teach:{active:false,phase:'idle'}}:{...experiment,busy:snapshotBusy};
 return {ok:true,json:async()=>structuredClone(data)};
};
const ctx=vm.createContext({URLSearchParams,window:{location:{search:'?manual_replay=1&record='+sid+'&version=v01'}},document,fetch,setInterval:f=>timers.push(f)});
vm.runInContext(source,ctx);
const settle=()=>new Promise(r=>setImmediate(r));
(async()=>{
 await settle();assert.equal(posted.length,0,'loading must never replay');assert.equal(node('direct-replay-run').disabled,false);
 const base={hardware,experiment,positioning:{teach:{active:false,phase:'idle'}},record:experiment};
 assert.equal(ctx.directReplayBlocked(base,sid,'v01'),'');
 for(const field of ['busy','faulted','paused']){let s=structuredClone(base);s.hardware.capabilities[field]=true;assert(ctx.directReplayBlocked(s,sid,'v01'));}
 for(const mutate of [s=>s.hardware.capabilities.software_stop.latched=true,s=>s.hardware.health.recovery_requires_inspection=true,s=>s.positioning.teach.phase='drag',s=>s.record.versions[0].status='dispatched',s=>{s.experiment={...s.experiment,session_id:'other',status:'paused'};}]){let s=structuredClone(base);mutate(s);assert(ctx.directReplayBlocked(s,sid,'v01'));}
 snapshotBusy=true;await node('direct-replay-run').onclick();assert.equal(posted.length,0,'fresh click check must reject newly busy station');
 snapshotBusy=false;await node('direct-replay-refresh').onclick();
 await node('direct-replay-run').onclick();assert.equal(posted.length,1);const req=posted[0];assert.equal(req.opt.headers['X-Session-Id'],'runtime-current');assert.deepEqual(JSON.parse(req.opt.body),{session_id:sid,version:'v01',confirmed:true,expected_attempt:2,expected_replays:1,record_global:false});
 lost=true;await node('direct-replay-run').onclick();assert.equal(posted.length,2);assert.equal(node('direct-replay-run').disabled,true);await timers[0]();assert.equal(posted.length,2,'polling must never retry an uncertain POST');assert.equal(node('direct-replay-run').disabled,true);
 console.log('Direct replay: no automatic motion, fresh guards, exact session/version/count, manual submission and uncertain-response lock passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
