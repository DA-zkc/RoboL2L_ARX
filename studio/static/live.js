import "./assets/recording-playback.mjs";
import { sampleGuidance, sampleProgress } from "./assets/calibration-progress.mjs";
import { profileDisplayName } from "./assets/station-workbench.mjs";
import { cameraGrid } from "./assets/camera-grid.mjs";
import { mountNativeManual } from "./manual-host.mjs";
import {
  stationCommand,
  stationButton,
  initializeStation,
  mountProfileEditor,
  mountStationTeachPanel,
  paintReset,
  resetTaskBlocked,
  validExperimentSpeed,
  experimentSpeedError,
  observeStationStop,
  operatorMode,
  metaSetup,
} from "./station.mjs";
import { nextStep } from "./manual-errors.mjs";
import { manualWorkspace } from "./manual.mjs";
import { activityMonitor } from "./agent-activity.mjs";
import { recoveryState, critical, deviceProblem } from "./recovery.mjs";
const updateAgentActivity = activityMonitor();
let agentActivity = null;
const $ = (s) => document.querySelector(s);
const E = (v) =>
  String(v ?? "—").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const title = (x) =>
  String(x ?? "Unknown")
    .replace(/[_-]/g, " ")
    .replace(/^./, (c) => c.toUpperCase());
const fmt = (t) =>
  Number.isFinite(t)
    ? new Date(t * 1000).toLocaleString("en-GB", { hour12: false })
    : "Unknown";
const ic = (n) =>
  `<svg class="ic" aria-hidden="true"><use href="/assets/icons.svg#${n}"></use></svg>`;
const row = (a, b) =>
  `<div class="datum"><span>${E(a)}</span><strong>${E(b)}</strong></div>`;
const pre = (x) =>
  `<pre>${E(typeof x === "string" ? x : JSON.stringify(x, null, 2))}</pre>`;
const fold = (k, html) =>
  `<details><summary>${E(k)}</summary>${html}</details>`;
const group = (k, html) =>
  `<section class="group"><h2>${E(k)}</h2>${html}</section>`;
