const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('robol2l_deploy/web/app.js','utf8');
const start=source.indexOf("for (const button of document.querySelectorAll('[data-release-arm]')) {",source.indexOf("$('hand-calibration-actions').addEventListener"));
const snippet=source.slice(start,source.indexOf('\nasync function handleHandAction',start));
async function check(value, takeover=false) {
 const feedback={};let handler;
 const button={disabled:false,dataset:{releaseArm:'right'},addEventListener:(_,fn)=>handler=fn};
 const ctx=vm.createContext({document:{querySelectorAll:()=>[button]},$:()=>feedback,handBusy:false,
  state:{capabilities:{software_stop:{latched:takeover,manual_override:{version:1}}}},
  window:{robotManualOverride:async(action,side)=>feedback.manual={action,side}},
  updateControls(){},clearArmPlans(){},call:async()=>({value}),renderError:(node,err)=>node.error=err.message,errorText:e=>e.message});
 vm.runInContext(snippet,ctx);await handler();return feedback;
}
(async()=>{
 const ok=await check({ok:true,diagnostics:{grippers:{right:{target_reached:null,measured_rad:4.7}}}});
 assert(!ok.error,'unknown physical arrival must not be presented as a failed command');
 assert.match(ok.textContent,/请检查实际开度/);assert(!ok.textContent.includes('已到开位'));
 const failed=await check({ok:false,diagnostics:{grippers:{right:{measured_rad:4.7}}}});assert(failed.error);
 const missing=await check({ok:true});assert(missing.error);
 const manual=await check(null,true);assert.deepEqual(manual.manual,{action:'open_gripper',side:'right'});
 console.log('Gripper release feedback: accepted direct target, failed request and missing feedback passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
