const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('robol2l_deploy/web/app.js','utf8');
const start=source.indexOf("for (const button of document.querySelectorAll('[data-release-arm]')) {",source.indexOf("$('hand-calibration-actions').addEventListener"));
const snippet=source.slice(start,source.indexOf('\nasync function handleHandAction',start));
function checkExperimentLock() {
 const buttons=['left','right'].map(side=>({dataset:{releaseArm:side}}));
 const caps={calibrated_grippers:['left','right'],busy:false,faulted:false};
 const ctx=vm.createContext({state:{capabilities:caps},sessionId:'fixture',calling:false,handBusy:false,catalogue:{},
   document:{querySelectorAll:()=>buttons},$:()=>({querySelectorAll:()=>[]}),
   handSide:{},handSlider:{},handDelta:{},handExecute:{},handInputMode:{},resetHandSlider(){}});
 vm.runInContext(source.slice(source.indexOf('let experimentGrippersLocked'),source.indexOf('async function request('))+
   source.slice(source.indexOf('function updateHandControls()'),source.indexOf("handSlider.addEventListener('input'"))+
   'function updateControls(){updateHandControls();}',ctx);
 const check=(snapshot,disabled)=>{
   ctx.snapshot=snapshot;
   vm.runInContext('setExperimentGripperLock(snapshot);updateHandControls()',ctx);
   assert(buttons.every(button=>button.disabled===disabled));
   assert.equal(ctx.handSlider.disabled,disabled);
 };
 check({status:'idle',busy:false},false);
 for(const status of ['feedback','reviewing','finalizing']) check({status,busy:true},true);
 check({status:'waiting_reset',busy:false},false);
 check(null,true);
 ctx.snapshot={status:'reviewing',busy:true,session_id:'run',review_preparation_token:'one'};
 vm.runInContext('setExperimentGripperLock(snapshot);updateHandControls()',ctx);
 assert(buttons.every(button=>!button.disabled));
 assert.equal(ctx.handSlider.disabled,true);
 check(null,true);
}
async function check(value, takeover=false, reviewPreparation=null) {
 const feedback={};let handler;
 const button={disabled:false,dataset:{releaseArm:'right'},addEventListener:(_,fn)=>handler=fn};
 const ctx=vm.createContext({document:{querySelectorAll:()=>[button]},$:()=>feedback,handBusy:false,reviewPreparation,
  state:{capabilities:{software_stop:{latched:takeover,manual_override:{version:1}}}},
  window:{robotManualOverride:async(action,side)=>feedback.manual={action,side}},
  request:async(route,body)=>{feedback.request={route,...body};return {result:value};},
  updateControls(){},clearArmPlans(){},call:async()=>({value}),renderError:(node,err)=>node.error=err.message,errorText:e=>e.message});
 vm.runInContext(snippet,ctx);await handler();return feedback;
}
(async()=>{
 checkExperimentLock();
 const ok=await check({ok:true,diagnostics:{grippers:{right:{target_reached:null,measured_rad:4.7}}}});
 assert(!ok.error,'unknown physical arrival must not be presented as a failed command');
 assert.match(ok.textContent,/请检查实际开度/);assert(!ok.textContent.includes('已到开位'));
 const failed=await check({ok:false,diagnostics:{grippers:{right:{measured_rad:4.7}}}});assert(failed.error);
 const missing=await check({ok:true});assert(missing.error);
 const manual=await check(null,true);
 assert.deepEqual(manual.manual,{action:'open_gripper',side:'right'});
 const reviewed=await check({ok:true,diagnostics:{grippers:{right:{measured_rad:4}}}},false,{session_id:'run',token:'frozen'});
 assert.deepEqual(reviewed.request,{route:'experiment/review-preparation',action:'open_right',session_id:'run',token:'frozen',confirmed:true});
 assert.match(reviewed.textContent,/请检查实际开度/);
 console.log('Gripper release feedback: accepted direct target, failed request and missing feedback passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