const empty = (t) => `<p class="empty">${E(t)}</p>`;
const human = (v) => (v == null ? "Unknown" : v ? "Yes" : "No");
const table = (head, rows) =>
  `<div class="tablewrap"><table><thead><tr>${head.map((x) => `<th>${E(x)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((x) => `<td>${E(x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
const rooms = {
  desk: ["Experiment desk", "flask-conical", "Workspace"],
  manual: ["Manual control", "sliders-horizontal", "Workspace"],
  history: ["Run history", "history", "Workspace"],
  hardware: ["Hardware", "cable", "Station"],
  calibration: ["Calibration", "calibration-board", "Station"],
  safety: ["Safety & recovery", "shield", "Station"],
  library: ["Tasks & models", "layers", "Workbench"],
  tools: ["Advanced tools", "wrench", "Workbench"],
};
const names = {
  global: "Global",
  left_wrist: "Left wrist",
  right_wrist: "Right wrist",
};
const grids = cameraGrid(names);
let page = "",
  physical = null,
  manifest = [],
  role = "global",
  kind = "rgb",
  gen = 0,
  shown = null,
  frameJob = 0,
  stateJob = 0,
  viewKey = "",
  tab = "versions",
  rev = "",
  version = "",
  recordId = "",
  rec = null,
  recTime = 0,
  recTicket = 0,
  aux = {},
  auxPoll = 0,
  historyChosen = "",
  watch = "",
  capTurn = null,
  setupTab = "tasks",
  toolTab = "motion";
const locked = (g, k, caption, parameters) => {
  if (operatorMode) return stationButton(g, k, caption, parameters);
  const m = manifest.find((x) => x.path.endsWith("/" + g + "/" + k));
  return `<button class="locked" type="button" disabled ${parameters ? `data-parameters="${E(JSON.stringify(parameters))}"` : ""} data-contract="/api/live/commands/${E(g)}/${E(k)}" title="Physical writes are disabled on this preview">${E(caption || m?.label || title(k))}</button>`;
};
const many = (g, keys) =>
  `<div class="actions">${keys
    .split(" ")
    .map((k) => locked(g, k))
    .join("")}</div>`;
const action = (id, caption) =>
  `<button class="action" type="button" data-action="${id}">${E(caption)}</button>`;
const field = (key, label, v = "", type = "text") =>
  `<label>${E(label)}<input data-field="${key}" type="${type}" ${type === "number" ? 'step="any"' : ""} value="${E(v)}"></label>`;
const choices = (key, label, values, value) =>
  `<label>${E(label)}<select data-field="${key}">${values.map((x) => `<option${x === value ? " selected" : ""}>${E(x)}</option>`).join("")}</select></label>`;
const seg = (key, items, now) =>
  `<div class="switches" role="group" aria-label="${E(key)}">${items.map(([id, l]) => `<button data-${key}="${E(id)}" aria-pressed="${id === now}">${E(l)}</button>`).join("")}</div>`;
function cached(k, fallback) {
  try {
    return JSON.parse(localStorage.getItem("arx.desk.v2." + k)) ?? fallback;
  } catch {
    return fallback;
  }
}
function save(k, v) {
  try {
    localStorage.setItem("arx.desk.v2." + k, JSON.stringify(v));
    return true;
  } catch {
    return false;
  }
}
let draft = cached("draft", {
  goal: "",
  criteria: "",
  speed: "1",
  reset: "0.3",
  cameras: [],
});
function slot(id, html) {
  const el = document.getElementById(id);
  if (!el || el._markup === html) return;
  const fieldsBefore = new Map(
    [...el.querySelectorAll("[data-field]")]
      .filter((n) => n.dataset.changed)
      .map((n) => [n.dataset.field, n.value]),
  );
  const focused = el.contains(document.activeElement)
    ? document.activeElement?.dataset?.field
    : null;
  const opens = [...el.querySelectorAll("details[open]")].map(
    (d) => d.querySelector("summary")?.textContent,
  );
  el.innerHTML = html;
  el._markup = html;
  el.querySelectorAll("[data-field]").forEach((n) => {
    if (fieldsBefore.has(n.dataset.field)) {
      n.value = fieldsBefore.get(n.dataset.field);
      n.dataset.changed = "1";
    }
    if (focused === n.dataset.field) n.focus({ preventScroll: true });
  });
  el.querySelectorAll("details").forEach((d) => {
    if (opens.includes(d.querySelector("summary")?.textContent)) d.open = true;
  });
}
async function read(path) {
  const r = await fetch("/api/live/" + path, {
    cache: "no-store",
    signal: AbortSignal.timeout(12000),
  });
  if (!r.ok) throw Error("Read unavailable");
  return r.json();
}
function camera() {
  return `<section class="camera"><div class="camtools"><h2>Workcell view</h2><button class="viewall" type="button" data-action="mosaic" aria-label="View all cameras">${ic("grid-2x2")} All views</button><label>Channel <select id="kind"><option value="rgb">Color</option><option value="depth">Depth</option></select></label></div><div class="screen"><img id="frame" alt="" hidden><span id="empty">Waiting for a physical frame</span><button class="expand" data-action="expand" aria-label="Enlarge camera view">${ic("focus")}</button></div><div class="camfoot"><div id="roles">${Object.entries(
    names,
  )
    .map(([k, v]) => `<button data-role="${k}">${v}</button>`)
    .join("")}</div><small id="camMeta"></small></div></section>`;
}
function dropCam(msg = "Waiting for a physical frame") {
  gen++;
  const el = $("#frame");
  if (el) {
    el.hidden = true;
    el.removeAttribute("src");
    $("#empty").hidden = false;
    $("#empty").textContent = msg;
  }
  if (shown) {
    URL.revokeObjectURL(shown);
    shown = null;
  }
}
function camInfo() {
  if (!$("#frame")) return;
  $("#kind").value = kind;
  $("#frame").alt = names[role] + " " + kind + " camera";
  document
    .querySelectorAll("[data-role]")
    .forEach((x) =>
      x.setAttribute("aria-pressed", String(x.dataset.role === role)),
    );
  $("#camMeta").textContent = physical?.cameras?.[role]?.serial || "Unverified";
  if (!physical?.cameras?.[role]?.available)
    dropCam("Camera unavailable. Check its connection in Hardware.");
}
async function frames() {
  if (
    document.hidden ||
    !$("#frame") ||
    !physical?.online ||
    !physical.cameras[role]?.available
  )
    return;
  const n = gen,
    j = ++frameJob;
  try {
    const r = await fetch(`/api/live/frame/${role}/${kind}`, {
      signal: AbortSignal.timeout(5000),
      cache: "no-store",
    });
    if (!r.ok) throw Error();
    const url = URL.createObjectURL(await r.blob());
    const img = new Image();
    img.src = url;
    try {
      await img.decode();
    } catch (err) {
      URL.revokeObjectURL(url);
      throw err;
    }
    if (n !== gen || j !== frameJob) {
      URL.revokeObjectURL(url);
      return;
    }
    const old = shown;
    shown = url;
    $("#frame").src = url;
    $("#frame").hidden = false;
    $("#empty").hidden = true;
    if (old) URL.revokeObjectURL(old);
  } catch {
    if (n === gen && j === frameJob)
      dropCam("Frame unavailable. Check this feed in Hardware.");
  }
}
function navigate() {
  dropCam();
  const [room, section] = location.hash.slice(1).split("/");
  const oldRoom = {
    "experiment-panel": "desk",
    "observe-panel": "hardware",
    "motion-panel": "tools/motion",
    "perception-panel": "tools/perception",
    "cap-panel": "tools/agent",
  };
  if (Object.hasOwn(oldRoom, room)) {
    location.replace("#" + oldRoom[room]);
    return;
  }
  page = room;
  manualInitial = section || "gripper";
  if (page === "calibration" && ["status", "board", "view"].includes(section))
    calPane = section === "view" ? "status" : section;
  if (
    page === "tools" &&
    ["api", "motion", "perception", "agent", "evidence"].includes(section)
  )
    toolTab = section;
  if (page === "library" && ["tasks", "models", "refs"].includes(section))
    setupTab = section;
  if (!Object.hasOwn(rooms, page)) page = "desk";
  $("#shell").classList.remove("show-menu");
  document.title = rooms[page][0] + " · ARX Studio";
  $("#crumb").textContent = rooms[page][0];
  let label = "";
  $("#nav").innerHTML = Object.entries(rooms)
    .map(([k, [l, i, g]]) => {
      const h = g !== label ? `<div class="nav-group">${g}</div>` : "";
      label = g;
      return (
        h +
        `<a class="navitem" href="#${k}" ${page === k ? 'aria-current="page"' : ""}>${ic(i)}${l}</a>`
      );
    })
    .join("");
  $("#main").innerHTML =
    `<div class="pageintro"><div class="eyebrow">ARX X5 &nbsp; / &nbsp; ${rooms[page][2]}</div><h1>${rooms[page][0]}</h1><span id="connection" role="status"></span></div><div id="alert"></div><div id="operator-guide" role="region" aria-label="Operator guidance" tabindex="-1"></div><div id="agent-notice" role="status" aria-live="polite"></div><div id="body"></div>`;
  viewKey = "";
  recTicket++;
  auxPoll = 0;
  paint();
  loadExtras(true);
}
$("#details").addEventListener("close", () => {
  runDialog = null;
  traceView = null;
  traceTicket++;
  $("#modal-body").replaceChildren();
  grids.sync(physical, kind);
});
function flags(s) {
  if (!s?.online) return ["No verified physical data"];
  const d = s.diagnosis || {},
    a = [];
  if (s.stop_latched) a.push("Software stop latched");
  if (s.faulted || d.robot?.native_fault) a.push("Runtime or controller fault");
  if (d.health?.recovery_requires_inspection) a.push("Inspection required");
  if (d.health?.data_fault) a.push("Device read fault");
  if (Object.values(d.robot?.can || {}).some((x) => x.up === false))
    a.push("CAN link down");
  if (s.stop_latched == null) a.push("Stop state unknown");
  if (d.robot?.client_lost || d.robot?.stale)
    a.push("Robot feedback unavailable");
  for (const [k, r] of Object.entries(s.arms))
    if (!r.available) a.push(title(k) + " arm unavailable");
  for (const [k, r] of Object.entries(s.cameras))
    if (!r.available) a.push(names[k] + " camera unavailable");
  for (const k of ["left", "right"])
    if (d.arms?.[k]?.fault) a.push(title(k) + " arm fault");
  if (d.robot?.thermal_alerts?.length) a.push("Motor temperature warning");
  return a;
}
let guidedPowerSession = null;
let previousSample = false,
  lastCritical = "",
  manualInitial = "gripper",
  manualDesk = null;
const consoleLink = operatorMode
  ? '<a class="textlink" href="#safety">Safety &amp; recovery →</a>'
  : '<a class="textlink" href="http://127.0.0.1:8772/panel#desk" target="_blank" rel="noopener noreferrer">Authorized console →</a>';
const steps = {
  attention: [
    "Station needs attention",
    "Review the reported device issue before starting.",
  ],
  ready: ["Station ready", "No current stop or device fault reported."],
  telemetry: [
    "Experiment status unavailable",
    "Check the authorized experiment console before preparing another run.",
  ],
  offline: [
    "Runtime unavailable",
    "Check the workcell on site. Use the physical E-stop if there is danger.",
  ],
  unknown: [
    "Stop state unknown",
    "Check the physical stop on site before recovery.",
  ],
  unconfirmed: [
    "Hold not confirmed",
    "Keep clear. Check the stop receipts for both arms.",
  ],
  latched: [
    "Software stop latched",
    "Check standstill on site before using manual takeover.",
  ],
  takeover: [
    "Manual takeover in progress",
    "Hold the guided arm before clearing the stop.",
  ],
  fault: [
    "Device inspection required",
    "Inspect the interrupted action and the affected device.",
  ],
  paused: [
    "Controls paused",
    "Restoring controls leaves the experiment paused.",
  ],
  running: [
    "Automatic dispatch active",
    "Take control and wait for the current operation to finish.",
  ],
  model: [
    "Model request needs attention",
    "Check the model profile. A generation retry requires the original scene.",
  ],
  initial: [
    "Initial capture needs attention",
    "Check camera views and the saved pose before retrying.",
  ],
  returning: ["Returning to the start pose", "Wait for the return receipt."],
  guiding: ["Hand guidance active", "Hold the guided arm before resetting."],
  scene: [
    "Scene correction",
    "Choose manual adjustment, reset only, or explicit continuation.",
  ],
  "run-error": [
    "Inspect the interrupted run",
    "Check the last execution receipt before choosing a recovery action.",
  ],
  "review-preparation": [
    "Review preparation available",
    "The Runtime permits gripper release or return to the frozen target.",
  ],
};
const routineStep = k => ["scene", "running", "guiding", "returning", "review-preparation"].includes(k);
function guideStrip(s, k) {
  if (!steps[k]) return "";
  if (page === "desk" && k === "scene" && active(s?.experiment))
    return `<div class="guide-strip" data-guide="scene"><strong>${E(steps[k][0])}</strong><span>Use the reset controls in the task panel.</span></div>`;
  if (routineStep(k))
    return `<div class="guide-strip" data-guide="${E(k)}"><strong>${E(steps[k][0])}</strong>${page === "desk" ? "<span>Scene controls are in the task panel.</span>" : '<a href="#desk">Experiment desk →</a>'}</div>`;
  return `<div class="guide-strip" data-guide="${k}" data-critical="${critical(k)}"><strong>${E(steps[k][0])}</strong><a href="#safety">View next step →</a></div>`;
}
function safetyStep(s, k) {
  const e = s?.experiment || {},
    pos = s?.positioning,
    stop = s?.diagnosis?.stop || {};
  const jump = (mode, text) =>
    `<a class="action" href="#manual/${mode}">${text} →</a>`;
  let actions = "";
  if (k === "attention")
    actions =
      flags(s)
        .map((x) => `<span>${E(x)}</span>`)
        .join(" · ") +
      ' <a class="action" href="#hardware">Inspect hardware →</a>';
  if (k === "unconfirmed")
    actions =
      Object.entries({ left: "Left", right: "Right" })
        .map(([side, label]) => {
          const a = stop.receipt?.per_arm?.[side] || {},
            tag = (v) =>
              v === true
                ? "accepted"
                : v === false
                  ? "not accepted"
                  : "unknown";
          return row(
            label + " hold requests",
            "Arm " +
              tag(a.joint_request_accepted) +
              " · gripper " +
              tag(a.gripper_request_accepted),
          );
        })
        .join("") +
      (stop.supported
        ? locked("safety", "software-stop", "Request stop again")
        : "");
  if (k === "unconfirmed" && (operatorMode || deviceProblem(s)))
    actions += locked(
      "safety",
      "recover-devices",
      "Inspect and recover devices",
    );
  if (["latched", "takeover"].includes(k))
    actions =
      jump("guide", "Manual takeover") +
      (k === "latched"
        ? deviceProblem(s)
          ? many(
              "safety",
              operatorMode
                ? "recover-devices"
                : "prepare-recovery recover-devices",
            )
          : !s.busy && !e.busy
            ? locked("safety", "release-stop", "Clear software stop")
            : ""
        : "");
  if (k === "fault")
    actions =
      '<a class="action" href="#hardware">Inspect hardware →</a>' +
      many(
        "safety",
        operatorMode
          ? "cancel-operation recover-devices"
          : "cancel-operation prepare-recovery recover-devices",
      ) +
      (pos?.teach?.can_recheck_hold ? locked("hardware", "recheck-hold") : "") +
      (pos?.teach?.can_acknowledge
        ? locked("hardware", "acknowledge-parked")
        : "");
  if (k === "paused")
    actions =
      s.busy || e.busy
        ? "Waiting for the active operation to finish."
        : locked("safety", "enable-controls", "Restore controls");
  if (k === "run-error")
    actions =
      action("failed-trace", "Inspect experiment record →") +
      ' <a class="action" href="#hardware">Inspect hardware →</a>';
  if (k === "model")
    actions =
      action("agent-models", "View model profile") +
      (retryFor(e) && !e.busy
        ? locked("experiment", retryFor(e), retryNames[retryFor(e)])
        : "") +
      locked("experiment", "end", "End experiment");
  if (k === "initial")
    actions = locked(
      "experiment",
      "retry-initial",
      retryNames["retry-initial"],
    );
  const [name, note] = steps[k] || [
    "Station status",
    "Physical E-stop status must be checked on site.",
  ];
  const power = s?.diagnosis?.robot?.power_feedback;
  const powerHint =
    power === "retained_protection"
      ? "The motors no longer report undervoltage. Controller protection is still latched."
      : power === "active_undervoltage"
        ? "Motors currently report undervoltage. Support the arms and check the station power supply."
        : "";
  const hint =
    k === "model" || k === "run-error"
      ? nextStep(
          e.model_failure?.status === "failed"
            ? e.model_failure.code ||
                e.model_failure.category ||
                e.reason ||
                "model_request_failed"
            : e.reason ||
                (k === "model" ? "model_request_failed" : "outcome_unknown"),
        )
      : powerHint && ["fault", "unconfirmed", "latched"].includes(k)
        ? powerHint + " " + note
        : note;
  return `<section class="safety-step" data-guide="${E(k)}"><h2>${name}</h2><p>${E(hint)}</p><div class="actions">${actions}</div></section>`;
}
let stationManual = null, scenePreview = null;
function attachManual(host, tab) {
  if (!stationManual) {
    const root = document.createElement("section"),
      note = document.createElement("p");
    root.className = "mc-workspace";
    note.setAttribute("role", "status");
    stationManual = {
      root,
      note,
      desk: mountNativeManual(
        root,
        note,
        null,
        document.documentElement.dataset.session,
      ),
    };
  }
  host.append(stationManual.root, stationManual.note);
  stationManual.desk.select(tab);
}
function manual(s) {
  if (operatorMode) {
    if (viewKey !== "manual") {
      stateBody(
        "manual",
        `<div class="manual-layout"><div>${camera()}</div><div id="manual-mount"></div></div>`,
      );
      attachManual($("#manual-mount"), manualInitial);
    }
    camInfo();
    return;
  }
  if (viewKey !== "manual") {
    stateBody(
      "manual",
      `<div class="manual-layout"><div>${camera()}</div><section class="mc-workspace" id="manual-workspace"></section></div><p><a class="textlink" href="http://127.0.0.1:8772/panel#manual" target="_blank" rel="noopener noreferrer">Authorized control panel →</a></p>`,
    );
    manualDesk = manualWorkspace($("#manual-workspace"), null, manualInitial);
    camInfo();
  }
  updateManualPreview(manualDesk, s);
  camInfo();
}
function updateManualPreview(workspace, s) {
  const pos = s?.positioning;
  workspace.update({
    ...s,
    enabled: false,
    run: s?.experiment?.session_id,
    stop: s?.diagnosis?.stop,
    teach: pos?.teach,
    reset: pos?.reset?.available ? pos.reset.kind : null,
    reset_speed: pos?.reset?.speed_multiplier,
    last_return: pos?.reset?.receipt,
  });
}
function rail(s) {
  if (!s?.online) return "";
  return `<div class="rail">${[
    ["Left arm", s.arms.left.available ? "Reporting" : "Unavailable"],
    ["Right arm", s.arms.right.available ? "Reporting" : "Unavailable"],
    [
      "Cameras",
      Object.values(s.cameras).filter((x) => x.available).length + " / 3",
    ],
    [
      "Software stop",
      s.stop_latched === false
        ? "Clear"
        : s.stop_latched
          ? "Latched"
          : "Unknown",
    ],
  ]
    .map(([l, v]) => `<div><small>${l}</small><b>${E(v)}</b></div>`)
    .join("")}<a href="#hardware">Inspect hardware →</a></div>`;
}
const authorizedLink = (href, label) => {
  const target =
    href === "#calibration/board"
      ? operatorMode
        ? "#calibration/board"
        : "http://127.0.0.1:8772/panel#calibration"
      : href.endsWith("8772/")
        ? "http://127.0.0.1:8772/station"
        : operatorMode
          ? "#safety"
          : "http://127.0.0.1:8772/panel#desk";
  return `<a class="textlink" href="${target}">${E(label)} →</a>`;
};
function experimentSetup() {
  const sk = aux.setup?.["experiment/skills"];
  const meta = metaSetup(draft, sk);
  const picker =
    meta.condition === "with"
      ? `<label>Meta reference library<select data-meta-library><option value="">Select a library</option>${[...new Set([...(sk?.libraries || []).map((x) => x.name), meta.library].filter(Boolean))].map((n) => `<option value="${E(n)}" ${meta.library === n ? "selected" : ""}>${E(n)}</option>`).join("")}</select></label>${!meta.library ? '<a href="#library/refs">Manage references →</a>' : ""}`
      : "";
  return `<div class="run-setup"><fieldset class="meta-choice"><legend>Meta guidance</legend><div class="switches">${[
    ["with", "With Meta"],
    ["without", "Without Meta"],
  ]
    .map(
      ([v, l]) =>
        `<button type="button" data-meta="${v}" aria-pressed="${meta.known && v === meta.condition}">${l}</button>`,
    )
    .join(
      "",
    )}</div></fieldset><label><span class="speed-caption"><span class="speed-prefix">Recommended </span>experiment speed <span class="speed-unit">(0 &lt; s ≤ 1) × station default</span></span><input data-draft="speed" type="number" min="0" max="1" required step="any" aria-label="Recommended experiment speed"></label>${picker}</div>`;
}
function paintExperimentSetup() {
  const selector = '#setup-params [data-draft="speed"]';
  const previous = document.querySelector(selector);
  const editing = previous && previous === document.activeElement;
  slot("setup-params", experimentSetup());
  const input = document.querySelector(selector);
  if (!input || (editing && previous === input)) return;
  input.value = draft.speed;
  input.setCustomValidity(validExperimentSpeed(input.value) ? "" : experimentSpeedError);
  if (editing) input.focus({ preventScroll: true });
}
function draftPanel() {
  return `<div class="workform"><div class="kicker">Experiment preparation</div><h2>New experiment</h2><label>Task goal<textarea data-draft="goal" rows="2" placeholder="What should the robot do?">${E(draft.goal)}</textarea></label><label>Success criteria<textarea data-draft="criteria" rows="2" placeholder="What should the final scene look like?">${E(draft.criteria)}</textarea></label><div id="setup-params"></div><div id="draft-preflight"></div><div class="draft-actions">${locked("experiment", "start", "Start experiment")}${locked("experiment", "task-reset", "Reset")}${action("review", "Review setup →")}<a class="action" href="#library/tasks">Load a saved task →</a>${action("scene-controls", "Correct the scene")}</div><p class="note" id="task-reset-status" role="status"></p><small id="draft-status">Saved in this browser only</small></div>`;
}
function showSavedDraft() {
  const saved = save("draft", draft);
  if (active(physical?.experiment))
    modal(
      saved ? "Draft saved for the next experiment" : "Draft kept in this tab",
      row("Task goal", draft.goal) +
        "<p>The current experiment is unchanged.</p>",
    );
  else location.hash = "desk";
}
let reviewedMeta;
function review() {
  const speed = document.querySelector('[data-draft="speed"]');
  if (speed && !speed.reportValidity()) return;
  reviewedMeta = metaSetup(draft, aux.setup?.["experiment/skills"]);
  if (operatorMode && (!draft.goal.trim() || !draft.criteria.trim())) {
    modal(
      "Complete the task brief",
      empty("Enter a task goal and success criteria, then review setup."),
    );
    return;
  }
  const depthAvailable = physical?.experiment?.recording_channels?.includes("depth");
  modal(
    "Review experiment setup",
    `<p>Start would return both arms and grippers to the saved target before recording the initial scene.</p><p>Only sampled arm-to-arm checks may be available. The scene, tools and held objects are not covered. Check the plan receipt.</p>${row("Goal", draft.goal || "Missing")}${row("Success criteria", draft.criteria || "Missing")}${row("Meta condition", metaSetup(draft, aux.setup?.["experiment/skills"]).condition === "with" ? "With Meta" : "Without Meta")}${row("Fixed pose", physical?.experiment?.fixed_initial_pose?.id || "Not verified")}${row("Physical issues", flags(physical).join(" · ") || "None reported") + fold("Fixed initial pose and grippers", pre(physical?.experiment?.fixed_initial_pose || {})) + fold("Agent input", row("Model mode", aux.setup?.["experiment/settings"]?.mode) + row("Reference library", metaSetup(draft, aux.setup?.["experiment/skills"]).library || "None") + locked("experiment", "preview-input") + (operatorMode ? "" : empty("Capturing a new observation for the exact agent prompt requires the authorized console.")))}${row("Recommended experiment speed", draft.speed + " × station default")}${Number.isFinite(physical?.station?.motion_speed?.default_speed_factor) ? row("Recommended factor", Number((Number(draft.speed) * physical.station.motion_speed.default_speed_factor).toPrecision(5))) : ""}${fold("Return settings", field("reset", "Reset speed multiplier", draft.reset, "number"))}<fieldset class="record-channels"><legend>Record camera video</legend><p class="note">${depthAvailable ? "Choose either channel or both. Depth also saves measured distances in the experiment ZIP." : "This Runtime has not reported depth recording support. Select Color or reload the console software while idle to enable Depth. Uncheck saved Depth choices to use Color only."}</p>${Object.entries(names).map(([k, v]) => `<div><strong>${v}</strong>${["Color", "Depth"].map(channel => {
      const key = channel === "Color" ? k : k + ":depth";
      return `<label><input type="checkbox" data-recordcam="${key}" ${channel === "Depth" && !depthAvailable && !draft.cameras?.includes(key) ? "disabled" : ""} aria-label="${v} ${channel}" ${draft.cameras?.includes(key) ? "checked" : ""}> ${channel}</label>`;
    }).join("")}</div>`).join("")}</fieldset><p class="note">This draft stays in this browser. ${operatorMode ? "" : authorizedLink("http://127.0.0.1:8772/panel#desk", "Open authorized experiment console")}</p>`,
  );
}
const retryFor = (e) =>
  e.initialization_retry_available
    ? "retry-initial"
    : e.model_retry_supported
      ? "retry-model"
      : e.review_retry_supported
        ? "retry-review"
        : "";
const retryNames = {
  "retry-initial": "Retry initial capture",
  "retry-model": "Retry model request",
  "retry-review": "Retry review",
};
const humanReason = (reason) =>
  reason === "model_request_timeout"
    ? "Model request timed out"
    : title(reason);
function timeline(e) {
  const retry = retryFor(e),
    reason =
      (e.model_failure?.status !== "resolved" &&
        (e.model_failure?.code || e.model_failure?.category)) ||
      e.reason;
  const attention =
    !!retry ||
    ["error", "interrupted", "waiting_operator", "waiting_reset"].includes(
      e.status,
    );
  const state =
    {
      waiting_reset: "Awaiting reset",
      waiting_operator: "Operator attention needed",
      error: "Run error",
    }[e.status] || title(e.status);
  const headline = e.status === "error" && reason ? humanReason(reason) : state;
  const note = critical(recoveryState(physical))
    ? "Inspect the station before continuing."
    : recoveryState(physical) === "initial"
      ? steps.initial[1]
      : retry ||
          ["error", "interrupted"].includes(e.status) ||
          recoveryState(physical) === "run-error"
        ? nextStep(
            reason || (retry ? "model_request_failed" : "outcome_unknown"),
          )
        : e.status === "waiting_reset"
          ? "Review the scene before authorizing the next attempt."
          : e.status === "generating"
            ? "Source appears in the record when the Runtime saves it."
            : "";
  const pos = physical?.positioning;
  const reviewed = e.gate?.phase === "review" && e.steps?.some(step => step.node === "SUCCESS" && step.attempt === e.attempts);
  // Reset-only can finish in waiting_reset without a POST verdict for this attempt.
  // The Runtime state and its reset permission are authoritative at that point.
  const canContinue = (e.status === "waiting_reset" || (e.status === "waiting_operator" && reviewed)) && !e.busy &&
    recoveryState(physical) === "scene" && pos?.reset?.kind === "experiment" && pos.reset.available &&
    !pos.blocked_reason && !e.review_retry_supported && !e.model_failure_blocks_reset;
  const continuation = canContinue ? locked("experiment", "reset-continue",
    Number.isInteger(e.maximum_attempts) && e.attempts >= e.maximum_attempts ? "Continue to final assessment" : "Reset and continue") : "";
  const a = critical(recoveryState(physical)) ? null : agentActivity;
  const activity = a
    ? `<p class="agent-activity"><strong>Coding agent</strong> · ${E(a.stale ? "Progress unavailable" : a.seen ? a.lastLabel : "Waiting for first activity")}${!a.stale && a.tool ? " · " + E(a.tool) : ""} · ${a.quiet}s since ${a.seen ? "last reported activity" : a.knownStart ? "request start" : "monitoring began"}${a.diagnostic ? " · " + E(a.diagnostic) : ""}</p>`
    : "";
  return `<div class="runhead"><span class="runlabel">Current experiment</span><span class="attempts">Attempts <b>${E(e.attempts ?? "—")} / ${E(e.maximum_attempts ?? "—")}</b></span></div>
    <h2 class="runstate ${attention ? "attention" : ""}">${E(headline)}</h2>
    ${canContinue ? field("task-continuation-note", "Continuation note (optional)", "") : ""}
    <div class="experiment-stops">${locked("experiment", "task-reset", "Reset")}${continuation}${e.status === "reviewing" && e.review_preparation_available && (!operatorMode || !resetTaskBlocked(physical)) ? ["left","right"].map(side => locked("experiment","review-preparation", "Open " + side + " gripper", {action:"open_" + side})).join("") : ""}${locked("experiment", "pause", "Stop next dispatch")}${locked("experiment", "end", "End experiment")}</div>
    <p class="note" id="task-reset-status" data-target="experiment" data-run="${E(e.session_id)}" data-phase="${E(e.status)}" role="status"></p><p class="note">Stopping the next dispatch lets the current action finish. Ending the experiment keeps its record.</p>
    ${activity || `<p class="runhint">${E(note || (reason ? humanReason(reason) : ""))}</p>`}
    <div class="brief"><div class="brieftop"><span>Task</span>${action("task-brief", "Full brief →")}</div><p class="task-excerpt" dir="auto">${E(e.goal || "No goal recorded.")}</p></div>
    <div class="runlinks">${action("versions", "Inspect versions →")}${action("run-controls", "Run controls →")}${!critical(recoveryState(physical)) ? action("scene-controls", "Correct the scene") : ""}</div>`;
}
let runDialog = null;
function refreshRunDialog(e) {
  if (!runDialog || !$("#details").open) return;
  if (!active(e) || e.session_id !== runDialog.id) {
    $("#details").close();
    return;
  }
  const reason =
    (e.model_failure?.status !== "resolved" &&
      (e.model_failure?.code || e.model_failure?.category)) ||
    e.reason;
  if (runDialog.kind === "task-brief") {
    slot(
      "run-dialog-content",
      '<h3>Task goal</h3><p class="brief-text" dir="auto">' +
        E(e.goal) +
        '</p><h3>Success criteria</h3><p class="brief-text" dir="auto">' +
        E(e.criteria) +
        "</p>",
    );
    return;
  }
  slot(
    "run-dialog-content",
    row("Run status", title(e.status)) +
      row(
        "Meta guidance",
        e.reference_material?.status === "present"
          ? "With Meta · " + (e.reference_material.names || []).join(", ")
          : e.reference_material?.status === "absent"
            ? "Without Meta"
            : "Not recorded",
      ) +
      (reason ? row("Latest decision", humanReason(reason)) : "") +
      action("scene-controls", "View correction and recovery steps") +
      field("operator-note", "Scene or reset note") +
      (e.model_progress
        ? fold(
            "Model request progress",
            row("Elapsed (s)", e.model_progress.elapsed_s) +
              row("Timeout (s)", e.model_progress.timeout_s) +
              row("Quiet (s)", e.model_progress.quiet_s) +
              row("Stale telemetry", human(e.model_progress.telemetry_stale)),
          )
        : "") +
      (e.active_replay ? fold("Active replay", pre(e.active_replay)) : ""),
  );
}
function active(e) {
  return !!(
    e?.session_id &&
    ![
      "idle",
      "completed",
      "ended",
      "exhausted",
      "terminated",
      "stopped",
    ].includes(e.status)
  );
}
function desk(s) {
  const e = s?.experiment,
    run = active(e),
    unknown = !!s && !e;
  stateBody("desk",
    `<div id="rail"></div><div class="deskline">${camera()}<section class="taskarea"><div id="task"></div><div id="task-scene" hidden><h3>Scene controls</h3><p>Return manual control here before resetting or continuing the experiment.</p><div id="task-manual"></div></div></section></div><section class="logarea"><div class="sectionhead"><h2>Experiment record</h2></div><div id="log"></div></section>`,
  );
  const task = $("#task");
  task.closest(".deskline").classList.toggle("running-desk", run);
  if (run) slot("task", timeline(e));
  else if (unknown) slot("task", group("Experiment status unavailable", consoleLink));
  else if (!task.querySelector(".workform")) slot("task", draftPanel());
  slot("rail", rail(s));
  if (!run) paintExperimentSetup();
  if (!run)
    slot(
      "draft-preflight",
      '<div class="prepstrip"><div><small>Starting pose</small><b>' +
        E(
          e?.fixed_initial_pose_error
            ? "Needs inspection"
            : e?.fixed_initial_pose?.id
              ? "Saved"
              : e
                ? "Not configured"
                : "Unknown",
        ) +
        "</b></div><div><small>Model mode</small><b>" +
        E(title(aux.setup?.["experiment/settings"]?.mode)) +
        "</b></div></div>" +
        ((e && !e.fixed_initial_pose?.id) || e?.fixed_initial_pose_error
          ? operatorMode
            ? '<a class="action" href="#hardware">Set a starting pose in Hardware →</a>'
            : empty(
                "Check the saved starting pose in the authorized console before starting.",
              ) + consoleLink
          : ""),
    );
  if (!operatorMode && !$("#task-scene").hidden && scenePreview) updateManualPreview(scenePreview, s);
  paintReset(s);
  refreshRunDialog(e);
  drawLog(e);
  camInfo();
}
function resetRecord() {
  rec = null;
  recTime = 0;
  recTicket++;
  rev = "";
  version = "";
  recordId = "";
}
async function loadRecord(id, force = false) {
  if (!id || !physical?.online) return;
  if (recordId !== id) {
    resetRecord();
    recordId = id;
  }
  if (!force && Date.now() - recTime < 3200) return;
  recTime = Date.now();
  const ticket = ++recTicket;
  try {
    const val = await read("record/" + encodeURIComponent(id));
    if (ticket !== recTicket || recordId !== id) return;
    rec = val;
  } catch {
    if (ticket !== recTicket) return;
    rec = { error: true };
  }
  if (page === "desk") drawLog(physical?.experiment);
  if (page === "history") archives(physical);
}
function recordingPlayer(run, prefix, key, clip) {
  const name = clip.file, original = prefix + "video/" + encodeURIComponent(name);
  const caption = E(title(key.split(":")[0])) + " · " + (clip.channel === "depth" ? "Depth" : "Color") + " · " + E(clip.frames ?? "—") + " frames";
  const copy = name.replace(/\.mp4$/, ".browser.mp4");
  const playback = operatorMode ? "/api/hardware/experiment/video?" + new URLSearchParams({session:run, file:copy})
    : prefix + "video/" + encodeURIComponent(copy);
  const stream = "/assets/recording-stream/" + (operatorMode?"operator":"preview") + "/" + encodeURIComponent(run) + "/" + encodeURIComponent(copy);
  return `<figure><figcaption>${caption}</figcaption><video hidden controls playsinline preload="none" aria-label="${caption}" data-history-video data-direct="${E(playback)}" data-stream="${E(stream)}"></video><button type="button" class="action" data-play-recording>Play recording</button> <span role="status"></span> <a href="${E(original)}" download="${E(name)}">Download original MP4</a></figure>`;
}
function media(r, x) {
  const prefix = "/api/live/evidence/" + encodeURIComponent(r.session_id) + "/";
  return Object.entries(x?.videos || {})
    .map(([k, v]) =>
      v?.written && typeof v.file === "string"
        ? recordingPlayer(r.session_id, prefix, k, v)
        : empty(
            title(k) +
              " recording unavailable. Check the recording selection and the run’s evidence ZIP.",
          ),
    )
    .join("");
}
let traceView = null,
  traceTicket = 0;
function traceEntry(v, p) {
  const f = p?.feedback,
    total =
      f?.call_summary?.total ??
      (Array.isArray(f?.calls) ? f.calls.length : null);
  const failed = f?.call_summary?.failed;
  return `<section class="trace-entry"><div><h3>Code execution</h3><span>${Number.isInteger(total) ? E(total) + " recorded call" + (total === 1 ? "" : "s") : "Call count unavailable"}${Number.isInteger(failed) && failed > 0 ? " · " + E(failed) + " failed" : ""}</span></div><button class="action" data-full-version="${E(v.version)}" data-full-revision="${E(p?.program_id || "")}" data-revision-index="${v.programs?.indexOf(p) ?? -1}">View execution trace</button></section>`;
}
async function openTrace(x) {
  const rid = recordId,
    ticket = ++traceTicket;
  traceView = null;
  modal("Code execution", empty("Loading recorded calls…"));
  const current = () =>
    ticket === traceTicket && $("#details").open && rid === recordId;
  try {
    const full = await read("record-full/" + encodeURIComponent(rid));
    if (!current()) return;
    const v = full.versions?.find((y) => y.version === x.fullVersion),
      p = x.fullRevision
        ? v?.programs?.find((y) => y.program_id === x.fullRevision)
        : Number(x.revisionIndex) >= 0
          ? v?.programs?.[Number(x.revisionIndex)]
          : v;
    if (!v || !p || full.session_id !== rid) throw Error();
    traceView = {
      version: v.version,
      revision: p.program_id,
      feedback: p.feedback,
      source: typeof p.source === "string" ? p.source.split("\n") : [],
      page: 0,
    };
    renderTrace();
  } catch {
    if (current())
      modal(
        "Code execution",
        empty("Execution record unavailable. Close and reopen to retry."),
      );
  }
}
function renderTrace() {
  const t = traceView,
    f = t.feedback,
    calls = Array.isArray(f?.calls) ? f.calls : [],
    size = 25;
  const pages = Math.max(1, Math.ceil(calls.length / size));
  t.page = Math.max(0, Math.min(t.page, pages - 1));
  const offset = t.page * size;
  const entries = calls
    .slice(offset, offset + size)
    .map((c0, i) => {
      const c = c0 || {},
        line = Number.isInteger(c.line) && c.line > 0 ? c.line : null;
      const status =
        c.ok === true ? "OK" : c.ok === false ? "Failed" : "Unknown";
      const dt =
        Number.isFinite(c.finished_s) && Number.isFinite(c.started_s)
          ? c.finished_s - c.started_s
          : null;
      const plan = c.tool === "plan_motion" ? c.output?.diagnostics : null;
      return `<details class="trace-call"><summary><span>#${offset + i + 1}</span><strong>${E(c.tool || "Unknown call")}</strong><span>${line ? "Line " + line : "Line unavailable"}</span><b data-result="${status}">${status}</b>${dt !== null && dt >= 0 ? `<span>${dt.toFixed(2)} s elapsed</span>` : ""}${Number.isFinite(plan?.speed_factor) ? `<span>Speed ×${E(plan.speed_factor)}</span>` : ""}${Number.isFinite(plan?.duration_s) ? `<span>${plan.duration_s.toFixed(2)} s planned</span>` : ""}</summary><div class="trace-payload" data-call-index="${offset + i}"></div></details>`;
    })
    .join("");
  modal(
    "Code execution",
    `<p>${E(t.version)} · ${E(t.revision || "Original program")}${Array.isArray(f?.calls) ? " · " + calls.length + " recorded calls" : ""}</p>` +
      (entries ||
        empty(
          f?.calls?.length === 0
            ? "No API calls were recorded."
            : "No call trace recorded yet.",
        )) +
      (pages > 1
        ? `<div class="trace-pager"><button class="action" data-trace-page="-1" ${t.page === 0 ? "disabled" : ""}>Previous calls</button><span>Page ${t.page + 1} of ${pages}</span><button class="action" data-trace-page="1" ${t.page === pages - 1 ? "disabled" : ""}>Next calls</button></div>`
        : "") +
      (f?.error
        ? fold("Program error", empty(nextStep(f.error)) + pre(f.error))
        : "") +
      (f
        ? "<details data-raw-trace><summary>Raw execution receipt</summary><div></div></details>"
        : ""),
  );
}
$("#details").addEventListener(
  "toggle",
  (event) => {
    const d = event.target;
    if (!traceView || !d.open || d.dataset.loaded) return;
    const payload = d.querySelector(":scope > .trace-payload");
    if (payload) {
      const c =
          traceView.feedback.calls[Number(payload.dataset.callIndex)] || {},
        line = c.line,
        src = Number.isInteger(line) ? traceView.source[line - 1] : null;
      const failure = c.output?.error || c.error;
      payload.innerHTML =
        (src != null ? "<strong>Source line</strong>" + pre(src) : "") +
        (failure || c.ok === false ? empty(nextStep(failure)) : "") +
        (failure ? "<strong>Reported error</strong>" + pre(failure) : "") +
        "<strong>Arguments</strong>" +
        pre(c.inputs ?? "Not recorded") +
        "<strong>Returned value</strong>" +
        pre(Object.hasOwn(c, "output") ? c.output : "Not recorded");
      d.dataset.loaded = "1";
    } else if (d.hasAttribute("data-raw-trace")) {
      d.querySelector("div").innerHTML = pre(traceView.feedback);
      d.dataset.loaded = "1";
    }
  },
  true,
);
function logBody(r) {
  if (!r) return empty("Loading experiment evidence…");
  if (r.error)
    return empty(
      "Experiment evidence is unavailable. Reopen the run in Run history. If it is still missing, give the maintainer the run ID.",
    );
  const vs = Array.isArray(r.versions) ? r.versions : [],
    v = vs.find((x) => x.version === version) || vs.at(-1),
    ps = v?.programs?.length ? v.programs : v ? [v] : [],
    p = ps.find((x) => x.program_id === rev) || ps.at(-1),
    base = "/api/live/evidence/" + encodeURIComponent(r.session_id) + "/";
  let content = "";
  if (tab === "versions" && v) {
    content =
      seg(
        "version",
        vs.map((x) => [x.version, x.version]),
        v.version,
      ) +
      `<div class="revision"><div>${row("Version outcome", title(v.outcome || v.status))}${row("Counted attempt", human(v.counted))}</div><label>Program revision <select id="revision">${ps.map((x, i) => `<option value="${E(x.program_id || "")}" ${x === p ? "selected" : ""}>${E(x.program_id || "Original program")} · ${E(title(x.status ?? v.status))}</option>`).join("")}</select></label></div>` +
      traceEntry(v, p) +
      fold("Program source", pre(p?.source || "Source not recorded yet.")) +
      fold(
        "PRE-A · analysis and PRE-B · prediction",
        pre(p?.player_pre || { analysis: p?.pre_a, prediction: p?.pre_b }),
      ) +
      fold(
        "Execution feedback and measured motion",
        pre({
          motion: p?.motion,
          result: p?.feedback?.result,
          error: p?.feedback?.error,
          stdout: p?.feedback?.stdout,
        }),
      ) +
      fold(
        "POST · review",
        pre(p?.player_post || p?.post || v?.post || "Awaiting review"),
      ) +
      fold(
        "Observation references",
        pre({ before: p?.before || v.before, after: p?.after || v.after }),
      ) +
      media(r, p) +
      fold(
        "Independent replay",
        row("Version", v.version) +
          row(
            "Replay target (latest revision in this version)",
            ps.at(-1)?.program_id || "Original program",
          ) +
          '<label><input type="checkbox" data-replay-camera> Global Color</label> <label><input type="checkbox" data-replay-depth ' + (physical?.experiment?.recording_channels?.includes("depth") ? "" : 'disabled title="Depth recording requires updated console software."') + '> Global Depth</label>' +
          many("experiment", "replay"),
      );
  } else if (tab === "versions")
    content =
      r.status === "generating"
        ? '<div class="idlelog">' +
          ic("activity") +
          "<div><b>Generating " +
          E("v" + String(r.attempts ?? 0).padStart(2, "0")) +
          "</b><p>Source and execution feedback appear as the Runtime records them. The current request is available under Agent input.</p></div></div>"
        : empty("No program versions recorded yet.");
  if (tab === "inputs")
    content = group(
      "Archived agent input",
      empty(
        "Inspect the exact recorded request. Images in the model payload are represented by their archive references.",
      ) + action("requests", "Browse recorded requests"),
    );
  if (tab === "events")
    content =
      group("Stage history", events(r.events)) +
      fold("Pipeline steps", pre(r.steps || [])) +
      group("Human interventions", events(r.interventions)) +
      fold(
        "Model progress and failures",
        pre(r.model_failures || r.model_failure || r.model_progress || {}),
      ) +
      fold("Independent replays", pre(r.replays || [])) +
      (r.replays || []).map((x) => media(r, x)).join("");
  if (tab === "initial")
    content =
      (r.initial
        ? row("Initial observation", r.initial.observation_id) +
          row("Captured", fmt(r.initial.time)) +
          (r.initial.images?.length
            ? `<div class="thumbs">${(r.initial.images || []).map((x) => `<figure><img loading="lazy" alt="${E(title(x.camera))} initial frame" src="${base}image/${encodeURIComponent(x.file)}"><figcaption>${E(title(x.camera))}</figcaption></figure>`).join("")}</div>`
            : "<p>No initial frames registered.</p>") +
          fold("Initial observation and device binding", pre(r.initial))
        : empty("Initial observation not recorded.")) +
      fold("Frozen reset target", pre(r.reset_target || {}));
  if (tab === "result")
    content =
      row("Model outcome", title(r.outcome)) +
      row(
        "Independent physical success",
        r.physical_task_success === true ? "Verified" : "Not verified",
      ) +
      row(
        "Meta guidance",
        r.reference_material?.status === "present"
          ? "With Meta · " + (r.reference_material.names || []).join(", ")
          : r.reference_material?.status === "absent"
            ? "Without Meta"
            : "Not recorded",
      ) +
      row("Operator summary", r.operator_summary || "No summary saved") +
      fold(
        "Agent context and reference material",
        pre({
          task: r.task_metadata,
          model: r.model,
          references: r.reference_material,
          goal: r.goal,
          criteria: r.criteria,
        }),
      ) +
      `<div class="actions"><a class="action" download href="${base}export">${ic("download")} Export evidence ZIP</a>${locked("archive", "summary")}</div>`;
  return (
    seg(
      "tab",
      [
        ["versions", "Versions & code"],
        ["events", "Timeline"],
        ["initial", "Initial scene"],
        ["inputs", "Agent input"],
        ["result", "Outcome & export"],
      ],
      tab,
    ) + content
  );
}
function events(arr) {
  return !Array.isArray(arr) || !arr.length
    ? empty("No entries recorded.")
    : `<ol class="events">${arr
        .slice()
        .reverse()
        .map(
          (x) =>
            `<li><b>${E(title(x.node || x.stage || x.kind || x.event || x.status || "Event"))}</b><small>${E(fmt(x.time ?? x.time_s))}</small>${fold("Details", pre(x))}</li>`,
        )
        .join("")}</ol>`;
}
function drawLog(e) {
  if (!$("#log")) return;
  if (!physical?.online || !e?.session_id) {
    slot(
      "log",
      `<div class="idlelog">${ic("list-video")}<div><b>${physical?.online && e ? "No current run" : "No verified run data"}</b><p>${physical?.online ? "Versions, revisions and execution feedback appear here during an experiment." : "Reconnect the physical Runtime to see its record."}</p></div><a href="#history">Run history →</a></div>`,
    );
    return;
  }
  slot("log", logBody(recordId === e.session_id ? rec : null));
}
function modal(name, html) {
  const d = $("#details");
  $("#modal-body").innerHTML =
    `<div class="kicker">ARX Studio</div><h2 id="detail-heading">${E(name)}</h2>${html}`;
  if (!d.open) d.showModal();
}
function stateBody(k, html) {
  if (viewKey === k) return;
  viewKey = k;
  $("#body").innerHTML = html;
}
function mainPage() {
  return {
    desk,
    manual,
    hardware,
    safety,
    calibration,
    history: archives,
    library,
    tools,
  }[page];
}
function paint() {
  const s = physical?.online ? physical : null;
  if (operatorMode) {
    observeStationStop(s);
    const ready = s?.diagnosis?.stop?.supported === true;
    const stop = $("#top [data-station-stop]");
    if (stop) {
      stop.querySelector("span").textContent = ready
        ? "Software stop"
        : "Software stop · unverified";
      stop.title = ready
        ? "Request a software stop for both arms"
        : "Stop channel unverified. Use the physical E-stop in an emergency.";
    }
  }
  const b = $("#connection");
  if (!b) return;
  b.textContent = s
    ? "Physical Runtime connected"
    : physical === null
      ? "Connecting to physical Runtime…"
      : "Physical Runtime unavailable";
  b.dataset.connection = s ? "online" : "offline";
  const k = recoveryState(s, page === "safety");
  const show =
    page !== "safety" &&
    physical !== null &&
    (page === "desk" || critical(k)) &&
    !(page === "manual" && ["latched", "takeover"].includes(k));
  slot("operator-guide", show ? guideStrip(s, k) : "");
  const key =
    s && ["unconfirmed", "latched", "takeover", "fault"].includes(k)
      ? [s.session, k === "fault" ? "fault" : "stop"].join("/")
      : "";
  if (
    key &&
    key !== lastCritical &&
    (previousSample || page === "desk") &&
    page !== "safety"
  ) {
    $("#details")?.close();
    location.hash = "safety";
  }
  lastCritical = key;
  const f = flags(s),
    cameraOnly = f.length && f.every((t) => t.endsWith("camera unavailable")),
    issues =
      f.length > 1
        ? cameraOnly
          ? f.length + " camera feeds unavailable"
          : f.length + " station issues"
        : f[0];
  slot(
    "alert",
    s && f.length && page !== "safety" && !critical(k)
      ? `<div role="alert"><a href="${cameraOnly ? "#hardware" : "#safety"}" class="warning">${ic("triangle-alert")} ${E(issues)} <b>${cameraOnly ? "Check camera connections" : "View recovery"} →</b></a></div>`
      : "",
  );
  const a = s && !critical(k) && agentActivity;
  const message =
    !a || a.level === "normal"
      ? ""
      : a.level === "initial"
        ? "No coding activity reported for 30 seconds."
        : "No new coding activity reported for at least 120 seconds.";
  slot(
    "agent-notice",
    message
      ? `<div class="agent-notice" data-level="${a.level}">${ic("clock")}<div><b>${message}</b> <span>${a.stale ? "Live progress is unavailable. " : ""}Check the model profile and connection. This reminder does not stop the experiment.</span></div>${page === "library" && setupTab === "models" ? "" : action("agent-models", "View model profile →")}</div>`
      : "",
  );
  mainPage()(s);
  grids.sync(physical, kind);
}
async function loadExtras(force = false) {
  if (!physical?.online || document.hidden) return;
  const key = {
    desk: "setup",
    history: null,
    hardware: null,
    calibration: null,
    library: "setup",
    safety: "recovery",
    tools: "diagnostics",
  }[page];
  const sid = physical.session;
  if (
    key &&
    (force ||
      Date.now() - auxPoll >
        { setup: 20000, recovery: 3500, diagnostics: 5500 }[key])
  ) {
    auxPoll = Date.now();
    try {
      const d = await read("workspace/" + key);
      if (sid === physical?.session) aux[key] = d;
    } catch {
      delete aux[key];
    }
    paint();
  }
  const id =
    page === "desk"
      ? physical?.experiment?.session_id
      : page === "history"
        ? historyChosen
        : null;
  if (id) await loadRecord(id, force);
}
async function states() {
  if (document.hidden) return;
  const n = ++stateJob;
  let s;
  try {
    s = await read("state");
  } catch {
    s = { online: false };
  }
  if (n !== stateJob) return;
  if (s.session !== physical?.session) {
    dropCam();
    resetRecord();
    aux = {};
    auxPoll = 0;
    historyChosen = "";
    selected.clear();
    capTurn = null;
    if (operatorMode && s.online) {
      try {
        const current = await fetch("/api/hardware/session", {
          cache: "no-store",
        }).then((r) => r.json());
        if (n !== stateJob) return;
        if (
          current.backend === "arx_x5_2023_dual" &&
          current.session_id &&
          current.session_id !== document.documentElement.dataset.session
        ) {
          location.reload();
          return;
        }
      } catch {}
    }
    if (!document.querySelector("[data-recovery-form]")) $("#details")?.close();
  }
  previousSample = !!physical?.online;
  if (s.diagnosis?.stop?.supported === false && s.stop_latched === false)
    s.stop_latched = null;
  physical = s;
  const power = s.diagnosis?.robot?.power_feedback;
  if (power === "clear") guidedPowerSession = null;
  if (
    operatorMode &&
    s.online &&
    power === "retained_protection" &&
    guidedPowerSession !== s.session &&
    !sessionStorage.getItem("arx.studio.recovery.v1") &&
    !$("#details")?.open &&
    ["desk", "safety"].includes(page)
  ) {
    guidedPowerSession = s.session;
    location.hash = "safety";
    setTimeout(() => {
      if (
        page === "safety" &&
        !$("#details")?.open &&
        physical?.session === s.session &&
        physical?.diagnosis?.robot?.power_feedback === "retained_protection"
      )
        void stationCommand(
          { dataset: { stationAction: "safety/recover-devices" } },
          { modal, physical },
        );
    }, 0);
  }
  agentActivity = updateAgentActivity(s);
  paint();
  loadExtras();
}
function deviceCard(k, r, d) {
  const m = d?.arms?.[k]?.motors || {};
  return group(
    title(k) + " arm",
    row("Feedback", r.available ? "Reporting" : "Unavailable") +
      row("CAN interface", r.port) +
      row("Last reported mode", r.mode) +
      row("Health checked", fmt(r.measured_at)) +
      row("Recorded pose time", fmt(r.pose_at)) +
      row(
        "Recorded joints (rad)",
        r.positions_rad?.map((n) => n.toFixed(3)).join(" · "),
      ) +
      row("Recorded gripper", r.gripper) +
      fold(
        "Motor feedback",
        table(
          ["Motor", "Temperature °C", "Current A", "Torque Nm", "Fault code"],
          Object.entries(m).map(([n, x]) => [
            n,
            x.temperature,
            x.current_A == null ? "—" : Number(x.current_A).toFixed(2),
            x.torque_Nm == null ? "—" : Number(x.torque_Nm).toFixed(2),
            x.error,
          ]),
        ),
      ),
  );
}
function hardware(s) {
  stateBody(
    "hardware",
    `<div id="devices"></div><div id="hardware-kit"></div>`,
  );
  slot(
    "devices",
    s
      ? (s.station?.station_phase === "calibration"
          ? '<p role="status"><strong>Calibration only.</strong> Attended teaching and empty gripper calibration are available. Experiment motion is disabled.</p>' : "") +
        `<div class="columns2">${Object.entries(s.arms)
          .map(([k, r]) => deviceCard(k, r, s.diagnosis))
          .join("")}</div>` +
          group(
            "Camera connections",
            table(
              ["View", "Device serial", "Binding", "Feedback"],
              Object.entries(s.cameras).map(([k, v]) => [
                names[k],
                v.serial,
                v.binding_ok ? "Verified" : "Unverified",
                v.available ? "Reporting" : "Unavailable",
              ]),
            ),
          )
      : empty(
          "Hardware feedback unavailable. Check power and cabling, then connect from the station launcher.",
        ),
  );
  slot(
    "hardware-kit",
    group(
      "Station setup",
      authorizedLink("http://127.0.0.1:8772/", "Open station launcher") +
        fold(
          "Connection and maintenance",
          many(
            "hardware",
            "connect bind-camera reload restart-owner disconnect support-stop",
          ) +
            many("access", "request release") +
            many("hardware", "arm disarm resume recover"),
        ) +
        fold(
          "Fixed pose and manual positioning",
          many("hardware", "save-pose return-pose move-pose") +
            action("scene-controls", "Open scene controls") +
            action("motion-workbench", "Open motion workbench →"),
        ) +
        fold(
          "Gripper endpoint calibration",
          choices("grip-side", "Gripper", ["Left", "Right"], "Left") +
            choices("grip-endpoint", "Endpoint", ["Open", "Closed"], "Open") +
            field("gripper-delta", "Relative jog (rad)", "", "number") +
            many(
              "hardware",
              "calibrate-gripper cal-read cal-jog cal-endpoint cal-discard",
            ) +
            pre(s?.station?.gripper_closed_validation || {}),
        ) +
        fold(
          "Recorded TCP, joint velocities and grippers",
          pre(s?.pose_details || {}),
        ) +
        fold(
          "Camera binding and payload maintenance",
          choices(
            "binding-role",
            "Camera role",
            Object.values(names),
            "Global",
          ) +
            field("serial", "Source serial") +
            many("hardware", "bind-camera restart-owner") +
            pre(s?.station?.hardware_lifecycle || {}),
        ),
    ),
  );
}
function safety(s) {
  stateBody(
    "safety",
    `<div id="safety-next"></div><details class="system-diagnostics"><summary>Station diagnostics</summary><div id="safety-live"></div></details>`,
  );
  let step = recoveryState(s, true);
  if (routineStep(step))
    step = !s?.experiment
      ? "telemetry"
      : flags(s).length
        ? "attention"
        : "ready";
  slot(
    "safety-next",
    safetyStep(s, step) +
      '<div class="safety-links">' +
      locked("safety", "software-stop", "Stop and hold both arms") +
      consoleLink +
      '</div><p class="muted">Check the physical E-stop at the workcell.</p>',
  );
  const d = s?.diagnosis || {},
    h = d.health || {},
    pack = aux.recovery || {},
    stop = d.stop || {},
    f = flags(s);
  slot(
    "safety-live",
    `<div class="safetyline"><div class="kicker">Stop channel</div><b>${!s || s.stop_latched == null ? "Stop state unknown" : s.stop_latched ? "Latched" : "Software stop clear"}</b></div>` +
      group(
        "Faults & recovery",
        f.length
          ? `<ul class="issues">${f.map((x) => `<li><strong>${E(x)}</strong> · ${E(nextStep(x))}</li>`).join("")}</ul>`
          : empty("No current device faults reported."),
      ) +
      row(
        "Active operation",
        h.active_operation?.kind ||
          h.active_operation?.name ||
          (s ? "None reported" : "Unknown"),
      ) +
      locked("safety", "recover-devices", "View device recovery") +
      row("Inspection required", human(h.recovery_requires_inspection)) +
      row("Experiment dispatch paused", human(s?.paused)) +
      row("Runtime motion enabled", human(s?.motion_enabled)) +
      ((d.robot?.thermal_alerts || []).length
        ? table(
            ["Arm", "Motor", "Temperature °C", "Level"],
            d.robot.thermal_alerts.map((v) => [
              v.arm,
              v.motor,
              v.temperature,
              v.level,
            ]),
          )
        : "") +
      row(
        "Recovery coordinator",
        pack.recovery
          ? title(pack.recovery.status || pack.recovery.phase || "Reporting")
          : "Unavailable",
      ) +
      `<div class="columns2">${["left", "right"].map((k) => group(title(k) + " arm", row("Reported state", d.arms?.[k]?.state) + row("Hold verified", human(d.arms?.[k]?.holding_verified)) + row("Native fault", d.arms?.[k]?.fault || (s?.arms?.[k]?.available && d.arms?.[k] ? "None reported" : "Unknown")))).join("")}</div>` +
      fold("Stop receipt and manual override status", pre(stop)) +
      fold(
        "Affected devices, operations and recovery receipts",
        pre({ health: h, controller: d.robot, recovery: pack.recovery }),
      ),
  );
}
function calibration(s) {
  const info = s?.cal_details || {},
    b = s?.calibration?.batch,
    countsKnown =
      Array.isArray(info.samples) && (b != null || info.samples.length > 0),
    report = info.report;
  stateBody(
    "calibration",
    `<section class="group" aria-labelledby="cal-cam-title"><div class="camtools"><h2 id="cal-cam-title">Live cameras</h2><label>Channel <select id="cal-kind"><option value="rgb">Color</option><option value="depth">Depth</option></select></label></div><div id="cal-cameras" class="camera-grid">${grids.markup()}</div></section><div id="cal-state"></div><section class="group"><h2>Calibration workspace</h2><div class="actions">${locked("calibration", "reset", "Auto reset")}</div><p>Return both arms and grippers to the saved station pose at 0.3 × default speed. The capture batch stays unchanged. Surroundings and held objects are unchecked.</p><p class="note" id="cal-reset-status" role="status"></p><div id="cal-tabs"></div><div id="cal-tool"></div></section>`,
  );
  paintReset(s);
  $("#cal-kind").value = kind;
  slot("cal-tabs", seg("calpane", [["status", "Samples & results"], ["board", "Board & capture"]], calPane));
  slot(
    "cal-state",
    group(
      "Active calibration",
      row(
        "Camera extrinsics",
        s?.calibration?.loaded === true
          ? "Loaded"
          : s?.calibration?.loaded === false
            ? "Not loaded"
            : "Unknown",
      ) +
        row("Calibration ID", s?.calibration?.session) +
        row("Capture batch", b?.id || (s && b ? "No open batch" : "Unknown")) +
        `<p class="note">${E(sampleGuidance)}</p>` +
        (countsKnown ? ["left", "right"].map(side => {
          const samples = info.samples.filter(x => x.side === side), rms = samples.at(-1)?.rms_px;
          const px = n => Number.isFinite(n) ? n.toFixed(3) + " px" : "—";
          return row(title(side) + " samples", sampleProgress(samples.length) + (samples.length ?
            ` · #${samples.length} reprojection RMS: wrist ${px(rms?.wrist)}, global ${px(rms?.global)}` : " · No measurement yet"));
        }).join("") : "") +
        (s
          ? authorizedLink("#calibration/board", "Board and capture settings")
          : authorizedLink("http://127.0.0.1:8772/", "Open station launcher")),
    ),
  );
  if (calPane === "board") {
    const bd = info.board || {};
    slot(
      "cal-tool",
      `<div class="columns2"><div><h3>ChArUco board</h3><div class="fields">${field("cols", "Columns", bd.cols ?? 14, "number")}${field("rows", "Rows", bd.rows ?? 9, "number")}${field("sq", "Square (mm)", bd.square_mm ?? 20, "number")}${field("marker", "Marker (mm)", bd.marker_mm ?? 15, "number")}${choices("dict", "Dictionary", info.dictionaries?.length ? info.dictionaries : ["DICT_5X5_100"], bd.dictionary || "DICT_5X5_100")}</div><label><input data-board-legacy type="checkbox"${bd.legacy || bd.legacy_pattern ? " checked" : ""}> Legacy layout</label>${many("calibration", "new-batch")}</div><div><h3>Teach & capture</h3><div id="teach-panel" data-batch="${E(b?.id || "")}"></div></div></div>`,
    );
    void mountStationTeachPanel($("#teach-panel"));
    return;
  }
  slot(
    "cal-tool",
    `<div class="columns2"><div>${row("Left arm samples", countsKnown ? sampleProgress(info.samples.filter((x) => x.side === "left").length) : "Unknown")}${row("Right arm samples", countsKnown ? sampleProgress(info.samples.filter((x) => x.side === "right").length) : "Unknown")}${fold("Sample list and teach status", pre({ samples: info.samples, teach: info.teach }))}</div><div>${row("Validation report", report ? (info.draft_id ? "Unsaved · review the errors" : "Saved") : b ? "No report recorded" : "Unknown")}${fold("Validation tolerances for this review", `<div class="fields">${field("px", "Max reprojection (px)", limits.px, "number")}${field("mm", "Max translation (mm)", limits.mm, "number")}${field("deg", "Max rotation (°)", limits.deg, "number")}</div><p class="note">Local review only. These limits do not change the Runtime.</p>${action("limits", "Compare with report")}`)}</div></div>${
      report
        ? group(
            "Held-out errors",
            table(
              ["View", "Worst detection px", "Max mm", "Max °"],
              Object.entries(report.errors || {}).map(([k, v]) => [
                title(k),
                v.worst_detection_px,
                v.max_mm,
                v.max_deg,
              ]),
            ) +
              fold(
                "Cross-view residuals and transforms",
                pre({
                  cross_view: report.cross_view,
                  transforms: report.transforms,
                }),
              ) +
              (info.draft_id ? locked("calibration", "save-report", "Save calibration result", {id: b?.id, draft_id: info.draft_id})
                : action("report", "Download report JSON")),
          )
        : ""
    }${many("calibration", "solve activate restore") + (operatorMode ? empty("Solve previews the errors. Save calibration result keeps the reviewed report in this batch. Saving leaves the station’s active calibration unchanged.") : "")}`,
  );
}
let calPane = "status",
  limits = cached("limits", { px: "", mm: "", deg: "" }),
  filter = "",
  selected = new Set();
