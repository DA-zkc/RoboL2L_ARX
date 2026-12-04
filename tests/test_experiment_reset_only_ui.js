const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('robol2l_deploy/web/experiment.js','utf8'),nodes=new Map(),calls=[];
const $=id=>{if(!nodes.has(id))nodes.set(id,{});return nodes.get(id);};
let done,dragging=false;
const context=vm.createContext({$,resetOnlySubmitting:false,resetOnlyRequest:null,resetOnlyFeedback:'',
 replayStateReady:true,handBusy:false,calling:false,state:{capabilities:{busy:false}},
 experiment:{session_id:'current',status:'waiting_reset',busy:false,initial:{},interventions:[]},
 document:{querySelector:()=>dragging?{}:null},
 request:(route,body)=>{calls.push({route,body});return new Promise(resolve=>{done=resolve;});},refresh:async()=>{},
});
vm.runInContext(source.slice(source.indexOf('  function renderResetOnlyControls()'),source.indexOf('  function renderModelControls()')),context);
(async()=>{
 context.renderResetOnlyControls();assert.equal($('exp-return-only').disabled,false);
 const click=$('exp-return-only').onclick;
 const pending=click();await click();assert.equal(calls.length,1);assert.equal(calls[0].route,'experiment/return');
 assert.equal(calls[0].body.session_id,'current');assert.equal(calls[0].body.confirmed,true);
 assert.equal($('exp-confirm').disabled,true);
 done({accepted:true});await pending;
 assert(context.resetOnlyRequest,'stale polling state must not finish the return prematurely');
 context.experiment.status='returning';context.experiment.busy=true;context.renderResetOnlyControls();
 assert.equal($('exp-return-only').disabled,true);
 context.experiment.interventions.push({kind:'arm_return_result',command_completed:true});
 context.experiment.status='waiting_reset';context.experiment.busy=false;context.renderResetOnlyControls();
 assert.equal($('exp-return-only').disabled,false);assert.match($('exp-return-only-result').textContent,/No next version started/);
 assert.equal(calls.length,1,'no continuation request after successful return');
 for(const status of ['generating','executing','completed','exhausted','stopped']){
   context.experiment.status=status;context.renderResetOnlyControls();assert.equal($('exp-return-only').disabled,true,status);
 }
 for(const status of ['waiting_reset','paused','interrupted','waiting_operator','error']){
   context.experiment.status=status;context.renderResetOnlyControls();assert.equal($('exp-return-only').disabled,false,status);
 }
 dragging=true;context.renderResetOnlyControls();assert.equal($('exp-return-only').disabled,true);dragging=false;
 context.replayStateReady=false;context.renderResetOnlyControls();assert.equal($('exp-return-only').disabled,true);context.replayStateReady=true;
 context.experiment.initial=null;context.renderResetOnlyControls();assert.equal($('exp-return-only').disabled,true);context.experiment.initial={};
 context.resetOnlyRequest={sessionId:'current',receiptCount:1};context.experiment.status='waiting_operator';
 context.experiment.interventions.push({kind:'arm_return_result',command_completed:false});context.renderResetOnlyControls();
 assert.match($('exp-return-only-result').textContent,/incomplete/);
 context.resetOnlyRequest={sessionId:'previous',receiptCount:0};context.renderResetOnlyControls();assert.equal(context.resetOnlyRequest,null);
 context.experiment.status='reviewing';context.experiment.busy=true;context.renderResetOnlyControls();
 assert.equal($('exp-return-only').disabled,true);
 context.experiment.review_preparation_token='frozen';context.renderResetOnlyControls();
 assert.equal($('exp-return-only').disabled,false);
 const reviewClick=click();assert.equal(calls.at(-1).route,'experiment/review-preparation');
 assert.equal(calls.at(-1).body.token,'frozen');assert.equal(calls.at(-1).body.action,'return');
 done({command_completed:true});await reviewClick;
 assert.match($('exp-return-only-result').textContent,/Reset command completed/);
 console.log('Reset-only UI: exact endpoint, no continuation, duplicate prevention, receipt feedback, busy/drag/stale/initial/stage checks passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
