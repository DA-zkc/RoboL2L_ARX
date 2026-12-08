// All browser traffic is intercepted. No live station or robot is contacted.
const {chromium} = require("playwright-core"), fs = require("node:fs/promises"), path = require("node:path"), assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({executablePath:process.env.CHROMIUM_BIN});
  try {
    const p = await b.newPage(), root = path.resolve(__dirname,"../static"), writes = [], errors=[];
    p.setDefaultTimeout(9000);
    let teach=true, owned=false, preview=false, fixed="target-A", jobs={}, run=null, returning=false, runReceipt=null;
    let review=false, frozen=false, verdict=false, token=null, rejectStale=false;
    let ended=null, manualPaused=false, stationPaused=false, stop=false, fault=false, staleRun=false;
    const blocked=()=>stationPaused?"station_paused":review?"experiment_busy":null;
    const exp=()=>({session_id:run||ended,status:run?(review?"reviewing":returning?"returning":"waiting_reset"):ended?"stopped":"idle",
      end_requested:!!ended,reason:ended?"operator_ended_experiment":null,
      gate:{phase:review||verdict?"review":"generate"},steps:verdict?[{node:"SUCCESS",attempt:4}]:[{node:"SUCCESS",attempt:3},{node:"RESULT",attempt:4},{node:"RESET",attempt:4}],attempts:4,maximum_attempts:8,busy:returning||review,review_preparation_available:frozen,
      reset_authorization_supported:true,fixed_initial_pose:{id:"target-A"}});
    const target=()=>run ? {kind:"experiment",session_id:run,status:exp().status,available:!returning&&!review,busy:returning||review,review_preparation_token:token,speed_multiplier:.45,receipt:runReceipt} : {kind:"fixed",available:true,profile_id:fixed,busy:false,status:exp().status,session_id:ended};
    const arms={left:{available:true},right:{available:true}};
    p.on("pageerror",e=>errors.push(e.message));
    await p.route("**/*", async r=>{
      const u = new URL(r.request().url()); assert.equal(u.origin,"https://fixture.test");
      const k = u.pathname, reply=json=>r.fulfill({json});
      if(r.request().method()==="POST") {
        if (k === "/api/hardware/experiment/review-preparation") {
          assert(review && frozen && token);
          const body=r.request().postDataJSON(); assert(["return","open_left","open_right"].includes(body.action));
          assert.deepEqual(body,{session_id:run,confirmed:true,token,action:body.action});
          writes.push(k);token=null;return reply({command_completed:true});
        }
        if (k === "/api/hardware/experiment/authorize-reset") {
          assert(!review && !returning);
          assert.deepEqual(r.request().postDataJSON(),{session_id:run,confirmed:true,expected_attempt:4,note:"Repositioned basket"});
          writes.push(k); returning=true; return reply({accepted:true});
        }
        if (k === "/api/hardware/experiment/return") {
          assert.deepEqual(r.request().postDataJSON(),{session_id:run,confirmed:true});
          writes.push(k); returning=true; return reply({accepted:true});
        }
        assert.equal(k,"/api/hardware/experiment/fixed-initial-return");
        assert.equal(r.request().headers()["x-session-id"],"fixture");
        const v=r.request().postDataJSON(); writes.push(v);
        return reply(jobs[v.request_id]={id:v.request_id,operation:"fixed_initial_pose_return",status:"running"});
      }
      if(k==="/api/live/state") return reply({online:true,session:"fixture",busy:false,paused:false,faulted:false,stop_latched:false,arms,cameras:{}, diagnosis:{stop:{supported:true,latched:false},jobs},experiment:exp(), positioning:{reset:target(),blocked_reason:review?"experiment_busy":null},calibration:{batch:{id:"preserved"}},cal_details:{samples:[{side:"left",id:"kept"}],teach:{active:teach}}});
      if(k==="/api/hardware/experiment/state") return reply({...exp(),busy:rejectStale || exp().busy,review_preparation_token:token});
      if(k==="/api/hardware/manual-control") return reply({session:"fixture",online:true,busy:review,owned,run:staleRun?"previous-run":run||ended,fixed,reset:run?"experiment":"fixed",paused:manualPaused,faulted:fault,stop:{latched:stop},arms});
      if(k==="/api/hardware/manual-positioning/status") return reply({reset:target(),teach:{active:teach},blocked_reason:blocked()});
      if(k.startsWith("/api/")) return reply({});
      if(k==="/panel"){
        let html=await fs.readFile(path.join(root,"index.html"),"utf8");
        return r.fulfill({contentType:"text/html",body:preview?html:html.replace('<html lang="en"','<html lang="en" data-station="operator" data-session="fixture"')});
      }
      return r.fulfill({path:path.join(root,k),...(/\.(mjs|js)$/.test(k)?{contentType:"text/javascript"}:{})});
    });
    await p.goto("https://fixture.test/panel#calibration");
    const reset=p.getByRole("button",{name:"Auto reset",exact:true}), note=p.locator("#cal-reset-status");
    await note.filter({hasText:"Finish teaching"}).waitFor(); assert(await reset.isDisabled());
    teach=false;owned=true;await reset.click();await note.filter({hasText:"return manual control"}).waitFor();
    owned=false;fixed="target-B";await reset.click();await note.filter({hasText:"pose changed"}).waitFor();
    fixed="target-A";
    async function click(accept){
      const done=new Promise((resolve,reject)=>p.once("dialog",d=>{
        assert.match(d.message(),/BOTH arms and BOTH grippers.*target-A.*0\.3/);
        (accept?d.accept():d.dismiss()).then(resolve,reject);
      }));
      await reset.click(); await done;
    }
    await click(false); assert.equal(writes.length,0);
    await click(true); await note.filter({hasText:"Awaiting the Runtime receipt"}).waitFor();
    assert.equal(writes.length,1); const {request_id,...rest}=writes[0]; assert.match(request_id,/^calibration-reset-/);
    assert.deepEqual(rest,{confirmed:true,profile_id:"target-A",speed_multiplier:0.3});
    assert(await reset.isDisabled());
    jobs[request_id].status="completed";jobs[request_id].result={result:{ok:true}};
    await note.filter({hasText:"Reset command completed"}).waitFor();
    await p.getByRole("button",{name:"Board & capture"}).click(); assert(await reset.isVisible());
    preview=true; await p.reload(); await note.filter({hasText:"Read-only preview"}).waitFor(); assert(await reset.isDisabled());
    assert.equal(writes.length,1); assert.deepEqual(errors,[]);
    preview=false;
    await p.goto("https://fixture.test/panel#desk");
    await p.reload(); // Re-open the mock operator surface.
    const taskReset=p.locator("#task").getByRole("button",{name:"Reset",exact:true}), taskNote=p.locator("#task-reset-status");
    await p.getByRole("button",{name:"Start experiment",exact:true}).waitFor();
    assert(await taskReset.isVisible()); assert.equal(writes.length,1);
    async function taskClick(accept,re,button=taskReset) {
      const checked=new Promise((resolve,reject)=>p.once("dialog",d=>{
        try { assert.match(d.message(),re); (accept?d.accept():d.dismiss()).then(resolve,reject); } catch(err){d.dismiss();reject(err);}
      }));
      await button.click(); await checked;
    }
    await p.locator("#task").getByRole("button",{name:"Correct the scene"}).click();
    await p.locator("#task-manual").getByRole("button",{name:"Gripper",exact:true}).waitFor();
    assert.equal(new URL(p.url()).hash,"#desk"); assert.equal(writes.length,1);
    // Manual controls also report a cancelled program as paused. Only a fresh
    // operator-ended, idle run may offer a separate fixed-return confirmation.
    ended="ended-run";manualPaused=true;await p.reload();
    await p.getByRole("button",{name:"Start experiment",exact:true}).waitFor();
    let unexpectedDialogs=0;
    const rejectDialog=async d=>{unexpectedDialogs++;await d.dismiss();};
    p.on("dialog",rejectDialog);
    for (const condition of ["stationPaused","stop","fault","staleRun"]) {
      stationPaused=condition==="stationPaused";stop=condition==="stop";fault=condition==="fault";staleRun=condition==="staleRun";
      await taskReset.click();
      await taskNote.filter({hasText:"Reset unavailable"}).waitFor();
      assert.equal(writes.length,1);
    }
    p.off("dialog",rejectDialog);assert.equal(unexpectedDialogs,0);
    stationPaused=stop=fault=staleRun=false;
    await taskClick(false,/saved station pose target-A.*0.3/); assert.equal(writes.length,1);
    await taskClick(true,/saved station pose target-A.*0.3/);
    await taskNote.filter({hasText:"Awaiting the Runtime receipt"}).waitFor();
    const deskJob=writes[1]; assert.match(deskJob.request_id,/^task-reset-/);assert.equal(deskJob.profile_id,"target-A");
    jobs[deskJob.request_id].status="completed";jobs[deskJob.request_id].result={result:{ok:true}};
    await taskNote.filter({hasText:"Reset command completed"}).waitFor();
    manualPaused=false;ended=null;run="run-A"; await p.getByText("Current experiment",{exact:true}).waitFor(); assert(await taskReset.isVisible());
    await taskClick(false,/frozen starting pose.*0.45/);assert.equal(writes.length,2);
    await taskClick(true,/frozen starting pose.*0.45/);
    await taskNote.filter({hasText:"Awaiting the Runtime receipt"}).waitFor();assert(await taskReset.isDisabled());
    returning=false;runReceipt={time:123,command_completed:true};
    await taskNote.filter({hasText:"Reset command completed"}).waitFor();
    assert.equal(writes.length,3);assert.equal(writes[2],"/api/hardware/experiment/return");
    const next=p.locator("#task").getByRole("button",{name:"Reset and continue",exact:true});
    // Real attempt 4: Runtime permits continuation after Reset, gate still says generate.
    await next.waitFor();assert(await next.isEnabled());
    rejectStale=true;
    await next.click();
    await p.getByText(/The experiment is not ready to continue/).first().waitFor();
    assert.equal(writes.length,3);rejectStale=false;
    await taskClick(false,/capture the scene and continue/,next);assert.equal(writes.length,3);
    review=true;
    await taskNote.filter({hasText:"after the review images are frozen"}).waitFor();
    assert(await taskReset.isDisabled());assert.equal(await next.count(),0);
    frozen=true; // Cached summary says frozen but fresh preflight has no token.
    await taskReset.click();
    await taskNote.filter({hasText:"Reset unavailable"}).waitFor();
    assert.equal(writes.length,3);token="review-1";
    await taskClick(false,/frozen starting pose/);assert.equal(writes.length,3);
    const left=p.locator("#task").getByRole("button",{name:"Open left gripper", exact:true});
    await taskClick(true,/left gripper now/,left);
    await p.waitForFunction(()=>!document.querySelector('#task [data-station-action="experiment/review-preparation"]').disabled);
    assert.equal(writes.length,4);token="review-2";
    await taskClick(true,/frozen starting pose/);
    await taskNote.filter({hasText:"Review uses the frozen images"}).waitFor();
    assert.deepEqual(writes.slice(3),Array(2).fill("/api/hardware/experiment/review-preparation"));
    assert.equal(await next.count(),0);assert.equal(writes.length,5);
    review=false;frozen=false;verdict=true; await next.waitFor();
    await p.getByLabel("Continuation note (optional)").fill("Repositioned basket");
    await taskClick(false,/capture the scene and continue/,next);assert.equal(writes.length,5);
    await taskClick(true,/capture the scene and continue/,next);await next.waitFor({state:"detached"});
    assert.equal(writes[5],"/api/hardware/experiment/authorize-reset");
    assert.equal(writes.length,6);assert.equal(new URL(p.url()).hash,"#desk");
    assert.deepEqual(errors,[]);
    console.log("Task reset: idle and waiting controls, fixed and frozen targets, cancellation, receipts and no continuation passed.");
    console.log("Calibration reset: both panes, teaching/ownership guards, stale target, cancellation, one scoped reset, receipt and locked preview passed.");
  } finally {await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