function archives(s) {
  stateBody(
    "history",
    `<div class="toolbar"><label>Find runs<input id="search" type="search" placeholder="Goal, summary, status, ID or tag" value="${E(filter)}"></label>${action("select-runs", "Select visible")}<button class="action" data-action="archive-tools">Manage selection</button></div><section class="group"><h2>Physical runs</h2><div id="records"></div></section><section id="historic"></section>`,
  );
  const rows = (s?.records || []).filter((x) =>
    [x.goal, x.status, x.session_id, x.operator_summary, ...(x.tags || [])]
      .join(" ")
      .toLowerCase()
      .includes(filter.toLowerCase()),
  );
  slot(
    "records",
    !s || s.records == null
      ? empty(
          "Run history unavailable. Check the Runtime connection, then reopen Run history.",
        )
      : !rows.length
        ? empty(
            filter
              ? "No matching runs."
              : "No physical experiments have been recorded.",
          )
        : `<div class="runs">${rows.map((x) => `<div class="runrow"><input type="checkbox" aria-label="Select ${E(x.session_id)}" data-pick="${E(x.session_id)}" ${selected.has(x.session_id) ? "checked" : ""}><button data-run="${E(x.session_id)}" aria-pressed="${historyChosen === x.session_id}"><b>${E(x.goal || x.session_id)}</b><small>${E(fmt(x.updated_s))} · ${x.meta_status === "present" ? "With Meta" : x.meta_status === "absent" ? "Without Meta" : "Meta not recorded"}${x.tags?.length ? " · " + E(x.tags.join(", ")) : ""}</small></button><span>${E(title(x.status))}</span><span>${x.attempts ?? 0} tries</span></div>`).join("")}</div>`,
  );
  slot(
    "historic",
    s && historyChosen
      ? group(
          "Selected run",
          logBody(recordId === historyChosen ? rec : null) +
            action("reuse", "Use task in a new draft"),
        )
      : "",
  );
}
function library(s) {
  const inline = operatorMode && setupTab === "models";
  const editor = inline && s ? group("Profile editor", '<div id="profile-editor"></div>') : "";
  stateBody(inline ? "library-models/" + (s?.session ?? "offline") : "library",
    `<div id="libnav"></div><div id="lib"></div>${editor}`);
  slot(
    "libnav",
    seg(
      "libtab",
      [
        ["tasks", "Task presets"],
        ["models", "Model profiles"],
        ["refs", "Reference material"],
      ],
      setupTab,
    ),
  );
  const data = aux.setup || {},
    d = data["experiment/settings"],
    p = data["experiment/presets"]?.presets,
    sk = data["experiment/skills"];
  let html;
  if (setupTab === "tasks") {
    html =
      group(
        "Saved tasks",
        p?.length
          ? p
              .map(
                (v, i) =>
                  `<div class="preset"><div><h3>${E(v.name)}</h3><p>${E(v.goal)}</p><small>${E(v.criteria)}</small></div><button class="action" data-preset="${i}">Use in draft</button></div>`,
              )
              .join("")
          : empty(
              p
                ? "No saved task presets."
                : "Presets unavailable. Check the authorized console’s task presets, then reopen Tasks & models.",
            ),
      ) +
      group(
        "Preset management",
        field("preset-name", "Preset name") +
          many("library", "save-preset delete-preset"),
      );
  }
  if (setupTab === "models")
    html =
      group(
        "Model profiles",
        d
          ? row("Selected mode", d.mode) +
              row("Active profile", d.profile_id) +
              row("Reasoning level", d.reasoning) +
              table(
                ["Profile", "Provider", "Model", "Connection"],
                Object.entries(d.profiles || {}).map(([k, v]) => [
                  profileDisplayName(k, v.name) || k,
                  v.provider,
                  v.model || "Default",
                  v.connection_mode,
                ]),
              )
          : empty(
              "Model settings unavailable. Check the Runtime connection and open model settings in the authorized console.",
            ),
      ) +
      (inline ? "" : fold(
        "Profile editor",
        `<div class="fields">${field("profile", "Profile name") + field("endpoint", "API endpoint (no credentials)") + field("keyname", "Server key environment variable")}${choices("mode", "Mode", ["Codex", "API"], "Codex")}${field("model", "Model ID")}${choices("effort", "Reasoning", ["Low", "Medium", "High"], "Medium")}${choices("network", "Connection", ["Direct", "Proxy"], "Direct")}</div><p>Credentials stay in the authorized server environment.</p>${many("library", "test-api profile delete-profile")}`,
      ));
  if (setupTab === "refs")
    html =
      group(
        "Reference libraries",
        sk
          ? row("Selected library", sk.active || "None") +
              table(
                ["Library", "Files", "Size (bytes)"],
                (sk.libraries || []).map((v) => [
                  v.name,
                  v.file_count,
                  v.bytes,
                ]),
              ) +
              fold("Files in selected library", pre(sk.files || []))
          : empty(
              "Library list unavailable. Check the reference library in the authorized console, then reopen this view.",
            ),
      ) +
      group(
        "Import and selection",
        `${
          operatorMode
            ? choices(
                "reference-library",
                "Reference library",
                (sk?.libraries || []).map((x) => x.name),
                sk?.active,
              )
            : ""
        }<label>Select Markdown files or a ZIP<input type="file" id="refs" multiple accept=".md,.zip"></label><p id="file-list" class="note">Select Import reference material to add the files.</p>${many("library", "import-skills select-skills remove-skills")}`,
      );
  slot("lib", html);
  const host = $("#profile-editor");
  if (host && !host.firstElementChild)
    void mountProfileEditor(host, () => loadExtras(true));
}
function artifactLinks(ev) {
  return ev?.files?.length
    ? ev.files
        .map(
          (f) =>
            '<p><a class="textlink" download href="/api/live/artifact/' +
            E(f.id) +
            '">' +
            E(f.name) +
            " ↓</a></p>",
        )
        .join("")
    : empty("No registered artifacts available.");
}
let frozenRole = "global",
  frozenKind = "rgb",
  picked = [];
