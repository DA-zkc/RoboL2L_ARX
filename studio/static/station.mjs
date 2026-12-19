import { mountTeachPanel, openWorkbench, workflows } from "./assets/station-workbench.mjs";
// Production actions use the installed same-origin Runtime. The preview server has no write path.
import { nextStep } from "./manual-errors.mjs";
export const operatorMode =
  document.documentElement.dataset.station === "operator";
const sid = document.documentElement.dataset.session,
  esc = (x) =>
    String(x ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
const field = (k) =>
  document.querySelector('[data-field="' + k + '"]')?.value ?? "";
const readable = (k) =>
  k.replaceAll("-", " ").replace(/^./, (c) => c.toUpperCase());
export const experimentSpeedError = "Recommended experiment speed must be greater than 0 and at most 1.";
export const validExperimentSpeed = v => Number(v) > 0 && Number(v) <= 1;
export function metaSetup(d, sk) {
  const condition =
    d.metaCondition || ((d.skills ?? sk?.active) ? "with" : "without");
  return {
    condition,
    library: condition === "with" ? (d.skills ?? sk?.active ?? "") : "",
    known: !!d.metaCondition || !!sk,
  };
}
const specialized = {
  "access/request": "#manual",
  "access/release": "#manual",
  "hardware/connect": "launcher",
  "hardware/reload": "launcher",
  "hardware/restart-owner": "launcher",
  "hardware/disconnect": "launcher",
  "hardware/support-stop": "launcher",
  "hardware/guide": "#manual/guide",
  "hardware/hold": "#manual/guide",
  "hardware/open-gripper": "#manual/gripper",
  "hardware/close-gripper": "#manual/gripper",
  "hardware/move-joints": "#manual/joint",
  "hardware/move-pose": "#manual/pose",
  "hardware/return-pose": "#manual/reset",
  "hardware/recover": "#safety",
  "safety/manual-guide": "#manual/guide",
  "safety/manual-hold": "#manual/guide",
  "safety/manual-open": "#manual/gripper",
  "tools/gripper": "#manual/gripper",
  "tools/end-session": "launcher",
};
const label = {
  "safety/software-stop": "Software stop",
  "experiment/start": "Start experiment",
  "experiment/replay": "Reset and replay this version",
  "safety/recover-devices": "Inspect and recover devices",
};
// Reset is operator-initiated. Opening a task or switching views only reads its receipt.
let resetRequest = null, fixedReceipt = "", resetPending = false, runRequest = null, runFeedback = null;
const reviewing = (s, run) => run && s?.experiment?.status === "reviewing";
function resetBlocker(s, run) {
  if (!operatorMode) return "Read-only preview.";
  if (!s?.online || s.stop_latched !== false || s.faulted !== false || s.paused !== false ||
      !["left", "right"].every(side => s.arms?.[side]?.available === true))
    return "Check station feedback and Safety & recovery before resetting.";
  const review = reviewing(s, run);
  if (review && !s.experiment.review_preparation_available)
    return "Reset is available after the review images are frozen and the Runtime opens review preparation.";
  if (s.busy !== false || (!review && s.experiment?.busy) ||
      (s.positioning?.blocked_reason && !(review && s.positioning.blocked_reason === "experiment_busy")) ||
      s.cal_details?.teach?.active !== false)
    return "Finish teaching, capture or the current station operation first.";
  const target = s.positioning?.reset;
  if (review && target?.kind === "experiment") return "";
  if (run)
    return target?.kind === "experiment" && target.available === true ? "" : "Reset is available when the experiment is waiting.";
  return target?.kind === "fixed" && target.available === true && s.experiment?.fixed_initial_pose?.id
    ? "" : "A saved station pose and idle station are required.";
}
export const resetTaskBlocked = s => resetPending || !!resetRequest || !!resetBlocker(s, true);
export function paintReset(s) {
  const note = document.querySelector("#cal-reset-status, #task-reset-status");
  if (!note) return;
  const run = note.dataset.target === "experiment";
  const button = document.querySelector("[data-station-action='calibration/reset'], #task [data-station-action='experiment/task-reset']");
  const job = resetRequest && s?.diagnosis?.jobs?.[resetRequest];
  if (job?.operation === "fixed_initial_pose_return") {
    if (job.status === "completed") {
      fixedReceipt = job.result?.result?.ok === true ? "Reset command completed. Verify both arms and grippers on site."
        : "Reset incomplete. " + (job.result?.result?.error?.message || "Inspect the Runtime receipt.");
      resetRequest = null;
    } else if (["outcome_unknown", "failed"].includes(job.status)) {
      fixedReceipt = "Reset " + job.status.replace("_", " ") + ". Inspect the workcell and receipt. " + (job.error || "");
      resetRequest = null;
    }
  }
  const id = s?.experiment?.session_id, receipt = s?.positioning?.reset?.receipt;
  if (runRequest && runRequest.id === id && receipt?.time > runRequest.previous) {
    runFeedback = {id, text: receipt.command_completed === true ? "Reset command completed. Verify both arms and grippers on site."
      : "Reset incomplete. Inspect the Runtime receipt."};
    runRequest = null;
  }
  const blocked = resetBlocker(s, run);
  if (button) button.disabled = !!blocked || !!resetRequest || resetPending || (run && runRequest?.id === id);
  const next = document.querySelector("#task [data-station-action='experiment/reset-continue']");
  if (next) next.disabled = !!blocked || !!resetRequest || resetPending || !!(runRequest && runRequest.id === id) || inFlight;
  note.textContent = [run ? (runFeedback?.id === id ? runFeedback.text : "") : fixedReceipt, blocked].filter(Boolean).join(" ");
}
export { paintReset as paintCalibrationReset }; // Also support already-cached Studio imports.
async function submitReset(c, button) {
  const note = document.querySelector("#cal-reset-status, #task-reset-status");
  if (!note || resetPending || resetRequest) return;
  const run = note.dataset.target === "experiment", calibration = note.id === "cal-reset-status",
    e = c.physical?.experiment, id = e?.session_id, target = e?.fixed_initial_pose?.id;
  if (run && runRequest?.id === id) return;
  const review = reviewing(c.physical, run);
  const blocker = resetBlocker(c.physical, run);
  if (blocker) throw Error(blocker);
  const say = text => { if (run) runFeedback = {id, text}; else fixedReceipt = text; };
  resetPending = true;
  say("");
  try {
    const [m,p] = await Promise.all([api("manual-control"), api("manual-positioning/status")]);
    if (!button.isConnected || !note.isConnected) {
      const visible = document.querySelector("#task-reset-status");
      if (!run || visible?.dataset.run !== id || visible.dataset.phase !== e.status)
        throw Error("The task or review stage changed. No reset was sent.");
    }
    // During a frozen review the model worker accounts for manual-control busy.
    // The scoped token and server recheck distinguish this from device motion.
    const reviewToken = review && p.reset?.status === "reviewing" && p.reset.review_preparation_token;
    // Ending a running experiment cancels its program and locks manual jogging.
    // A separate fixed return has its own Runtime abort-generation and stop checks.
    const endedFixedReturn = !run && m.paused === true && m.reset === "fixed" &&
      p.reset?.kind === "fixed" && p.reset.available === true && p.reset.busy === false &&
      p.blocked_reason === null && p.reset.status === "stopped" &&
      !!id && p.reset.session_id === id && m.run === id && e.status === "stopped" &&
      e.reason === "operator_ended_experiment" && m.fixed === target;
    if (m.session !== sid || m.online !== true || m.owned !== false || (!review && m.busy !== false) ||
        m.stop?.latched !== false || m.faulted !== false || (m.paused !== false && !endedFixedReturn) ||
        !["left","right"].every(side => m.arms?.[side]?.available === true) ||
        p.teach?.active !== false || (p.blocked_reason && !(reviewToken && p.blocked_reason === "experiment_busy")) ||
        p.reset?.kind !== (run ? "experiment" : "fixed") || (review ? !reviewToken : p.reset?.available !== true))
      throw Error("Reset unavailable. Finish teaching or capture, return manual control, and check the station.");
    if (run ? p.reset.session_id !== id || (!review && p.reset.busy) : p.reset.profile_id !== target)
      throw Error("The saved station pose changed or the experiment changed. Refresh and review the target.");
    const speed = run ? p.reset.speed_multiplier : calibration ? 0.3 : Number(c.draft.reset);
    if (!Number.isFinite(speed) || speed <= 0) throw Error("Enter a positive reset speed multiplier in Review setup.");
    const destination = run ? "this experiment’s frozen starting pose" : "saved station pose " + target;
    if (!confirm(`Return BOTH arms and BOTH grippers to ${destination} at ${speed} × default speed? Check that the return paths and grippers are clear. ${calibration ? "No calibration sample will be taken." : "This only resets the pose. No experiment or next attempt will start."}`)) return;
    say("Reset requested. Awaiting the Runtime receipt.");
    try {
      if (review) {
        const receipt = await api("experiment/review-preparation", {session_id:id, confirmed:true, token:reviewToken, action:"return"});
        say(receipt.command_completed === true ? "Reset command completed. Review uses the frozen images. No next attempt was started."
          : "Reset was not confirmed. Inspect the workcell and the receipt.");
      } else if (run) {
        runRequest = {id, previous:p.reset.receipt?.time ?? 0};
        await api("experiment/return", {confirmed:true, session_id:id});
      } else {
        resetRequest = (calibration ? "calibration-reset-" : "task-reset-") + crypto.randomUUID();
        const job = await api("experiment/fixed-initial-return",
          {confirmed:true, profile_id:target, speed_multiplier:speed, request_id:resetRequest});
        if (job.id !== resetRequest) throw Error("Unmatched reset receipt. Inspect Runtime status.");
        paintReset({...c.physical, diagnosis:{jobs:{[job.id]:job}}});
      }
    } catch (err) {
      if (err.httpStatus && err.httpStatus < 500) { if (run) runRequest = null; else resetRequest = null; }
      if (run ? runRequest : resetRequest) say("Reset outcome unconfirmed. Inspect the station; no request will be retried.");
      throw err;
    }
    await c.refresh();
  } catch (err) {
    if (!(run ? runRequest : resetRequest)) say(err.message);
    throw err;
  } finally {
    resetPending = false;
    paintReset(c.physical);
  }
}
export function mountStationTeachPanel(root) {
  return mountTeachPanel(root, api, sid, operatorMode);
}
export function mountProfileEditor(host, onSaved) {
  return openWorkbench("profile", { host, onSaved }, api, sid);
}
export function stationButton(g, k, caption, parameters) {
  const key = g + "/" + k,
    name = caption || label[key] || readable(k),
    link = specialized[key];
  if (link) {
    const href = link === "launcher" ? "http://127.0.0.1:8772/station" : link;
    return `<a class="action" href="${href}">${esc(name)} →</a>`;
  }
  if (g === "calibration" && ["activate", "restore"].includes(k)) return ""; // Deploying saved extrinsics is a separate maintenance operation.
  return `<button type="button" class="action" ${key === "safety/software-stop" ? "data-station-stop" : ""} data-station-action="${key}" ${parameters ? 'data-parameters="' + esc(JSON.stringify(parameters)) + '"' : ""}>${esc(name)}</button>`;
}
let inFlight = false,
  lastStop = 0;
function report(msg) {
  document.querySelectorAll("[data-station-message]").forEach((el) => {
    el.textContent = msg;
  });
}
async function api(path, body) {
  if (!operatorMode || !sid)
    throw Error("No managed ARX session. Reopen the station panel.");
  let res, value;
  try {
    res = await fetch("/api/hardware/" + path, {
      cache: "no-store",
      ...(body === undefined
        ? {}
        : {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-Console-Request": "1",
              "X-Session-Id": sid,
            },
            body: JSON.stringify(body),
          }),
      signal: AbortSignal.timeout(path === "emergency-stop" ? 6500 : 45000),
    });
    value = await res.json();
  } catch {
    throw Error(
      body === undefined
        ? "Station read failed. Reopen the panel and check Hardware."
        : "No command receipt. " + nextStep("outcome_unknown"),
    );
  }
  if (!res.ok)
    throw Object.assign(
      new Error(
        [value.error, value.next_step || nextStep(value.error)].join(" · "),
      ),
      { httpStatus: res.status },
    );
  return value;
}
let lastStationStop = null,
  uncertainStop = null;
