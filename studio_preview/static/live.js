const $ = (s) => document.querySelector(s),
  esc = (x) =>
    String(x ?? "Unknown").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    ),
  ic = (k) =>
    `<svg class="ic" aria-hidden="true"><use href="/assets/icons.svg#${k}"></use></svg>`;
const views = {
  desk: [
    "Experiment desk",
    "flask-conical",
    "Watch the workcell and follow the current experiment.",
  ],
  hardware: [
    "Hardware",
    "cable",
    "Inspect the connections and the last recorded arm pose.",
  ],
  calibration: [
    "Calibration",
    "scan-line",
    "Inspect the loaded calibration and current capture batch.",
  ],
  history: ["Run history", "history", "Review recorded physical experiments."],
};
const names = {
  global: "Global",
  left_wrist: "Left wrist",
  right_wrist: "Right wrist",
};
let page,
  physical = null,
  manifest = [],
  role = "global",
  kind = "rgb",
  gen = 0,
  shown = null,
  frameJob = 0,
  stateJob = 0;
const fmt = (x) =>
  Number.isFinite(x)
    ? new Date(x * 1000).toLocaleString("en-GB", { hour12: false })
    : "Unknown";
const line = (a, b) =>
    `<div class="datum"><span>${esc(a)}</span><b>${esc(b)}</b></div>`,
  panel = (a, b) => `<section class="sheet"><h2>${esc(a)}</h2>${b}</section>`;
const pretty = (x) =>
  typeof x === "string"
    ? x.replace(/[_-]/g, " ").replace(/^./, (c) => c.toUpperCase())
    : "Unknown";
