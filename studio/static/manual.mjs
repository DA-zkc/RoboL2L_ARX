import { nextStep } from "./manual-errors.mjs";
// Shared manual workspace. The preview intentionally supplies no write transport.
const esc = (v) =>
  String(v ?? "—").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const num = (v, n = 1) => (Number.isFinite(v) ? v.toFixed(n) : "—");
const tabs = {
  gripper: "Gripper",
  guide: "Guidance",
  joint: "Joint",
  pose: "Pose",
  reset: "Reset",
};
const btn = (a, text, primary = false) =>
  `<button type="button" data-man-act="${a}" class="mc-button ${primary ? "mc-primary" : ""}">${text}</button>`;
const input = (k, label, val = "", extra = "") =>
  `<label>${label}<input type="number" step="any" data-man-input="${k}" value="${esc(val)}" ${extra}></label>`;
export function manualWorkspace(root, transport = null, initial = "gripper") {
  let s = {},
    side = "left",
    tab = tabs[initial] ? initial : "gripper",
    plan = null,
    notice = "",
    pending = false,
    scope = "",
    mode = "",
    edit = 0,
    fixedSpeed = "0.3",
    lastOwner = "",
    lastStop;
  const query = (q) => root.querySelector(q),
    each = (q, fn) => root.querySelectorAll(q).forEach(fn);
  const emptyDraft = () => ({ percent: "", joint: 1, delta: 0 });
  const draft = { left: emptyDraft(), right: emptyDraft() };
  const arm = () => s.arms?.[side] || {},
    pose = () => s.pose_details?.end_effector_poses?.[side];
  root.innerHTML = `<div class="mc-access"><span data-authority></span><span data-owner></span></div>
 <div class="mc-sides" role="group" aria-label="Selected arm"><button data-side="left">Left arm</button><button data-side="right">Right arm</button></div>
 <div class="mc-tabs" role="group" aria-label="Manual operation">${Object.entries(
   tabs,
 )
   .map(([k, v]) => `<button data-mode="${k}">${v}</button>`)
   .join("")}</div>
 <div class="mc-form"></div><div class="mc-result" role="status"></div>
 <details class="mc-readings"><summary>Measured state</summary><div data-measurements></div></details>`;
  function clear() {
    edit++;
    plan = null;
    notice = "";
  }
  function form() {
    const d = draft[side];
    const stop = s.stop?.latched === true;
    if (tab === "gripper")
      return stop
        ? `<h2>Release gripper</h2><p>Support the object before opening the ${side} gripper.</p>${btn("stop_open", "Open " + side + " gripper", true)}`
        : `<div class="mc-line"><h2>Gripper opening</h2><span data-opening></span></div><div class="mc-opening"><input aria-label="Opening slider" type="range" min="0" max="100" step="1" data-man-input="range" value="${esc(d.percent)}">${input("percent", "Target (%)", d.percent, 'min="0" max="100"')}</div><div class="mc-scale"><span>Closed · 0%</span><span>Open · 100%</span></div><div class="mc-actions">${btn("gripper", "Apply opening", true)}${btn("open", "Open fully")}</div>`;
    if (tab === "guide")
      return `<h2>Hand guidance</h2><p>Support the selected arm. Choose Hold position when finished.</p><div class="mc-line" data-teach></div>${stop ? input("delay", "Countdown (s)", d.delay ?? 5, 'min="0"') : ""}<div class="mc-actions">${btn(stop ? "stop_guide" : "guide", "Guide " + side + " arm", true)}${btn(stop ? "stop_hold" : "hold", "Hold position")}</div>`;
    if (tab === "joint")
      return `<h2>Joint adjustment</h2><div class="mc-fields"><label>Joint<select aria-label="Joint" data-man-input="joint">${[1, 2, 3, 4, 5, 6].map((j) => `<option ${d.joint == j ? "selected" : ""} value="${j}">J${j}</option>`).join("")}</select></label>${input("delta", "Relative change (°)", d.delta)}</div><p data-goal></p>${planControls()}`;
    if (tab === "pose") {
      const p = d.pose || {};
      return `<div class="mc-line"><h2>Target pose</h2>${btn("copy", "Use measured pose")}</div><p data-frame></p><div class="mc-fields mc-xyz">${["x", "y", "z"].map((k) => input(k, k.toUpperCase() + " (m)", p[k])).join("")}</div><div class="mc-fields mc-quat">${["qw", "qx", "qy", "qz"].map((k) => input(k, k.toUpperCase(), p[k])).join("")}</div>${planControls()}`;
    }
    return `<h2>Return to start</h2><p data-reset></p>${s.reset === "fixed" ? input("resetSpeed", "Return speed multiplier", fixedSpeed, 'min="0"') : s.reset === "experiment" && Number.isFinite(s.reset_speed) ? `<p>Experiment return speed · ${esc(s.reset_speed)} ×</p>` : ""}${btn("reset", "Reset only", true)}<p data-last-return></p>`;
  }
  function planControls() {
    return `<details class="mc-options"><summary>Plan settings</summary>${input("speed", "Speed factor (0–1)", draft[side].speed ?? "", 'min="0" max="1" placeholder="Station default"')}</details><div class="mc-actions">${btn("plan", "Plan movement", true)}${btn("execute", "Execute plan")}</div><div data-plan-summary></div>`;
  }
  function paint(rebuild = false) {
    const stop = s.stop?.latched === true,
      key = [side, tab, stop, s.reset, s.reset_speed].join("/");
    if (key !== mode || rebuild) {
      mode = key;
      query(".mc-form").innerHTML = form();
    }
    const own = s.mine === true,
      online = s.online === true,
      real = !!transport && s.enabled === true && online,
      teach = s.teach || {},
      active = !!teach.active;
    const working = s.busy === true,
      clear =
        real &&
        own &&
        !working &&
        !active &&
        s.stop?.latched === false &&
        !s.paused &&
        !s.faulted &&
        ["left", "right"].every((k) => s.arms?.[k]?.available === true);
    const row = s.stop?.manual_override?.arms?.[side] || {};
    const stoppedManual =
      real &&
      stop &&
      s.stop?.receipt?.targets_accepted === true &&
      s.stop?.receipt?.request_id &&
      s.stop?.manual_override?.version >= 1 &&
      s.arms?.[side]?.available === true;
    query("[data-authority]").textContent = !online
      ? "Runtime unavailable"
      : !real
        ? "Read-only preview"
        : own
          ? working && !active
            ? "Waiting for active operation"
            : "You have control"
          : s.owned
            ? "Another operator has control"
            : "Automatic dispatch";
    const owner = own
      ? (s.paused && !stop ? btn("restore", "Restore controls") : "") +
        btn("release", "Return control")
      : btn(
          s.owned ? "replace" : "take",
          s.owned ? "Take control here" : "Take control",
        );
    if (lastOwner !== owner) {
      lastOwner = owner;
      query("[data-owner]").innerHTML = owner;
    }
    each("[data-side]", (el) =>
      el.setAttribute("aria-pressed", String(el.dataset.side === side)),
    );
    each("[data-mode]", (el) =>
      el.setAttribute("aria-pressed", String(el.dataset.mode === tab)),
    );
    const measured = arm(),
      p = pose(),
      j = Number(draft[side].joint),
      rad = measured.positions_rad?.[j - 1],
      deg = Number.isFinite(rad) ? (rad * 180) / Math.PI : null;
    const write = (q, t) => {
      const el = query(q);
      if (el && el.textContent !== t) el.textContent = t;
    };
    write(
      "[data-opening]",
      "Measured " +
        (Number.isFinite(measured.gripper)
          ? num(measured.gripper * 100) + "%"
          : "—"),
    );
    write(
      "[data-goal]",
      Number.isFinite(deg) && draft[side].delta !== ""
        ? `J${j} · ${num(deg)}° measured → ${num(deg + Number(draft[side].delta))}° target`
        : "Measured joint position unavailable",
    );
    write(
      "[data-frame]",
      p?.frame ? "Reference frame · " + p.frame : "Reference frame unavailable",
    );
    const guideData = stop ? row : teach;
    write(
      "[data-teach]",
      guideData.phase === "countdown" && Number.isFinite(guideData.countdown_s)
        ? "Countdown · " + Math.ceil(guideData.countdown_s) + " s"
        : guideData.phase || "No guidance reported",
    );
    write(
      "[data-reset]",
      s.reset === "experiment"
        ? "Recorded experiment target · arms and grippers. No next attempt."
        : s.reset === "fixed"
          ? "Saved station pose · arms and grippers. No experiment starts."
          : "No verified reset target.",
    );
    write(
      "[data-plan-summary]",
      plan
        ? `Native plan · ${num(plan.duration_s, 2)} s · ${plan.collision_checked === true ? "arm-to-arm samples checked · surroundings unchecked" : "collision check unavailable or not run"}`
        : "",
    );
    const last = s.last_return?.command_completed;
    write(
      "[data-last-return]",
      typeof last === "boolean"
        ? last
          ? "Last reset command completed. Check the scene."
          : "Last reset was not confirmed. Inspect the run record."
        : "",
    );
    const holdButton = query(
      '[data-man-act="hold"],[data-man-act="stop_hold"]',
    );
    if (holdButton)
      holdButton.textContent =
        guideData.phase === "countdown" ? "Cancel countdown" : "Hold position";
    const job = s.job,
      msg =
        notice ||
        (["error", "interrupted"].includes(teach.phase) && teach.error
          ? teach.error + " · " + nextStep(teach.error)
          : "") ||
        (teach.active && teach.side
          ? "Hand guidance · " + teach.side + " arm"
          : "") ||
        (job
          ? [
              job.operation,
              job.status,
              job.ok === false ? "Unsuccessful" : "",
              job.error,
              job.error ||
              job.ok === false ||
              ["error", "failed", "interrupted"].includes(job.status)
                ? nextStep(job.error_code || job.error || "outcome_unknown")
                : "",
            ]
              .filter(Boolean)
              .join(" · ")
          : s.receipt || "");
    write(".mc-result", msg);
    const state = (measured.positions_rad || [])
      .map(
        (r, i) =>
          `<div><span>J${i + 1}</span><b>${num((r * 180) / Math.PI)}°</b></div>`,
      )
      .join("");
    const when = measured.pose_at
      ? new Date(measured.pose_at * 1000).toLocaleTimeString("en-GB")
      : "Unavailable";
    const readings = `<div class="mc-encoders">${state}</div><p>Last sample · ${esc(when)} · ${esc(p?.frame || "Frame unavailable")}</p>${btn("read", "Refresh encoders")}`;
    const data = query("[data-measurements]");
    if (data.innerHTML !== readings) data.innerHTML = readings;
    each("[data-man-act]", (b) => {
      const a = b.dataset.manAct,
        allow = {
          copy: !!p && online,
          take: real && !own,
          replace: real && !own,
          release: real && own && !working && !active,
          read: clear,
          restore:
            real &&
            own &&
            s.paused &&
            !working &&
            !active &&
            !s.faulted &&
            s.stop?.latched === false,
          open: clear,
          gripper:
            clear &&
            valid("percent") &&
            Number(draft[side].percent) >= 0 &&
            Number(draft[side].percent) <= 100,
          guide: clear,
          hold: real && own && active && teach.side === side,
          reset:
            clear &&
            !!s.reset &&
            (s.reset !== "fixed" ||
              (Number.isFinite(Number(fixedSpeed)) && Number(fixedSpeed) > 0)),
          plan: clear && argsForPlan() !== null,
          execute: clear && !!plan,
          stop_open: stoppedManual,
          stop_hold: stoppedManual,
          stop_guide:
            stoppedManual &&
            draft[side].delay !== "" &&
            Number(draft[side].delay ?? 5) >= 0 &&
            !["countdown", "drag"].includes(row.phase),
        };
      b.disabled = pending || !allow[a];
      b.title =
        b.disabled && !real && a !== "copy"
          ? "Physical commands are locked on this port"
          : "";
    });
  }
  function valid(k) {
    const v = draft[side][k];
    return v !== "" && Number.isFinite(Number(v));
  }
  function argsForPlan() {
    const d = draft[side];
    const opt =
      d.speed === "" || d.speed == null ? {} : { speed: Number(d.speed) };
    if ("speed" in opt && !(opt.speed > 0 && opt.speed <= 1)) return null;
    if (tab === "joint")
      return valid("delta") && Number(d.delta) !== 0
        ? { side, joint: Number(d.joint), delta_deg: Number(d.delta), ...opt }
        : null;
    if (tab !== "pose" || !pose()?.frame || d.frame !== pose().frame)
      return null;
    const keys = ["x", "y", "z", "qw", "qx", "qy", "qz"],
      a = keys.map((k) => d.pose?.[k]);
    if (
      a.some((v) => v === undefined || v === "" || !Number.isFinite(Number(v)))
    )
      return null;
    return {
      side,
      frame: d.frame,
      xyz: a.slice(0, 3).map(Number),
      wxyz: a.slice(3).map(Number),
      ...opt,
    };
  }
  root.addEventListener("input", (ev) => {
    const k = ev.target.dataset.manInput;
    if (!k) return;
    const d = draft[side],
      v = ev.target.value;
    clear();
    if (k === "resetSpeed") fixedSpeed = v;
    else if (k === "range" || k === "percent") {
      d.editedPercent = true;
      d.percent = v;
      query(
        '[data-man-input="' + (k === "range" ? "percent" : "range") + '"]',
      ).value = v;
    } else if (k === "joint" || k === "delta" || k === "speed" || k === "delay")
      d[k] = v;
    else {
      (d.pose ||= {})[k] = v;
      d.frame = pose()?.frame;
    }
    paint();
  });
  root.addEventListener("click", async (ev) => {
    const b = ev.target.closest("button");
    if (!b || b.disabled) return;
    if (b.dataset.side || b.dataset.mode) {
      side = b.dataset.side || side;
      tab = b.dataset.mode || tab;
      clear();
      paint();
      return;
    }
    const a = b.dataset.manAct;
    if (!a || pending) return;
    if (a === "copy") {
      const p = pose();
      if (!p) return;
      clear();
      const vals = [...(p.position || []), ...(p.quaternion_wxyz || [])];
      if (vals.length !== 7) return;
      draft[side].pose = Object.fromEntries(
        ["x", "y", "z", "qw", "qx", "qy", "qz"].map((k, i) => [k, vals[i]]),
      );
      draft[side].frame = p.frame;
      paint(true);
      return;
    }
    if (!transport) return;
    let cmd = a,
      args = {};
    if (a === "take" || a === "replace") {
      cmd = "take";
      args = { replace: a === "replace" };
    }
    if (a === "open") {
      cmd = "gripper";
      args = { side, percent: 100 };
    }
    if (a === "gripper") args = { side, percent: Number(draft[side].percent) };
    if (a === "guide" || a === "hold") args = { side };
    if (a.startsWith("stop_"))
      args = {
        side,
        expected_stop_id: s.stop?.receipt?.request_id,
        ...(a === "stop_guide"
          ? { delay_s: Number(draft[side].delay ?? 5) }
          : {}),
      };
    if (a === "plan") {
      cmd = tab === "joint" ? "plan_joint" : "plan_pose";
      args = argsForPlan();
      if (!args) return;
    }
    if (a === "execute") args = { side, plan: plan?.plan };
    if (a === "reset")
      args =
        s.reset === "experiment"
          ? { target: "experiment" }
          : { target: s.fixed, speed_multiplier: Number(fixedSpeed) };
    pending = true;
    const requestEdit = edit;
    plan = null;
    notice = "Submitting…";
    paint();
    try {
      const reply = await transport(cmd, args, s);
      if (edit === requestEdit && a === "plan" && reply?.plan) plan = reply;
      notice = "";
    } catch (e) {
      notice = e.message || "Request not confirmed. Check station status.";
    } finally {
      pending = false;
      paint();
    }
  });
  return {
    update(next) {
      const id = [next?.session, next?.run, next?.epoch].join("/");
      const changed = id !== scope;
      if (changed) {
        scope = id;
        clear();
        fixedSpeed = "0.3";
        for (const k of ["left", "right"]) draft[k] = emptyDraft();
      }
      if (
        lastStop !== next?.stop?.latched ||
        next?.faulted ||
        next?.paused ||
        next?.online !== true ||
        (!next?.mine && s.mine)
      )
        plan = null;
      let seed = false;
      for (const k of ["left", "right"]) {
        const d = draft[k],
          g = next?.arms?.[k]?.gripper;
        if (!d.editedPercent && Number.isFinite(g)) {
          d.percent = Math.round(g * 100);
          d.editedPercent = true;
          if (k === side) seed = true;
        }
      }
      lastStop = next?.stop?.latched;
      s = next || {};
      paint(seed || changed);
    },
    select(t) {
      if (tabs[t]) {
        tab = t;
        clear();
        paint();
      }
    },
    get section() {
      return tab;
    },
  };
}