export function observeStationStop(s) {
  const x = s?.diagnosis?.stop;
  if (!s?.online || !x || x.supported !== true) return;
  const receipt = x.receipt?.request_id || null;
  lastStationStop = { session: s.session, receipt };
  if (
    uncertainStop &&
    s.session === uncertainStop.session &&
    x.latched &&
    receipt &&
    receipt !== uncertainStop.receipt &&
    x.receipt?.targets_accepted === true
  ) {
    uncertainStop = null;
    document.querySelector("#station-stop-message").textContent =
      "Software stop latched. Check standstill on site.";
  }
}
async function softwareStop() {
  const baseline = lastStationStop;
  uncertainStop = null;
  const seq = ++lastStop;
  document.querySelector("#details")?.close();
  location.hash = "safety";
  const msg = document.querySelector("#station-stop-message");
  msg.textContent = "Stop requested. Check standstill on site.";
  try {
    const v = await api("emergency-stop", {});
    if (seq !== lastStop) return;
    if (
      !v.latched ||
      !v.receipt?.request_id ||
      v.receipt?.targets_accepted !== true
    )
      uncertainStop = baseline;
    msg.textContent =
      v.latched && v.receipt?.request_id && v.receipt?.targets_accepted === true
        ? "Last stop request accepted. Check standstill and the current latch on site."
        : "Hold not confirmed. Keep clear and use the physical E-stop in an emergency. Check both arm receipts.";
  } catch {
    if (seq === lastStop) uncertainStop = baseline;
    if (seq === lastStop)
      msg.textContent =
        "Stop not confirmed. Keep clear and use the physical E-stop in an emergency. Check the latest stop receipt.";
  }
}
export function initializeStation() {
  document.querySelector(".pill.physical").textContent = "Operator console";
  const bar = document.querySelector("#top .stop");
  bar.disabled = false;
  bar.removeAttribute("data-contract");
  bar.dataset.stationStop = "";
  bar.title = "Request a software stop for both arms";
  bar.querySelector("span").textContent = "Software stop";
  const box = document.createElement("div");
  box.innerHTML =
    '<p id="station-stop-message" class="station-message" role="alert"></p><p data-station-message class="station-message" role="status"></p>';
  document.querySelector("#top").after(box);
  const dialog = document.querySelector("#details");
  const tools = document.createElement("div");
  tools.innerHTML =
    '<button class="action stop" data-station-stop>Software stop</button><p data-station-message class="station-message" role="status"></p>';
  dialog.prepend(tools);
  document.querySelector(".side-bottom").innerHTML =
    '<a class="edition" href="http://127.0.0.1:8772/station">Station maintenance →</a>';
  document.addEventListener(
    "click",
    (ev) => {
      if (ev.target.closest("[data-station-stop]")) {
        ev.preventDefault();
        ev.stopImmediatePropagation();
        void softwareStop();
      }
    },
    true,
  );
}
const need = (v, m) => {
  if (!v) throw Error(m);
  return v;
};
export async function stationCommand(b, c) {
  if (inFlight) return;
  const key = b.dataset.stationAction,
    [g, k] = key.split("/"),
    e = c.physical?.experiment || {},
    d = c.draft,
    m = c.meta;
  const ok = () => ({ confirmed: true }),
    id = e.session_id,
    fields = () => ({
      goal: d.goal.trim(),
      criteria: d.criteria.trim(),
      meta_condition: m.condition,
      meta_library: m.library || null,
    });
  const exp = () => ({
    session_id: need(id, "Reopen the current experiment and check its status."),
  });
  let path,
    body,
    details = false;
  // The review return waits for physical completion. Keep Pause, End and the stop channel usable.
  if (key === "experiment/task-reset" && reviewing(c.physical, true)) {
    b.disabled = true;
    try { await submitReset(c, b); }
    catch (err) { report(err.message || nextStep("outcome_unknown")); }
    finally { paintReset(c.physical); }
    return;
  }
  inFlight = true;
  b.disabled = true;
  report("");
  try {
    if (key === "calibration/reset" || key === "experiment/task-reset") { await submitReset(c, b); return; }
    if (workflows[key]) {
      await openWorkbench(workflows[key], c, api, sid);
      return;
    }
    if (!c.physical?.online)
      throw Error("Station unavailable. Check the connection in Hardware.");
    if (g === "experiment") {
      path = "experiment/" + k;
      if (k === "start" || k === "preview-input") {
        need(
          m.known,
          "Wait for the Meta library list or explicitly choose Without Meta.",
        );
        need(
          m.condition !== "with" || m.library,
          "Select a reference library or choose Without Meta.",
        );
        body = fields();
        if (k === "start") {
          need(
            c.physical.stop_latched === false &&
              !c.physical.paused &&
              !c.physical.busy &&
              !c.physical.faulted &&
              !e.busy &&
              ["left", "right"].every(
                (k) => c.physical.arms?.[k]?.available === true,
              ),
            "Check both arms and clear the reported stop, busy or fault condition in Safety & recovery before starting.",
          );
          need(
            d.goal.trim() && d.criteria.trim(),
            "Enter a task goal and success criteria.",
          );
          need(validExperimentSpeed(d.speed), experimentSpeedError);
          need(Number.isFinite(Number(d.reset)) && Number(d.reset) > 0,
            "Enter a positive reset speed multiplier.");
          if (d.cameras.some(k => k.endsWith(":depth")) && !e.recording_channels?.includes("depth"))
            throw Error("Depth recording is unavailable in this Runtime. Uncheck Depth in Review setup to record Color only, or reload the console software while idle. No experiment was started.");
          const target = need(
            e.fixed_initial_pose?.id,
            "Save a starting pose in Hardware before starting.",
          );
          if (!confirm(`Start this experiment? Both arms and grippers will return to the saved target ${target} before recording the initial scene. Confirm the workcell is clear.`)) return;
          body = {
            ...body,
            ...ok(),
            expected_start_pose: target,
            speed_factor: Number(d.speed),
            reset_speed_multiplier: Number(d.reset),
            record_cameras: [...d.cameras],
          };
        } else {
          path = "experiment/preview";
          body.phase = "generate";
          details = true;
        }
      } else if (k === "pause" || k === "end") {
        body = exp();
        if (
          k === "end" &&
          !confirm("End this experiment? Its record will be kept.")
        )
          return;
      } else if (k === "retry-model") {
        body = {
          ...exp(),
          expected_attempt: e.attempts,
          request_id: need(
            e.model_failure?.request_id,
            "Refresh the failed model request before retrying.",
          ),
        };
      } else if (k === "retry-review")
        body = { ...exp(), expected_attempt: e.attempts };
      else if (k === "retry-initial") {
        path = "experiment/retry-initialization";
        if (
          !confirm(
            "Return to the frozen target, capture the initial scene and continue this run?",
          )
        )
          return;
        body = {
          ...exp(),
          ...ok(),
          expected_retries: e.initialization_retry_count ?? 0,
        };
      } else if (k === "reset-continue" || k === "reset-only") {
        const cont = k === "reset-continue";
        const finalOnly = cont && Number.isInteger(e.maximum_attempts) && e.attempts >= e.maximum_attempts;
        if (cont) {
          if (resetPending || runRequest?.id === id || resetRequest) throw Error("Wait for the reset receipt.");
          const [fresh, pos] = await Promise.all([api("experiment/state"), api("manual-positioning/status")]);
          need(fresh.session_id === id && fresh.attempts === e.attempts && fresh.status === e.status &&
            fresh.busy === false && fresh.reset_authorization_supported && !fresh.review_retry_supported &&
            !fresh.model_failure_blocks_reset && !pos.blocked_reason && pos.teach?.active === false &&
            pos.reset?.session_id === id && pos.reset.kind === "experiment" && pos.reset.available === true,
            "The experiment is not ready to continue. Review the current task status.");
        }
        if (
          !confirm(
            cont
              ? (finalOnly ? "Continue to the final assessment? No new physical attempt will start." : "Return both arms and grippers to the frozen target, capture the scene and continue this experiment? Check the workcell is clear.")
              : "Return both arms to this run’s saved target?",
          )
        )
          return;
        path = cont ? "experiment/authorize-reset" : "experiment/return";
        body = {
          ...exp(),
          ...ok(),
          ...(cont
            ? { expected_attempt: e.attempts, note: b.closest("#task") ? field("task-continuation-note") : field("operator-note") }
            : {}),
        };
      } else if (k === "review-preparation") {
        const fresh = await api("experiment/state");
        need(
          fresh.session_id === id && fresh.review_preparation_token,
          "The review stage changed. Refresh before adjusting the scene.",
        );
        body = {
          ...exp(),
          ...ok(),
          token: fresh.review_preparation_token,
          action: JSON.parse(b.dataset.parameters).action,
        };
        if (!confirm(body.action.startsWith("open_") ? "Open the " + body.action.slice(5) + " gripper now? Check the payload is supported and the gripper is clear. Review will use the frozen images." : "Apply the selected physical preparation to this review?"))
          return;
      } else if (k === "replay") {
        const v =
          c.rec?.versions?.find((v) => v.version === c.version) ||
          c.rec?.versions?.at(-1);
        need(v && c.rec?.session_id, "Select a saved version first.");
        if (
          !confirm(
            "Return to the saved target and physically replay " +
              v.version +
              "?",
          )
        )
          return;
        body = {
          session_id: c.rec.session_id,
          version: v.version,
          ...ok(),
          expected_attempt: c.rec.attempts,
          expected_replays: (c.rec.replays || []).length,
          ...(document.querySelector("[data-replay-depth]")?.checked ? {record_global_depth:true} : {}),
          record_global: !!document.querySelector("[data-replay-camera]")
            ?.checked,
        };
      }
    } else if (g === "safety" || key === "hardware/resume") {
      if (k === "release-stop") {
        path = "emergency-stop/release";
        body = {
          ...ok(),
          expected_stop_id: need(
            c.physical.diagnosis?.stop?.receipt?.request_id,
            "Check the current stop receipt before clearing the latch.",
          ),
        };
      }
      if (k === "enable-controls" || k === "resume") {
        path = "pause";
        body = { paused: false };
      }
      if (k === "cancel-operation") {
        path = "cancel";
        body = {};
      }
      if (k === "prepare-recovery") {
        path = "recovery/prepare";
        body = {};
      }
    } else if (g === "hardware") {
      if (k === "save-pose") {
        if (
          !confirm(
            "Save the current measured arms and grippers as the station starting pose?",
          )
        )
          return;
        path = "experiment/fixed-initial-capture";
        body = ok();
      }
      if (k === "disarm") {
        path = "operator/revoke";
        body = {};
      }
      if (k === "recheck-hold" || k === "acknowledge-parked") {
        path = "manual-positioning/" + k;
        body = {
          ...ok(),
          side: need(
            c.physical.positioning?.teach?.side,
            "Select the affected arm in Manual control.",
          ),
        };
        if (
          !confirm("Have you checked and supported the indicated arm on site?")
        )
          return;
      }
      if (k.startsWith("cal-")) {
        const side = field("grip-side").toLowerCase();
        path =
          "gripper-calibration/" +
          {
            "cal-read": "read",
            "cal-jog": "jog",
            "cal-endpoint": "record",
            "cal-discard": "discard",
          }[k];
        body = { side };
        if (k === "cal-endpoint")
          body.endpoint = field("grip-endpoint").toLowerCase() + "_rad";
        if (k === "cal-jog") {
          const n = field("gripper-delta");
          need(
            n && Number.isFinite(Number(n)),
            "Enter a signed jog in radians.",
          );
          if (!confirm("Jog the " + side + " gripper by " + n + " rad?"))
            return;
          Object.assign(body, {
            delta_rad: Number(n),
            request_id: crypto.randomUUID(),
          });
        }
        details = true;
      }
    } else if (g === "calibration") {
      const batch = c.physical.calibration?.batch?.id,
        side = (
          field("side") ||
          c.physical.cal_details?.teach?.side ||
          ""
        ).toLowerCase();
      const names = {
        "new-batch": "start",
        solve: "preview-solve",
        park: "acknowledge-parked",
      };
      path = "calibration/" + (names[k] || k);
      if (k === "new-batch") {
        if (
          batch &&
          !confirm("Archive the current capture batch and start a new one?")
        )
          return;
        body = {
          board: {
            cols: Number(field("cols")),
            rows: Number(field("rows")),
            square_mm: Number(field("sq")),
            marker_mm: Number(field("marker")),
            dictionary: field("dict"),
            legacy: !!document.querySelector("[data-board-legacy]")?.checked,
          },
        };
      } else {
        body = {
          id: need(
            batch,
            "Start a calibration batch in Board & capture first.",
          ),
        };
        if (k === "solve" && !c.physical.cal_details?.manual_report_save)
          throw Error("Manual saving is unavailable in this Runtime. Solve was not sent.");
        if (k === "save-report") {
          const shown = JSON.parse(b.dataset.parameters);
          if (shown.id !== batch) throw Error("The capture batch changed. Review its results first.");
          body.draft_id = need(shown.draft_id, "Solve and review the errors before saving.");
        }
        if (["capture", "park", "recheck-hold"].includes(k))
          body.side = need(side, "Select the affected arm in Board & capture.");
        if (k === "park" || k === "recheck-hold") {
          if (
            !confirm(
              "Have you checked that the selected arm is supported and parked?",
            )
          )
            return;
          body.confirmed = true;
        }
      }
    } else if (g === "archive") {
      const ids = [...c.selected];
      if (k === "summary") {
        const note = prompt("Operator summary", c.rec?.operator_summary || "");
        if (note === null) return;
        path = "experiment/summary";
        body = { session_id: c.recordId, summary: note };
      } else {
        need(ids.length, "Select at least one run in Run history.");
        path = "experiment/records-" + (k === "delete" ? "delete-many" : "tag");
        body = { ids, ...ok() };
        if (
          k === "delete" &&
          !confirm(
            "Permanently delete " +
              ids.length +
              " selected experiment records and their media?",
          )
        )
          return;
        if (k === "tag")
          body.tags = field("tags")
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean);
      }
    } else if (g === "library") {
      if (k === "save-preset") {
        need(validExperimentSpeed(d.speed), experimentSpeedError);
        path = "experiment/presets";
        body = {
          name: field("preset-name"),
          goal: d.goal,
          criteria: d.criteria,
          skills: m.library,
          speed: Number(d.speed),
          reset_speed_multiplier: Number(d.reset),
          record: d.cameras.join(","),
        };
      }
      if (k === "test-api") {
        path = "experiment/test-api";
        body = {
          profile_id: need(
            c.profileId,
            "Select a saved model profile before testing its connection.",
          ),
        };
        details = true;
      }
      if (k === "import-skills") {
        const files = [...(document.querySelector("#refs")?.files || [])];
        need(
          files.length,
          "Select Markdown files or one ZIP in Reference material.",
        );
        path = "experiment/skills";
        if (
          files.length === 1 &&
          files[0].name.toLowerCase().endsWith(".zip")
        ) {
          need(
            files[0].size <= 8 * 1024 * 1024,
            "Choose a ZIP no larger than 8 MiB.",
          );
          const buf = new Uint8Array(await files[0].arrayBuffer());
          let str = "";
          for (let i = 0; i < buf.length; i += 32768)
            str += String.fromCharCode(...buf.subarray(i, i + 32768));
          body = {
            name: files[0].name.slice(0, -4),
            archive_base64: btoa(str),
          };
        } else {
          need(
            files.every((f) => /\.md$/i.test(f.name) && f.size <= 262144) &&
              files.length <= 400 &&
              files.reduce((s, f) => s + f.size, 0) <= 24 * 1024 * 1024,
            "Choose Markdown files within the library size limits or one ZIP.",
          );
          body = {
            markdown_files: await Promise.all(
              files.map(async (f) => ({
                name: f.name,
                content: await f.text(),
              })),
            ),
          };
        }
      }
      if (k === "remove-skills" || k === "select-skills") {
        const name = field("reference-library");
        need(name, "Select a reference library first.");
        path =
          "experiment/" +
          (k === "remove-skills" ? "skills-remove" : "skills-select");
        body = { name };
        if (k === "remove-skills") {
          if (!confirm("Remove reference library " + name + "?")) return;
          body.confirmed = true;
        }
      }
    } else if (key === "tools/cap-pause") {
      path = "cap/pause";
      body = {};
    } else if (key === "tools/call") {
      path = "operator/call";
      const op = field("method");
      need(op, "Select a public API operation.");
      let args;
      try {
        args = JSON.parse(document.querySelector("#arguments").value);
      } catch {
        throw Error("Enter a valid JSON arguments object.");
      }
      if (!confirm("Submit " + op + " to the installed Runtime?")) return;
      body = {
        operation: op,
        arguments: args,
        request_id: crypto.randomUUID(),
      };
      details = true;
    }
    need(
      path && body,
      "No station action was sent. Reopen the relevant workspace and check the available controls.",
    );
    const result = await api(path, body);
    if (details) c.modal(readable(k) + " receipt", c.pre(result));
    else {
      document.querySelector("#details")?.close();
      report(
        key === "experiment/review-preparation" ? (result?.command_completed === true ? "Command completed. Check the physical scene. Review uses the frozen images." : "Command unconfirmed. Inspect the workcell and the receipt.")
          : key === "calibration/solve" ? "Solved. Review the errors and click Save calibration result to keep this report."
          : key === "calibration/save-report" ? "Calibration result saved. Active station calibration is unchanged."
          : result?.id
          ? "Request submitted. Check the operation receipt in Safety & recovery."
          : "Request accepted. Check the updated station state.",
      );
    }
    await c.refresh();
  } catch (err) {
    report(err.message || nextStep("outcome_unknown"));
  } finally {
    inFlight = false;
    if (key === "calibration/reset" || key === "experiment/task-reset") paintReset(c.physical);
    else b.disabled = false;
  }
}