const tri = (v, y, n) => (v === true ? y : v === false ? n : "Unknown");
function controlPanel() {
  return page === "history"
    ? ""
    : commands(page === "desk" ? "experiment" : page) +
        (page === "hardware" ? commands("access") + commands("safety") : "");
}
function commands(g) {
  const rows = manifest.filter((x) => x.group === g);
  const btn = (x) =>
    `<button type="button" disabled class="locked" data-contract="${esc(x.path)}" title="${esc(x.method + " " + x.path)}">${esc(x.label)}</button>`;
  return panel(
    g === "safety"
      ? "Software stop controls"
      : g === "access"
        ? "Control authority"
        : "Operator controls",
    `<p class="sub">Control access is disabled on this port.</p><div class="commandset">${rows.slice(0, 3).map(btn).join("")}</div>${rows.length > 3 ? `<details><summary>More controls</summary><div class="commandset">${rows.slice(3).map(btn).join("")}</div></details>` : ""}`,
  );
}
function clearImage(msg = "Waiting for a physical frame") {
  gen++;
  const img = $("#frame");
  if (img) {
    img.hidden = true;
    img.removeAttribute("src");
    $("#empty").hidden = false;
    $("#empty").textContent = msg;
  }
  if (shown) {
    URL.revokeObjectURL(shown);
    shown = null;
  }
}
function camera() {
  return `<section class="sheet viewcard"><div class="viewhead"><h2>Workcell view</h2><label>Channel <select id="kind"><option value="rgb">Color</option><option value="depth">Depth</option></select></label></div><div class="screen"><img id="frame" hidden alt=""><span id="empty">Waiting for a physical frame</span></div><div class="camfoot"><div id="roles">${Object.entries(
    names,
  )
    .map(([k, v]) => `<button data-role="${k}">${v}</button>`)
    .join("")}</div><p id="camMeta" class="sub"></p></div></section>`;
}
function selectCam() {
  if (!$("#frame")) return;
  $("#kind").value = kind;
  $("#frame").alt =
    names[role] + " camera · " + (kind === "rgb" ? "color" : "depth");
  document
    .querySelectorAll("[data-role]")
    .forEach((x) =>
      x.setAttribute("aria-pressed", String(x.dataset.role === role)),
    );
  const cam = physical?.cameras?.[role];
  $("#camMeta").textContent = cam?.available
    ? "Physical camera · " + cam.serial
    : "No verified camera feedback";
}
function navigate() {
  clearImage();
  page = location.hash.slice(1);
  if (!(page in views) || !Object.hasOwn(views, page)) page = "desk";
  $("#shell").classList.remove("show-menu");
  $("#crumb").textContent = views[page][0];
  document.title = views[page][0] + " · ARX Studio";
  $("#nav").innerHTML =
    '<div class="nav-group">Workspace</div>' +
    Object.entries(views)
      .map(
        ([k, v]) =>
          `<a class="navitem" ${page === k ? 'aria-current="page"' : ""} href="#${k}">${ic(v[1])}${v[0]}</a>`,
      )
      .join("");
  $("#main").innerHTML =
    `<div class="lead"><h1>${views[page][0]}</h1><p>${views[page][2]}</p></div><p id="connection" role="status"></p><div class="livegrid">${page === "desk" ? camera() : ""}<div id="readings" class="stack"></div></div><div id="commands"></div>`;
  if ($("#kind"))
    $("#kind").onchange = (e) => {
      kind = e.target.value;
      clearImage();
      selectCam();
      refreshFrame();
    };
  $("#commands").innerHTML = controlPanel();
  selectCam();
  paint();
  refreshFrame();
}
function readings(s) {
  const e = s.experiment,
    a = s.arms,
    c = s.calibration;
  if (page === "desk")
    return (
      panel(
        "Current experiment",
        line("Status", pretty(e?.status)) +
          line(
            "Attempts",
            e
              ? `${e.attempts ?? "—"} / ${e.maximum_attempts ?? "—"}`
              : "Unknown",
          ) +
          (e?.goal ? line("Goal", e.goal) : ""),
      ) +
      panel(
        "Hardware status",
        line("Left arm", a.left.available ? "Reporting" : "No fresh feedback") +
          line(
            "Right arm",
            a.right.available ? "Reporting" : "No fresh feedback",
          ) +
          line(
            "Cameras",
            `${Object.values(s.cameras).filter((x) => x.available).length} / 3 reporting`,
          ) +
          line("Software stop", tri(s.stop_latched, "Latched", "Clear")) +
          `<a class="more" href="#hardware">View hardware →</a>`,
      )
    );
  if (page === "hardware")
    return (
      ["left", "right"]
        .map((k) => {
          const r = a[k];
          return panel(
            pretty(k) + " arm",
            line("Feedback", r.available ? "Reporting" : "No fresh feedback") +
              line("CAN interface", r.port) +
              line("Last reported mode", r.mode) +
              line(
                "Peak motor temperature",
                Number.isFinite(r.peak_temperature_c)
                  ? r.peak_temperature_c.toFixed(1) + " °C"
                  : "Unknown",
              ) +
              line("Health checked", fmt(r.measured_at)) +
              line("Recorded pose time", fmt(r.pose_at)) +
              line(
                "Recorded joints (rad)",
                r.positions_rad?.map((n) => n.toFixed(3)).join("  ·  "),
              ) +
              line("Recorded gripper (normalized)", r.gripper),
          );
        })
        .join("") +
      panel(
        "Camera connections",
        Object.entries(s.cameras)
          .map(([k, r]) =>
            line(
              names[k],
              (r.serial ?? "Unbound") +
                " · " +
                (r.available ? "Reporting" : "Unavailable"),
            ),
          )
          .join(""),
      )
    );
  if (page === "calibration")
    return (
      panel(
        "Active calibration",
        line("Camera extrinsics", tri(c.loaded, "Loaded", "Not loaded")) +
          line("Calibration ID", c.session),
      ) +
      panel(
        "Capture batch",
        line(
          "Status",
          c.batch
            ? c.batch.id
              ? "Batch open"
              : "No open batch"
            : "Unavailable",
        ) +
          (c.batch?.id
            ? line("Batch ID", c.batch.id) +
              line("Samples", c.batch.samples) +
              line(
                "Board",
                Object.entries(c.batch.board)
                  .map(([k, v]) => `${k} ${v}`)
                  .join(" · ") || "Unknown",
              )
            : ""),
      )
    );
  return panel(
    "Physical runs",
    s.records === null
      ? "<p>Run history unavailable.</p>"
      : s.records.length
        ? s.records
            .map((r) => line(r.goal || "Untitled experiment", pretty(r.status)))
            .join("")
        : "<p>No physical experiments have been recorded.</p>",
  );
}
function paint() {
  if (!$("#connection")) return;
  const live = physical?.online,
    badge = $("#connection");
  const txt = live
    ? "Physical Runtime connected"
    : physical === null
      ? "Connecting to physical Runtime…"
      : "Physical Runtime unavailable";
  if (badge.textContent !== txt) badge.textContent = txt;
  badge.className = live ? "connected" : "waiting";
  const target = $("#readings"),
    markup = live
      ? readings(physical)
      : panel(
          "Waiting for data",
          "<p>Readings appear when the physical Runtime is available.</p>",
        );
  if (target.dataset.last !== markup) {
    target.innerHTML = markup;
    target.dataset.last = markup;
  }
  selectCam();
  if ($("#frame") && (!live || !physical.cameras[role].available))
    clearImage("Physical camera unavailable");
}
async function refreshState() {
  const ticket = ++stateJob;
  if (document.hidden) return;
  try {
    const r = await fetch("/api/live/state", {
      cache: "no-store",
      signal: AbortSignal.timeout(6500),
    });
    if (!r.ok) throw Error();
    const s = await r.json();
    if (ticket !== stateJob) return;
    if (s.session !== physical?.session) clearImage();
    physical = s;
  } catch {
    if (ticket !== stateJob) return;
    physical = { online: false };
    clearImage();
  }
  paint();
}
async function refreshFrame() {
  if (
    page !== "desk" ||
    document.hidden ||
    !physical?.online ||
    !physical.cameras[role]?.available
  )
    return;
  const ticket = gen,
    job = ++frameJob;
  try {
    const r = await fetch(`/api/live/frame/${role}/${kind}`, {
      cache: "no-store",
      signal: AbortSignal.timeout(4600),
    });
    if (!r.ok) throw Error();
    const url = URL.createObjectURL(await r.blob());
    if (ticket !== gen || job !== frameJob) {
      URL.revokeObjectURL(url);
      return;
    }
    const next = new Image();
    next.src = url;
    try {
      await next.decode();
    } catch (e) {
      URL.revokeObjectURL(url);
      throw e;
    }
    if (ticket !== gen || job !== frameJob) {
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
    if (ticket === gen && job === frameJob)
      clearImage("Physical frame unavailable");
  }
}
document.addEventListener("click", (e) => {
  if (e.target.closest('[data-cmd="menu"]'))
    $("#shell").classList.toggle("show-menu");
  const b = e.target.closest("[data-role]");
  if (b) {
    role = b.dataset.role;
    clearImage();
    selectCam();
    refreshFrame();
  }
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    stateJob++;
    clearImage();
    physical = null;
    paint();
  } else refreshState().then(refreshFrame);
});
window.addEventListener("hashchange", navigate);
navigate();
fetch("/api/live/permissions")
  .then((r) => r.json())
  .then((p) => {
    manifest = p.commands || [];
    $("#commands").innerHTML = controlPanel();
  })
  .catch(() => {});
async function states() {
  await refreshState();
  setTimeout(states, 1400);
}
async function frames() {
  await refreshFrame();
  setTimeout(frames, 600);
}
states();
frames();
