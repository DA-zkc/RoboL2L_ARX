"use strict";
if (typeof document === "undefined" && self.location.search === "?recording-ranges-v1") {
  importScripts("/assets/recording-ranges.js");
} else {
const $ = (sel) => document.querySelector(sel);
const esc = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const ic = (name) =>
  `<svg aria-hidden="true" class="ic"><use href="/assets/icons.svg#${name}"></use></svg>`;
const navs = {
  desk: ["Experiment desk", "flask-conical"],
  history: ["Run history", "history"],
  hardware: ["Hardware", "cable"],
  calibration: ["Calibration", "calibration-board"],
};
const cams = { global: "Global", left: "Left wrist", right: "Right wrist" };
const devices = {
  left: "Left arm",
  right: "Right arm",
  cam_global: "Global camera",
  cam_left: "Left wrist camera",
  cam_right: "Right wrist camera",
};
const steps = [
  "Return to saved pose",
  "Capture initial scene",
  "Generate and check program",
  "Execute version",
  "Review outcome",
];
const labels = {
  running: "Running",
  waiting: "Your turn",
  completed: "Completed",
  ended: "Ended",
  interrupted: "Interrupted",
};
let state,
  tab = "desk",
  selectedCam = "global",
  selectedRun = null,
  busy = false,
  timer = null,
  dialogAction = null,
  offline = false,
  loadToken = 0,
  fixtureDraft = null;
function notice(t) {
  $("#toast").textContent = t;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 4500);
}
function badge(t, kind = "") {
  return `<span class="pill ${kind}">${esc(t)}</span>`;
}
function btn(
  t,
  action,
  { style = "secondary", icon = "", disabled = false, value = "" } = {},
) {
  return `<button class="${style}" data-cmd="${action}" data-value="${esc(value)}" ${disabled ? "disabled" : ""}>${icon ? ic(icon) : ""}${esc(t)}</button>`;
}
function sectionTitle(t, alt = "") {
  return `<div class="sectionline"><h2>${t}</h2>${alt}</div>`;
}
function page(title, sub, kicker) {
  return `<div class="pagehead"><div><div class="kicker">${kicker}</div><h1>${title}</h1><p>${sub}</p></div></div>`;
}
function field(label, content) {
  return `<label class="field">${label}${content}</label>`;
}
function getDraft() {
  try {
    const d = JSON.parse(sessionStorage.getItem("arx-preview-draft"));
    if (d?.goal !== undefined) return d;
  } catch {}
  return { ...state.draft };
}
function putDraft(d) {
  try {
    sessionStorage.setItem("arx-preview-draft", JSON.stringify(d));
  } catch {}
}
function saveInputs() {
  if (!$("#goal")) return;
  putDraft({
    name: $("#preset").value || "Custom task",
    goal: $("#goal").value,
    criterion: $("#criterion").value,
  });
}
function alertBox(t, action = "", cmd = "hardware") {
  return `<div class="alert">${ic("triangle-alert")}<strong>${esc(t)}</strong>${action ? btn(action, cmd, { style: "textbtn" }) : ""}</div>`;
}
function blocking() {
  const lost = Object.keys(devices).filter((k) => !state.devices[k]);
  return state.stopped
    ? "Software stop is active."
    : lost.length
      ? `${lost.map((k) => devices[k]).join(", ")} offline.`
      : state.batch
        ? "A calibration batch is open."
        : "";
}
function nav() {
  const item = (k) =>
    `<a href="#${k}" class="navitem" ${k === tab ? 'aria-current="page"' : ""}>${ic(navs[k][1])}${navs[k][0]}</a>`;
  $("#nav").innerHTML =
    `<div class="nav-group">Workspace</div>${item("desk")}${item("history")}<div class="nav-group">Workstation</div>${item("hardware")}${item("calibration")}`;
  $("#crumb").textContent = navs[tab][0];
  document.title = navs[tab][0] + " · ARX Studio";
  const st = $('[data-cmd="stop"]');
  st.innerHTML =
    ic("circle-stop") +
    "<span>" +
    (state.stopped ? "Stop active" : "Software stop") +
    "</span>";
}
function wall() {
  const good = state.devices["cam_" + selectedCam];
  return `<section class="panel camera-panel"><div class="panel-head"><h2>Workcell view</h2>${badge("3D fixture", "neutral")}</div><div class="camstage">${good ? `<img src="/assets/${selectedCam}.webp" alt="Illustrated ${cams[selectedCam].toLowerCase()} view of the two-arm simulation fixture"><span class="camlabel">${ic("camera")}${cams[selectedCam]} view</span><span class="cam-mark">X5 · Dual arm</span>` : `<div class="offline">${ic("video")}<strong>No camera feedback</strong>${btn("Inspect hardware", "hardware", { style: "textbtn" })}</div>`}</div><div class="cam-actions" aria-label="Camera view">${Object.keys(
    cams,
  )
    .map(
      (k) =>
        `<button aria-pressed="${selectedCam === k}" data-cmd="camera" data-value="${k}">${cams[k]}</button>`,
    )
    .join(
      "",
    )}<button class="icon" aria-label="Enlarge camera view" data-cmd="enlarge" ${good ? "" : "disabled"}>${ic("focus")}</button></div></section>`;
}
function health() {
  const issue = blocking();
  let camsUp = Object.keys(cams).filter(
    (k) => state.devices["cam_" + k],
  ).length;
  const arms = [state.devices.left, state.devices.right].filter(Boolean).length;
  return `<section class="healthstrip ${issue ? "warn" : ""}"><div class="inline">${ic(issue ? "circle-alert" : "circle-check")}<div><b>${esc(issue || "Workstation ready")}</b> <small> &nbsp; ${arms}/2 arms &nbsp;·&nbsp; ${camsUp}/3 cameras</small></div></div>${btn(issue ? "Review" : "View hardware", issue && state.stopped ? "controls" : issue && state.batch ? "calibration" : "hardware", { style: "textbtn", icon: "arrow-right" })}</section>`;
}
function setup() {
  let d = getDraft();
  return `<section class="panel setup"><div class="inline between"><h2>New experiment</h2>${ic("flask-conical")}</div>
${field("Task preset", `<select id="preset">${[...state.tasks.map((t) => t.name), "Custom task"].map((n) => `<option ${n === d.name ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>`)}
${field("Goal", `<textarea id="goal" maxlength="700" rows="2">${esc(d.goal)}</textarea>`)}
<details class="details"><summary>Success criterion</summary>${field('<span class="sr">Success criterion</span>', `<textarea id="criterion" rows="2" maxlength="700">${esc(d.criterion)}</textarea>`)}</details>
${btn("Review and start", "review", { style: "primary", icon: "play", disabled: !!blocking() })}</section>`;
}
function time(t) {
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(t * 1000);
}
function ver(v) {
  return "v" + String(v).padStart(2, "0");
}
function runPanel(r) {
  const wait = r.status === "waiting",
    halt = r.status === "interrupted";
  return `<section class="panel setup"><div class="inline between"><h2>${esc(r.name)}</h2>${badge(labels[r.status], wait || halt ? "warn" : "")}</div><p class="subtle">${ver(r.version)} · ${esc(r.id)}</p><h3>${wait ? "Reset the fixture scene" : halt ? "Preview interrupted" : steps[r.step]}</h3><p class="subtle">${wait ? "The first version needs another attempt. Reset the simulated scene to continue." : halt ? "Progress is preserved. End this run to start a new one." : esc(r.goal)}</p>
${wait ? btn("Reset and continue", "continue", { style: "primary", icon: "rotate-ccw", disabled: !!blocking() }) : ""}
<ol class="steplist">${steps.map((t, i) => `<li class="${i < r.step ? "done" : i === r.step ? "current" : ""}"><span class="stepno">${i < r.step ? "✓" : i + 1}</span>${t}</li>`).join("")}</ol>
${btn("End run", "end", { style: "secondary" })}</section>`;
}
function records(rows, home = false) {
  if (!rows.length)
    return `<div class="panel empty"><span class="glyph">${ic("history")}</span><div><strong>No runs yet</strong><p>${home ? "Your first completed experiment will appear here." : "Completed and ended preview runs are kept here."}</p></div></div>`;
  return `<div class="panel list">${rows.map((r) => `<button class="row historyrow" data-cmd="record" data-value="${esc(r.id)}"><span class="glyph">${ic("flask-conical")}</span><div><strong>${esc(r.name)}</strong><small>${time(r.ended)} · ${ver(r.version)}</small></div><span class="trail">${badge(labels[r.status], r.status === "completed" ? "" : "neutral")}</span>${ic("chevron-right")}</button>`).join("")}</div>`;
}
function desk() {
  return (
    page(
      "Experiment desk",
      "Prepare a task, check the cell, and run an experiment.",
      "Operations",
    ) +
    `<div class="desk-grid">${wall()}${state.run ? runPanel(state.run) : setup()}</div>` +
    health() +
    sectionTitle(
      "Recent runs",
      btn("View history", "history", {
        style: "textbtn",
        icon: "arrow-right",
      }),
    ) +
    records(state.history.slice(0, 3), true)
  );
}
function details(r) {
  return `<section class="panel pad stack"><div class="inline between"><h2>${esc(r.name)}</h2>${badge(labels[r.status])}</div><p>${esc(r.goal)}</p><div class="formgrid"><div><h3>Success criterion</h3><p class="subtle">${esc(r.criterion)}</p></div><div><h3>Calibration at start</h3><p class="subtle">${esc(r.calibration)}</p></div></div><hr class="rule"><h3>Run timeline</h3><div class="list">${r.events.map((e) => `<div class="row"><span class="stepno">${ver(e.version)}</span><div><strong>${esc(e.label)}</strong><small>${time(e.at)}</small></div></div>`).join("")}</div><p class="subtle">Simulation evidence only. No physical outcome was recorded.</p>${btn("Use task again", "reuse", { icon: "clipboard-list", value: r.id })}</section>`;
}
function history() {
  let r = state.history.find((x) => x.id === selectedRun);
  return (
    page(
      "Run history",
      "Review past runs and reuse their task settings.",
      "Workspace",
    ) +
    (r
      ? `<p class="space">${btn("All runs", "all-runs", { style: "textbtn" })}</p>${details(r)}`
      : records(state.history))
  );
}
function hardware() {
  return (
    page(
      "Hardware",
      "Check the feedback from each simulated device.",
      "Workstation",
    ) +
    (state.stopped
      ? alertBox("Software stop is active.", "Review stop", "controls")
      : "") +
    `<div class="columns"><div class="stack"><section class="panel pad"><h2>Robot arms</h2>${Object.entries(
      devices,
    )
      .slice(0, 2)
      .map(([k, v], i) => device(k, v, "activity", i ? "can3" : "can1"))
      .join(
        "",
      )}</section><section class="panel pad"><h2>Cameras</h2>${Object.entries(
      devices,
    )
      .slice(2)
      .map(([k, v]) => device(k, v, "camera", "RGB-D fixture"))
      .join(
        "",
      )}</section></div><section class="panel pad stack"><div class="kicker">Review mode</div><h2>Test a connection loss</h2><p class="subtle">Change a fixture to see how the experiment desk handles missing feedback. No device is opened.</p>${btn("Open preview controls", "controls", { icon: "sliders-horizontal" })}<hr class="rule"><h3>Camera calibration</h3><p class="subtle">Active profile · ${esc(state.active_cal)}</p>${btn("Open calibration", "calibration", { style: "textbtn", icon: "arrow-right" })}</section></div>`
  );
}
function device(k, v, i, subtitle) {
  return `<div class="row"><span class="glyph">${ic(i)}</span><div><strong>${v}</strong><small>${subtitle}</small></div><span class="trail">${badge(state.devices[k] ? "Available" : "Offline", state.devices[k] ? "" : "warn")}</span></div>`;
}
function calTable(c) {
  return `<table class="tabular"><thead><tr><th>Measure</th><th>Limit</th><th>Fixture result</th></tr></thead><tbody>${["Image error (px)", "Position (mm)", "Angle (°)"].map((v, i) => `<tr><td>${v}</td><td>${c.limits[i]}</td><td>${c.observed ? c.observed[i] : "—"}</td></tr>`).join("")}</tbody></table>`;
}
function cal() {
  const b = state.batch,
    live = state.calibrations.find((x) => x.id === state.active_cal);
  let panel = b
    ? `<section class="panel pad stack"><div class="inline between"><h2>${b.observed ? "Validation result" : "Collect samples"}</h2>${badge(b.observed ? (b.passed ? "Passed" : "Outside limits") : "Open batch", b.observed && !b.passed ? "warn" : "neutral")}</div><p>${esc(b.board.name)} · ${esc(b.profile)} precision</p>${b.observed ? calTable(b) : `<p class="subtle">Collect four fixture poses per arm. Every fourth sample is held out for validation.</p><div class="sample-buttons">${["left", "right"].map((k) => btn(`${k === "left" ? "Left" : "Right"} arm · ${b.samples[k]} samples`, "sample", { icon: "plus", value: k, disabled: !state.devices[k] || !!state.stopped })).join("")}</div>`}
<div class="inline">${b.observed ? btn("Save result", "save-cal", { style: "primary" }) : btn("Validate fixtures", "solve", { style: "primary", disabled: Math.min(...Object.values(b.samples)) < 4 || Object.values(state.devices).includes(false) || state.stopped })}${btn("Discard batch", "discard", { style: "textbtn" })}</div></section>`
    : `<section class="panel pad stack"><div class="inline between"><h2>Active calibration</h2>${badge("Active")}</div><h3>${esc(live.board.name)}</h3><p class="subtle">${esc(live.id)} · ${live.board.columns} × ${live.board.rows} squares · ${esc(live.profile)} precision</p>${calTable(live)}${btn("New calibration", "new-cal", { style: "primary", icon: "plus", disabled: !!state.run || !!blocking() })}</section>`;
  return (
    page(
      "Calibration",
      "Manage boards, validate accuracy, and choose the active profile.",
      "Workstation",
    ) +
    (state.run
      ? alertBox("Calibration is locked while an experiment is open.")
      : "") +
    `<div class="columns">${panel}<section class="panel pad"><h2>Saved profiles</h2>${state.calibrations.map((c) => `<div class="row"><span class="glyph">${ic("calibration-board")}</span><div><strong>${esc(c.board.name)}</strong><small>${esc(c.id)} · ${esc(c.profile)}</small></div><span class="trail">${c.id === state.active_cal ? badge("Active") : c.passed ? btn("Activate", "activate", { style: "textbtn", value: c.id, disabled: !!b || !!state.run }) : badge("Failed", "warn")}</span></div>`).join("")}<p class="subtle space">Results use fixed simulation measurements. Saving a candidate leaves the active profile unchanged.</p></section></div>`
  );
}
function show(title, html, fn = null) {
  dialogAction = fn;
  $("#dialog-body").innerHTML = `<h2 id="dialog-title">${title}</h2>${html}`;
  if (!$("#dialog").open) $("#dialog").showModal();
}
function actions(t, red = false) {
  return `<div class="actions">${btn("Cancel", "close")}${btn(t, "confirm", { style: "primary" + (red ? " red" : "") })}</div>`;
}
function confirm(title, text, t, fn, red = false) {
  show(title, `<p class="desc">${text}</p>${actions(t, red)}`, fn);
}
function controls() {
  show(
    "Preview controls",
    `<p class="desc">These settings affect this simulation only.</p><div>${Object.entries(
      devices,
    )
      .map(
        ([k, v]) =>
          `<div class="row"><strong>${v}</strong><span class="trail">${btn(state.devices[k] ? "Set offline" : "Restore", "toggle-device", { value: k })}</span></div>`,
      )
      .join(
        "",
      )}</div>${state.stopped ? `<hr class="rule"><div class="row"><strong>Software stop active</strong><span class="trail">${btn("Clear stop", "clear-stop")}</span></div>` : ""}`,
  );
}
function calibrateForm() {
  let b = fixtureDraft || {
    ...state.boards[0],
    profile: "General",
    limits: [...state.profiles.General],
  };
  const num = (k, caption, val, step = "1") =>
    field(
      caption,
      `<input type="number" id="cf-${k}" step="${step}" value="${esc(val)}">`,
    );
  show(
    "New calibration batch",
    `<form id="cal-form" class="stack">${field("Saved board", `<select id="cf-board">${state.boards.map((q, i) => `<option value="${i}">${esc(q.name)}</option>`).join("")}<option value="-1" ${fixtureDraft ? "selected" : ""}>Custom board</option></select>`)}
${field("Board name", `<input id="cf-name" value="${esc(b.name)}" maxlength="64">`)}<div class="formgrid">${num("columns", "Columns", b.columns)}${num("rows", "Rows", b.rows)}${num("square", "Square (mm)", b.square, "any")}${num("marker", "Marker (mm)", b.marker, "any")}</div>${field("Dictionary", `<select id="cf-dictionary">${["DICT_5X5_100", "DICT_4X4_50", "DICT_6X6_250"].map((x) => `<option ${x === b.dictionary ? "selected" : ""}>${x}</option>`).join("")}</select>`)}<label class="checkline"><input type="checkbox" id="cf-legacy" ${b.legacy ? "checked" : ""}>Legacy print layout</label><hr class="rule">${field("Precision profile", `<select id="cf-profile"><option>General</option><option>Fine</option><option>Custom</option></select>`)}<div class="formgrid">${num("px", "Image error (px)", b.limits[0], "any")}${num("mm", "Position (mm)", b.limits[1], "any")}${num("deg", "Angle (°)", b.limits[2], "any")}</div></form>${actions("Create batch")}`,
    () =>
      post("cal_begin", {
        board: {
          name: $("#cf-name").value,
          columns: +$("#cf-columns").value,
          rows: +$("#cf-rows").value,
          square: +$("#cf-square").value,
          marker: +$("#cf-marker").value,
          dictionary: $("#cf-dictionary").value,
          legacy: $("#cf-legacy").checked,
        },
        profile: $("#cf-profile").value,
        limits: ["px", "mm", "deg"].map((k) => +$("#cf-" + k).value),
      }),
  );
}
function render() {
  if (!state) return;
  const target = location.hash.substring(1);
  tab = Object.hasOwn(navs, target) ? target : "desk";
  nav();
  $("#main").innerHTML =
    (offline
      ? alertBox("Preview service unavailable. Ask the station maintainer to check the simulation service.")
      : "") + { desk, history, hardware, calibration: cal }[tab]();
}
async function sync(force = false) {
  const token = ++loadToken;
  try {
    const res = await fetch("/api/sim/state", { cache: "no-store" });
    if (!res.ok) throw Error();
    const s = await res.json();
    if (token !== loadToken) return;
    const redraw = force || offline || !state || s.rev !== state.rev;
    offline = false;
    if (redraw) {
      saveInputs();
      state = s;
      render();
    }
  } catch {
    if (!offline) {
      offline = true;
      if (state) render();
      else
        $("#main").innerHTML = page(
          "Preview unavailable",
          "Check the local simulation service. This page will reconnect automatically.",
          "Workspace",
        );
    }
  }
}
async function post(action, args = {}, keep = false) {
  if (busy || offline) return;
  busy = true;
  ++loadToken;
  try {
    const res = await fetch("/api/sim/action", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Studio-Preview": "1" },
      body: JSON.stringify({ rev: state.rev, action, args }),
    });
    const s = await res.json();
    if (!res.ok) throw Error([s.error || "Simulation request failed.", s.next_step || "Review the current simulated run before repeating the action."].join(" "));
    saveInputs();
    state = s;
    if (!keep && $("#dialog").open) $("#dialog").close();
    render();
    if (keep) controls();
    return true;
  } catch (e) {
    const message = e instanceof TypeError || e instanceof SyntaxError ? "Simulation reply unavailable. Refresh and check the current run before repeating the action." : e.message;
    if ($("#dialog").open) {
      let warning = $("#form-warning");
      if (!warning) {
        warning = document.createElement("p");
        warning.id = "form-warning";
        warning.className = "alert";
        warning.setAttribute("role", "alert");
        $("#dialog-body").append(warning);
      }
      warning.textContent = message;
      warning.scrollIntoView({ block: "nearest" });
    } else notice(message);
    await sync(true);
    return false;
  } finally {
    busy = false;
  }
}
document.addEventListener("click", async (e) => {
  let el = e.target.closest("[data-cmd]");
  if (!el || el.disabled) return;
  const k = el.dataset.cmd,
    v = el.dataset.value;
  if (k === "menu") {
    $("#shell").classList.toggle("show-menu");
    return;
  }
  if (k === "close") {
    $("#dialog").close();
    return;
  }
  if (k === "confirm") {
    if (dialogAction) await dialogAction();
    return;
  }
  if (!state) return;
  if (navs[k]) {
    if (k === "history") selectedRun = null;
    location.hash = k;
    render();
    return;
  }
  if (k === "camera") {
    saveInputs();
    selectedCam = v;
    render();
    return;
  }
  if (k === "enlarge") {
    show(
      cams[selectedCam] + " view",
      `<img class="big-frame" src="/assets/${selectedCam}.webp" alt="Simulated workcell"><p class="subtle">Simulation fixture</p>`,
    );
    return;
  }
  if (k === "controls") {
    controls();
    return;
  }
  if (k === "toggle-device") {
    await post("device", { device: v, available: !state.devices[v] }, true);
    return;
  }
  if (k === "stop") {
    if (state.stopped) {
      controls();
      return;
    }
    if (await post("stop")) notice("Software stop active in this preview.");
    return;
  }
  if (k === "clear-stop") {
    confirm(
      "Clear software stop?",
      "Clearing the stop does not resume an interrupted run.",
      "Clear stop",
      () => post("clear_stop", { confirmed: true }),
    );
    return;
  }
  if (k === "review") {
    saveInputs();
    let d = getDraft();
    if (!d.goal.trim() || !d.criterion.trim()) {
      notice("Enter a goal and a success criterion.");
      return;
    }
    show(
      "Start this experiment?",
      `<p class="desc">${esc(d.goal)}</p><div class="panel pad"><h3>What happens next</h3><ol><li>Return the mock arms and grippers to the saved pose.</li><li>Capture the fixture scene.</li><li>Generate and execute the first simulated version.</li></ol><p class="subtle">No physical device is connected.</p></div>${actions("Return and start")}`,
      () => post("start", { ...d, confirmed: true }),
    );
    return;
  }
  if (k === "continue") {
    confirm(
      "Reset and continue?",
      "Return the simulated arms and grippers, capture the new scene, and execute the next version.",
      "Reset and continue",
      () => post("continue", { confirmed: true }),
    );
    return;
  }
  if (k === "end") {
    confirm(
      "End this run?",
      "The run will be saved to history. It will not resume automatically.",
      "End run",
      () => post("end", { confirmed: true }),
      true,
    );
    return;
  }
  if (k === "record") {
    selectedRun = v;
    location.hash = "history";
    render();
    return;
  }
  if (k === "all-runs") {
    selectedRun = null;
    render();
    return;
  }
  if (k === "reuse") {
    const r = state.history.find((x) => x.id === v);
    putDraft({ name: r.name, goal: r.goal, criterion: r.criterion });
    location.hash = "desk";
    return;
  }
  if (k === "new-cal") {
    fixtureDraft = null;
    calibrateForm();
    return;
  }
  if (k === "sample") {
    await post("cal_sample", { side: v });
    return;
  }
  if (k === "solve") {
    await post("cal_solve");
    return;
  }
  if (k === "save-cal") {
    await post("cal_save");
    return;
  }
  if (k === "discard") {
    confirm(
      "Discard this batch?",
      "Unsaved fixture samples will be removed. Your active calibration will stay in place.",
      "Discard batch",
      () => post("cal_discard", { confirmed: true }),
      true,
    );
    return;
  }
  if (k === "activate") {
    confirm(
      "Activate this calibration?",
      `Future experiments will use ${esc(v)}. Past runs retain their original calibration.`,
      "Activate profile",
      () => post("cal_activate", { id: v, confirmed: true }),
    );
    return;
  }
});
document.addEventListener("input", (e) => {
  if (["goal", "criterion"].includes(e.target.id)) saveInputs();
  if (["cf-px", "cf-mm", "cf-deg"].includes(e.target.id))
    $("#cf-profile").value = "Custom";
});
document.addEventListener("change", (e) => {
  if (e.target.id === "preset") {
    const t = state.tasks.find((x) => x.name === e.target.value);
    if (t) {
      $("#goal").value = t.goal;
      $("#criterion").value = t.criterion;
    }
    saveInputs();
  }
  if (e.target.id === "cf-profile") {
    const a = state.profiles[e.target.value];
    if (a) ["px", "mm", "deg"].forEach((k, i) => ($("#cf-" + k).value = a[i]));
  }
  if (e.target.id === "cf-board") {
    const b = state.boards[Number(e.target.value)];
    if (b) {
      for (const k of [
        "name",
        "columns",
        "rows",
        "square",
        "marker",
        "dictionary",
      ])
        $("#cf-" + k).value = b[k];
      $("#cf-legacy").checked = b.legacy;
    } else {
      $("#cf-name").value = "";
      $("#cf-name").focus();
    }
  }
});
document.addEventListener("submit", (e) => {
  if (e.target.id === "cal-form") e.preventDefault();
});
window.addEventListener("hashchange", () => {
  saveInputs();
  $("#shell").classList.remove("show-menu");
  render();
  window.scrollTo(0, 0);
  $("#main").focus({ preventScroll: true });
});
$("#dialog").addEventListener("close", () => {
  dialogAction = null;
});
sync(true);
setInterval(() => {
  if (!busy && !document.hidden) sync();
}, 1100);

}