function frozen(s) {
  const oid = s?.observation_id;
  return group(
    "Last recorded frame",
    !oid
      ? empty(
          "No registered observation. Capturing a new one requires control access.",
        )
      : seg("frole", Object.entries(names), frozenRole) +
          seg(
            "fkind",
            [
              ["rgb", "Color"],
              ["depth", "Depth"],
            ],
            frozenKind,
          ) +
          '<div class="frozen"><img id="frozen" alt="Recorded ' +
          E(title(frozenRole)) +
          ' observation" src="/api/live/observation/' +
          encodeURIComponent(oid) +
          "/" +
          frozenRole +
          "/" +
          frozenKind +
          '"></div><p id="picked" class="note">Select one pixel or two opposite corners. Measurements use a frozen observation.</p>',
  );
}
function tools(s) {
  stateBody(
    "tools",
    `<p class="tool-purpose">For station maintainers investigating motion, perception, API calls and archived evidence. For an experiment correction, use the Experiment desk.</p><div id="toolnav"></div><div id="toolcontent"></div>`,
  );
  const pack = aux.diagnostics || {},
    op = pack.operator,
    cap = pack["cap/state"],
    ev = pack.evidence,
    d = s?.diagnosis;
  const tabs = [
    ["motion", "Motion"],
    ["perception", "Perception"],
    ["api", "Public API"],
    ["agent", "CaP session"],
    ["evidence", "Evidence"],
  ];
  slot("toolnav", seg("tooltab", tabs, toolTab));
  let html;
  if (toolTab === "motion")
    html =
      group(
        "Pose & trajectory",
        `<div class="fields">${choices("arm", "Arm", ["Left", "Right"], "Left")}${choices("frame", "Target frame", ["Base", "Relative offset"], "Base")}${["X (m)", "Y (m)", "Z (m)", "Qw", "Qx", "Qy", "Qz"].map((v, i) => field("pose" + i, v, "", "number")).join("")}</div>${many("tools", "offset ik plan execute")}`,
      ) +
      fold(
        "Single joint and gripper settings",
        `<div class="fields">${choices("joint", "Joint", ["1", "2", "3", "4", "5", "6"], "1")}${field("jointpos", "Target (rad)", "", "number")}${field("width", "Gripper opening (%)", "", "number")}</div>${many("hardware", "move-joints close-gripper")}${many("tools", "gripper")}`,
      ) +
      fold(
        "Endpoint deviation and owner feedback",
        pre({
          execution: d?.last_execution,
          manual: pack["manual-positioning/status"],
        }),
      );
  if (toolTab === "perception")
    html =
      group(
        "Frozen RGB-D observation",
        `<div class="fields">${choices("camera", "View", Object.values(names), "Global")}${field("query", "Object description")}${field("pixel", "Pixel or rectangular region")}${field("candidates", "Grasp candidate count", "", "number")}</div>${many("tools", "observe measure segment localize project geometry grasps select-grasp")}`,
      ) +
      frozen(s) +
      fold(
        "Saved result references and overlays",
        pre(op?.references || []) + artifactLinks(ev),
      );
  if (operatorMode && toolTab === "motion")
    html =
      group(
        "Motion planning",
        '<div class="actions">' +
          stationButton("hardware", "move-pose", "Manual pose control") +
          stationButton("tools", "plan", "Trajectory workbench") +
          "</div>",
      ) + fold("Latest execution receipt", pre(d?.last_execution || {}));
  if (operatorMode && toolTab === "perception")
    html = group(
      "Frozen RGB-D observation",
      frozen(s) +
        '<div class="actions">' +
        stationButton("tools", "segment", "Open perception workbench") +
        "</div>",
    );
  if (toolTab === "api")
    html = group(
      "Public API workbench",
      op
        ? `<div class="fields">${choices(
            "method",
            "Operation",
            (op.tools || []).map((x) => x.name),
          )}<label>Arguments (JSON)<textarea id="arguments" rows="2">{}</textarea></label></div>${action("check-json", "Check arguments")}${many("tools", "call")}` +
            fold(
              "Capability catalogue",
              table(
                ["Tool", "Signature", "Supported", "Motion"],
                (op.tools || []).map((x) => [
                  x.name,
                  x.signature,
                  human(x.supported),
                  human(x.motion),
                ]),
              ),
            ) +
            fold(
              "Result references and units",
              pre({ references: op.references, units: op.units }),
            )
        : empty(
            "Operator catalogue unavailable. Check the Runtime connection, then reopen Advanced tools.",
          ),
    );
  if (toolTab === "agent")
    html =
      group(
        "Autonomous task",
        row("Session status", title(cap?.status)) +
          empty("This read-only workspace can inspect stored CaP turns. The commissioned dual-arm operator workbench supports joint tasks. Open the experiment desk for general experiments."),
      ) +
      group(
        "Task conversation",
        (cap?.conversation || [])
          .map(
            (v, i) =>
              `<button class="action" data-turn="${E(v.turn ?? i)}">Turn ${E(v.turn ?? i)}</button>`,
          )
          .join("") +
          fold("Conversation and feedback", pre(cap || {})) +
          (capTurn ? pre(capTurn) : ""),
      );
  if (operatorMode && toolTab === "agent")
    html =
      group(
        "Autonomous task",
        row("Session status", title(cap?.status)) +
          '<div class="actions">' +
          stationButton("tools", "cap-start", "Open task workbench") +
          stationButton("tools", "cap-pause", "Pause task") +
          "</div>",
      ) +
      group(
        "Task conversation",
        (cap?.conversation || [])
          .map(
            (v, i) =>
              `<button class="action" data-turn="${E(v.turn ?? i)}">Turn ${E(v.turn ?? i)}</button>`,
          )
          .join(" ") || empty("No turns recorded."),
      );
  if (toolTab === "evidence")
    html = group(
      "Calls, receipts & evidence",
      fold("Runtime jobs", pre(d?.jobs || {})) +
        fold("Runtime events", events(ev?.events)) +
        fold("Artifact index", artifactLinks(ev)) +
        fold("Last execution", pre(d?.last_execution || {})) +
        many("tools", "end-session"),
    );
  slot("toolcontent", html);
}
async function modalAction(k) {
  if (k === "failed-trace") {
    tab = "versions";
    if (page !== "desk") {
      window.addEventListener(
        "hashchange",
        () => $("#log")?.scrollIntoView({ block: "start" }),
        { once: true },
      );
      location.hash = "desk";
    } else {
      paint();
      $("#log")?.scrollIntoView({ block: "start" });
    }
    return;
  }
  if (k === "scene-controls") {
    $("#details")?.close();
    const state = recoveryState(physical, true);
    if (critical(state) || ["model","initial","paused","run-error"].includes(state)) {
      location.hash = "safety";
      return;
    }
    if (page !== "desk") {
      window.addEventListener("hashchange", () => modalAction("scene-controls"), {once:true});
      location.hash = "desk";
      return;
    }
    const panel = $("#task-scene"), host = $("#task-manual");
    panel.hidden = false;
    if (operatorMode && !host.contains(stationManual?.root || null))
      attachManual(host, state === "guiding" ? "guide" : "gripper");
    if (!operatorMode && !host.firstChild) {
      const root = document.createElement("section");
      root.className = "mc-workspace";
      host.append(root);
      scenePreview = manualWorkspace(root, null, "gripper");
      updateManualPreview(scenePreview, physical);
    }
    panel.scrollIntoView({block:"nearest"});
    return;
  }
  if (k === "motion-workbench") {
    toolTab = "motion";
    location.hash = "tools";
    return;
  }
  if (k === "agent-models") {
    $("#details")?.close();
    setupTab = "models";
    if (page === "library") paint();
    else location.hash = "library";
    return;
  }
  if (k === "task-brief" || k === "run-controls") {
    const e = physical?.experiment;
    if (!active(e)) return;
    modal(
      k === "task-brief" ? "Task brief" : "Run controls",
      '<section class="run-dialog-content" id="run-dialog-content"></section>',
    );
    runDialog = { id: e.session_id, kind: k };
    refreshRunDialog(e);
    return;
  }
  if (k === "requests" && recordId) {
    const rid = recordId;
    modal("Recorded requests", empty("Loading request index…"));
    try {
      const x = await read("requests/" + encodeURIComponent(rid));
      if (!$("#details").open || recordId !== rid) return;
      modal(
        "Recorded requests",
        x.requests.length
          ? x.requests
              .map(
                (id) =>
                  '<button class="action" data-request="' +
                  E(id) +
                  '">' +
                  E(id) +
                  "</button>",
              )
              .join(" ")
          : empty("No archived model requests."),
      );
    } catch {
      if ($("#details").open)
        modal(
          "Recorded requests",
          empty(
            "Request index unavailable. Reopen this run in Run history and check its evidence ZIP.",
          ),
        );
    }
    return;
  }

  if (k === "mosaic") {
    modal(
      "All camera views",
      `<div id="mosaic" class="camera-grid">${grids.markup()}</div>`,
    );
    grids.sync(physical, kind);
    return;
  }
  if (k === "expand" && $("#frame")) {
    const el = $(".camera");
    if (document.fullscreenElement) document.exitFullscreen();
    else if (el.requestFullscreen)
      el.requestFullscreen().catch(() =>
        modal(
          "Fullscreen unavailable",
          empty("Use All views or increase the browser window size."),
        ),
      );
    return;
  }
  if (k === "review") return review();
  if (k === "versions") {
    tab = "versions";
    paint();
    $("#log")?.scrollIntoView({ block: "start" });
    return;
  }
  if (k === "reuse" && rec?.goal) {
    draft.goal = rec.goal;
    draft.criteria = rec.criteria || "";
    showSavedDraft();
  }
  if (k === "select-runs") {
    const boxes = [...document.querySelectorAll("[data-pick]")],
      all = boxes.length && boxes.every((x) => x.checked);
    boxes.forEach((x) =>
      all ? selected.delete(x.dataset.pick) : selected.add(x.dataset.pick),
    );
    paint();
  }
  if (k === "archive-tools")
    modal(
      "Manage selected runs",
      row("Selected runs", selected.size) +
        field("tags", "Tags") +
        many("archive", "tag delete") +
        empty("Select the runs to tag or delete."),
    );
  if (k === "report" && physical?.cal_details?.report) {
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(physical.cal_details.report, null, 2)], {
        type: "application/json",
      }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = "arx-calibration-report.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  if (k === "limits") {
    const lm = Object.fromEntries(
      ["mm", "deg", "px"].map((k) => [
        k,
        document.querySelector(`[data-field="${k}"]`)?.value || "",
      ]),
    );
    limits = lm;
    save("limits", lm);
    const rp = physical?.cal_details?.report;
    const result = [];
    for (const [g, o] of Object.entries({
      views: rp?.errors,
      cross: rp?.cross_view,
    }))
      for (const [n, vals] of Object.entries(o || {}))
        for (const [k, t] of Object.entries({
          px: "worst_detection_px",
          mm: "max_mm",
          deg: "max_deg",
        })) {
          if (!(t in vals)) continue;
          const v = vals[t],
            lim = Number(lm[k]);
          result.push([
            g + " / " + n,
            t,
            v,
            lm[k] || "Unset",
            Number.isFinite(v) && lim > 0
              ? v <= lim
                ? "Within"
                : "Outside"
              : "Not evaluated",
          ]);
        }
    modal(
      "Tolerance comparison",
      result.length
        ? table(["View", "Metric", "Value", "Limit", "Result"], result) +
            (result.some((r) => r[4] === "Outside")
              ? empty(
                  "Check the printed board settings and the affected view. Collect new samples and validate before activating a profile.",
                )
              : result.some((r) => r[4] === "Not evaluated")
                ? empty(
                    "Enter positive limits for each metric and check that the report contains the measurements.",
                  )
                : "")
        : empty(
            "No validation measurements to compare. Collect samples and solve the batch in the authorized calibration workspace.",
          ),
    );
  }
  if (k === "check-json") {
    try {
      const x = JSON.parse($("#arguments").value);
      if (!x || Array.isArray(x) || typeof x !== "object") throw Error();
      modal(
        "Argument check",
        empty("Valid JSON object. No API call was sent.") + pre(x),
      );
    } catch {
      modal("Argument check", empty("Enter a valid JSON object."));
    }
  }
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b || b.disabled) return;
  const x = b.dataset;
  if (x.cmd === "menu") $("#shell").classList.toggle("show-menu");
  if (x.close !== undefined) $("#details").close();
  if (x.meta) {
    draft.metaCondition = x.meta;
    save("draft", draft);
    paintExperimentSetup();
    return;
  }
  if (x.stationAction) {
    await stationCommand(b, {
      profileId: aux.setup?.["experiment/settings"]?.profile_id,
      physical,
      draft,
      meta: x.stationAction === "experiment/preview-input"
        ? reviewedMeta
        : metaSetup(draft, aux.setup?.["experiment/skills"]),
      rec,
      recordId,
      version,
      selected,
      refresh: states,
      modal,
      pre,
      empty,
    });
    return;
  }
  if (x.action) modalAction(x.action);
  if (x.role) {
    role = x.role;
    dropCam();
    camInfo();
    frames();
  }
  if (x.tab) {
    tab = x.tab;
    paint();
  }
  if (x.version) {
    version = x.version;
    rev = "";
    paint();
  }
  if (x.calpane) {
    calPane = x.calpane;
    paint();
  }
  if (x.libtab) {
    setupTab = x.libtab;
    paint();
  }
  if (x.tooltab) {
    toolTab = x.tooltab;
    paint();
  }
  if (x.frole || x.fkind) {
    if (x.frole) frozenRole = x.frole;
    if (x.fkind) frozenKind = x.fkind;
    picked = [];
    paint();
  }
  if (x.preset !== undefined) {
    const p = aux.setup?.["experiment/presets"]?.presets?.[Number(x.preset)];
    if (p) {
      draft = {
        ...draft,
        goal: p.goal || "",
        criteria: p.criteria || "",
        speed: String(p.speed ?? draft.speed),
        reset: String(p.reset_speed_multiplier ?? draft.reset),
        skills: p.skills || "",
        metaCondition: p.skills ? "with" : "without",
        cameras: (Array.isArray(p.record_cameras)
          ? p.record_cameras
          : String(p.record || "")
              .split(",")
              .map((x) => x.trim())
        ).filter((k) => typeof k === "string" && Object.hasOwn(names, k.replace(/:depth$/, ""))),
      };
      showSavedDraft();
    }
  }
  if (x.run) {
    historyChosen = x.run;
    tab = "versions";
    await loadRecord(x.run, true);
    paint();
    $("#historic")?.scrollIntoView({ block: "start" });
  }
  if (x.fullVersion) await openTrace(x);
  if (x.tracePage && traceView) {
    traceView.page += Number(x.tracePage);
    renderTrace();
  }
  if (x.request) {
    const rid = recordId;
    try {
      const d = await read(
        "requests/" +
          encodeURIComponent(rid) +
          "/" +
          encodeURIComponent(x.request),
      );
      if ($("#details").open && rid === recordId)
        modal(
          "Recorded agent input",
          row("Phase", d.phase) +
            row("Status", d.status) +
            row("Captured", fmt(d.started_s)) +
            pre(d.messages),
        );
    } catch {
      if ($("#details").open)
        modal(
          "Recorded agent input",
          empty(
            "Request unavailable. Reopen the request list or check the run’s evidence ZIP.",
          ),
        );
    }
  }
  if (x.turn !== undefined) {
    const id = aux.diagnostics?.["cap/state"]?.id;
    try {
      capTurn = await read(
        "turn/" + encodeURIComponent(id) + "/" + encodeURIComponent(x.turn),
      );
    } catch {
      capTurn =
        "Turn evidence unavailable. Reopen the selected turn or check its archived request.";
    }
    paint();
  }
});
document.addEventListener("click", (e) => {
  const im = e.target;
  if (im.id !== "frozen" || !im.naturalWidth) return;
  const r = im.getBoundingClientRect(),
    x = Math.max(
      0,
      Math.min(
        im.naturalWidth - 1,
        Math.floor(((e.clientX - r.left) * im.naturalWidth) / r.width),
      ),
    ),
    y = Math.max(
      0,
      Math.min(
        im.naturalHeight - 1,
        Math.floor(((e.clientY - r.top) * im.naturalHeight) / r.height),
      ),
    );
  if (picked.length >= 2) picked = [];
  picked.push([x, y]);
  $("#picked").textContent =
    "Recorded pixel coordinates · " +
    picked.map((p) => p.join(", ")).join(" → ");
  const input = document.querySelector('[data-field="pixel"]');
  if (input) input.value = picked.map((p) => p.join(",")).join(" / ");
});
document.addEventListener(
  "error",
  (e) => {
    if (e.target?.matches?.("video[data-history-video]")) {
      const video = e.target, figure = video.closest("figure");
      const button = figure.querySelector("[data-play-recording]");
      if (button) {
        button.hidden=false; button.textContent="Retry playback";
        figure.querySelector("[role=status]").textContent="Preview unavailable. A new recording may still be processing.";
      }
    } else if (e.target?.id === "frozen" && $("#picked")) {
      $("#picked").textContent =
        "Recorded frame unavailable. Select another recorded view or inspect the observation files in Advanced tools.";
      e.target.hidden = true;
    } else if (
      e.target?.matches?.(
        'figure img[src^="/api/live/evidence/"], figure video[src^="/api/live/evidence/"]',
      )
    ) {
      const figure = e.target.closest("figure");
      if (!figure.querySelector(".media-error")) {
        const note = document.createElement("p");
        note.className = "empty media-error";
        note.textContent =
          "Media unavailable. Open Outcome & export and check the run’s evidence ZIP.";
        figure.append(note);
      }
    }
  },
  true,
);
document.addEventListener("change", (e) => {
  const a = e.target;

  if (a.hasAttribute("data-meta-library")) {
    draft.skills = a.value;
    draft.metaCondition = "with";
    save("draft", draft);
    paintExperimentSetup();
  }
  if (a.id === "cal-kind") {
    kind = a.value;
    grids.sync(physical, kind);
  }
  if (a.id === "kind") {
    kind = a.value;
    dropCam();
    camInfo();
    frames();
  }
  if (a.id === "revision") {
    rev = a.value;
    paint();
  }
  if (a.dataset.recordcam) {
    draft.cameras = [
      ...document.querySelectorAll("[data-recordcam]:checked"),
    ].map((x) => x.dataset.recordcam);
    save("draft", draft);
  }
  if (a.dataset.pick) {
    a.checked ? selected.add(a.dataset.pick) : selected.delete(a.dataset.pick);
  }
  if (a.id === "refs")
    $("#file-list").textContent =
      [...a.files].map((f) => f.name).join(" · ") || "No files selected.";
});
document.addEventListener("input", (e) => {
  const a = e.target;
  if (a.dataset.field) a.dataset.changed = "1";
  if (a.dataset.draft) {
    draft[a.dataset.draft] = a.value;
    if (a.dataset.draft === "speed") a.setCustomValidity(validExperimentSpeed(a.value) ? "" : experimentSpeedError);
    $("#draft-status").textContent = save("draft", draft)
      ? "Saved in this browser"
      : "Draft in this tab only";
  }
  if (["speed", "reset"].includes(a.dataset.field)) {
    draft[a.dataset.field] = a.value;
    save("draft", draft);
  }
  if (a.id === "search") {
    filter = a.value;
    archives(physical);
  }
});
window.addEventListener("hashchange", navigate);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    stateJob++;
    recTicket++;
    dropCam();
    physical = null;
    aux = {};
    rec = null;
    $("#details").close();
    paint();
  } else states();
});
if (operatorMode) {
  initializeStation();
  if (sessionStorage.getItem("arx.studio.recovery.v1")) {
    location.hash = "safety";
    queueMicrotask(() =>
      stationCommand(
        { dataset: { stationAction: "safety/recover-devices" } },
        { modal, physical },
      ),
    );
  }
}
navigate();
read("permissions")
  .then((m) => {
    manifest = m.commands || [];
    paint();
  })
  .catch(() => {});
async function tick() {
  try {
    await states();
  } finally {
    setTimeout(tick, 1500);
  }
}
async function pictures() {
  try {
    await frames();
  } finally {
    setTimeout(pictures, 650);
  }
}
tick();
pictures();
