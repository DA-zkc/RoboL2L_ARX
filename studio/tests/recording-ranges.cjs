// Offline. Exercise partial responses and confirm the worker ignores every control route.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const events={},origin='http://fixture.test',source=Uint8Array.from([0,1,2,3,4,5,6,7]);
let reads=0;
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../static/assets/recording-ranges.js'),'utf8'),{
  self:{location:{origin},addEventListener:(key,fn)=>events[key]=fn},URL,URLSearchParams,Response,
  fetch:async (url,opts)=>{assert.match(url,/^\/api\/hardware\/experiment\/video\?/);assert.equal(opts.cache,'no-store');reads++;return new Response(source,{headers:{'content-type':'video/mp4'}})}
});
const clip='/assets/recording-stream/operator/'+'c'.repeat(32)+'/camera-v00-c001-right_wrist.browser.mp4';
function handle(path,range,method='GET',client='1'){
 let response;events.fetch({clientId:client,request:new Request(origin+path,{method,headers:range?{Range:range}:{}}),respondWith(p){response=p}});return response;
}
(async()=>{
 for(const [range,start,end] of [['bytes=4-6',4,6],['bytes=2-',2,7],['bytes=-3',5,7],['bytes=0-999',0,7]]){
   const r=await handle(clip,range);assert.equal(r.status,206);
   assert.equal(r.headers.get('Content-Range'),`bytes ${start}-${end}/8`);
   assert.deepEqual(new Uint8Array(await r.arrayBuffer()),source.slice(start,end+1));
 }
 assert.equal((await handle(clip,'bytes=11-12')).status,416);
 assert.equal((await handle(clip)).status,200);assert.equal(reads,1);
 assert.equal(handle('/api/hardware/operator/call',null,'POST'),undefined);
 assert.equal(handle('/api/hardware/experiment/state'),undefined);
 assert.equal(handle(clip,null,'POST'),undefined);assert.equal(handle(clip,null,'GET',''),undefined);
 console.log('Offline recording ranges and control-route isolation passed.');
})().catch(e=>{console.error(e);process.exitCode=1});
