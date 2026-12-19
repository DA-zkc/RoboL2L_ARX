// Operator-only forms. All writes stay on the typed endpoints of the managed session.
import { sampleGuidance, sampleProgress } from "./calibration-progress.mjs";
import { recoveryDialog } from "./device-recovery.mjs";
const E = (x) =>
  String(x ?? "").replace(
    /[&<>"']/g,
    (k) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        k
      ],
  );
const opt = (x, v) => '<option value="' + E(x) + '">' + E(v ?? x) + "</option>";
const choose = (k, name, list) =>
  "<label>" +
  E(name) +
  '<select name="' +
  k +
  '">' +
  list.map((x) => (Array.isArray(x) ? opt(...x) : opt(x))).join("") +
  "</select></label>";
const box = (k, name, val = "", type = "text") =>
  "<label>" +
  E(name) +
  '<input name="' +
  k +
  '" type="' +
  type +
  '" value="' +
  E(val) +
  '"' +
  (type === "number" ? ' step="any"' : "") +
  "></label>";
const btn = (k, t) =>
  '<button type="button" class="action" data-op="' +
  k +
  '">' +
  E(t) +
  "</button>";
const names = {
  recovery: "Device recovery",
  preset: "Delete a saved task",
  bind: "Camera bindings",
  permit: "Motion authorization",
  hand: "Gripper endpoint calibration",
  perception: "Perception workbench",
  motion: "Trajectory workbench",
  cap: "CaP task workbench",
};
export const workflows = {
  "safety/recover-devices": "recovery",
  "hardware/bind-camera": "bind",
  "hardware/arm": "permit",
  "hardware/calibrate-gripper": "hand",
  "library/delete-preset": "preset",
  ...Object.fromEntries(
    [
      "observe",
      "measure",
      "segment",
      "localize",
      "project",
      "geometry",
      "grasps",
      "select-grasp",
    ].map((k) => ["tools/" + k, "perception"]),
  ),
  ...Object.fromEntries(
    ["offset", "ik", "plan", "execute"].map((k) => ["tools/" + k, "motion"]),
  ),
  ...Object.fromEntries(
    ["cap-model", "cap-start", "cap-continue"].map((k) => [
      "tools/" + k,
      "cap",
    ]),
  ),
};
// Render the original built-in names in English without renaming saved profiles.
export function profileDisplayName(id, name) {
  if (id === "openai" && name === "OpenAI 默认 / Default") return "OpenAI Default";
  if (id === "claude" && name === "Claude 默认 / Default") return "Claude Default";
  return name;
}
const reasonLevels = ["none", "low", "medium", "high", "xhigh"];
export async function openWorkbench(kind, c, api, sid, readyMessage = "") {
  if (kind === "recovery")
    return recoveryDialog({ api, modal: c.modal, esc: E, sid });
  const form = '<section class="wf-form"><div data-fields></div><p role="status">Loading…</p><details hidden><summary>Receipt details</summary><pre></pre></details></section>';
  const inline = kind === "profile";
  if (inline) c.host.innerHTML = form;
  else c.modal(names[kind], form);
  const root = (inline ? c.host : document.querySelector("#details")).querySelector(".wf-form"),
    fields = root.querySelector("[data-fields]"),
    msg = root.querySelector("[role=status]"),
    extra = root.querySelector("details");
  const get = (n) => fields.querySelector('[name="' + n + '"]')?.value ?? "",
    set = (n, v) => {
      fields.querySelector('[name="' + n + '"]').value = v ?? "";
    };
  const alive = () => root.isConnected && (inline || root.closest("dialog")?.open);
  const receipt = (v) => {
    if (!alive()) return;
    extra.hidden = false;
    extra.querySelector("pre").textContent = JSON.stringify(v, null, 2);
  };
  const ask = (s) => confirm(s);
  const num = (n) => {
    if (!get(n).trim() || !Number.isFinite(Number(get(n))))
      throw Error("Enter a valid number for " + n + ".");
    return Number(get(n));
  };
  const required = (n, t) => {
    if (!get(n).trim()) throw Error(t);
    return get(n).trim();
  };
  let execute = async () => {},
    change = () => {},
    locked = false;
  try {
    if (kind === "profile") {
      const s = await api("experiment/settings"),
        profiles = s.profiles || {},
        ids = Object.keys(profiles);
      fields.innerHTML =
        choose("mode", "Model mode", ["codex", "api"]) +
        box(
          "codex",
          "Codex model (blank uses station default)",
          s.codex_model,
        ) +
        choose("effort", "Codex reasoning", reasonLevels) +
        "<fieldset><legend>API profile</legend>" +
        choose("id", "Profile", [
          ...ids.map((i) => [i, profileDisplayName(i, profiles[i].name) || i]),
          ["", "Create a profile"],
        ]) +
        box("name", "Profile name") +
        choose("provider", "Provider", ["openai", "claude"]) +
        box("model", "API model") +
        box("url", "Endpoint") +
        box("env", "Server key environment variable") +
        choose("network", "Connection", ["proxy", "direct"]) +
        choose("apiEffort", "API reasoning", reasonLevels) +
        '</fieldset><div class="actions">' +
        btn("save", "Save settings") +
        btn("test", "Test saved API profile") +
        btn("delete", "Delete selected profile") +
        '</div><div data-delete-check hidden><p></p><div class="actions">' +
        btn("confirm-delete", "Confirm deletion") + btn("cancel", "Cancel") + "</div></div>";
      if (!alive()) return;
      const check = fields.querySelector("[data-delete-check]");
      let deleting = null;
      set("id", s.profile_id);
      set("mode", s.mode);
      set("effort", s.reasoning);
      const load = () => {
        const p = profiles[get("id")] || {};
        set("name", profileDisplayName(get("id"), p.name) || "");
        set("provider", p.provider || "openai");
        set("model", p.model);
        set("url", p.base_url);
        set("env", p.api_key_env);
        set("network", p.connection_mode || "proxy");
        set("apiEffort", p.reasoning || "medium");
      };
      load();
      change = (n) => {
        deleting = null;
        check.hidden = true;
        if (n === "id") load();
      };
      execute = async (k) => {
        const id = get("id");
        const confirmed = k === "confirm-delete" && deleting === id;
        deleting = null;
        check.hidden = true;
        if (k === "cancel") {
          fields.querySelector('[data-op="delete"]').focus();
          return;
        }
        if (k === "test") {
          if (!id) throw Error("Save the profile before testing.");
          return api("experiment/test-api", { profile_id: id });
        }
        if (k === "delete" || k === "confirm-delete") {
          const next = ids.find((x) => x !== id);
          if (!id || !next) throw Error("Keep at least one saved profile.");
          if (k === "delete") {
            deleting = id;
            check.querySelector("p").textContent = "Delete “" + (profileDisplayName(id, profiles[id]?.name) || id) + "”?";
            check.hidden = false;
            check.querySelector('[data-op="cancel"]').focus();
            return;
          }
          if (!confirmed) return;
          await api("experiment/delete-profile", {
            delete_profile_id: id,
            profile_id: s.profile_id === id ? next : s.profile_id,
            confirmed: true,
          });
        } else {
          const body = {
            mode: get("mode"),
            codex_model: get("codex"),
            reasoning: get("effort"),
          };
          if (body.mode === "api")
            Object.assign(body, {
              ...(id ? { profile_id: id } : { create_profile: true }),
              provider: get("provider"),
              ...(id && get("name") === profileDisplayName(id, profiles[id]?.name)
                ? {} : {profile_name: required("name", "Enter a profile name.")}),
              profile_reasoning: get("apiEffort"),
              profile: {
                model: required("model", "Enter the provider model ID."),
                base_url: required("url", "Enter the API endpoint."),
                api_key_env: get("env"),
                connection_mode: get("network"),
              },
            });
          await api("experiment/settings", body);
        }
        if (alive()) {
          c.onSaved();
          await openWorkbench(kind, c, api, sid, k === "confirm-delete" ? "Profile deleted." : "Settings saved.");
        }
        return;
      };
    } else if (kind === "preset") {
      const { presets = [] } = await api("experiment/presets");
      fields.innerHTML = presets.length
        ? choose(
            "id",
            "Saved task",
            presets.map((p) => [p.id, p.name]),
          ) + btn("delete", "Delete saved task")
        : "No saved tasks.";
      execute = async () => {
        if (!ask("Delete this task preset? Experiment records will be kept."))
          return;
        await api("experiment/presets-delete", {
          id: get("id"),
          confirmed: true,
        });
        await openWorkbench(kind, c, api, sid);
      };
    } else if (kind === "bind") {
      const d = await api("previews"),
        roles = Object.keys(d.roles || {}),
        devices = Object.entries(d.devices || {});
      fields.innerHTML =
        choose("role", "Camera role", roles) +
        choose("source", "Preview source", [["", "Unassigned"], ...devices]) +
        btn("bind", "Apply binding");
      change = () => set("source", d.roles[get("role")] || "");
      change();
      execute = async () => {
        if (!ask("Change this camera preview binding?")) return;
        const r = await api("previews/bind", {
          role: get("role"),
          source: get("source") || null,
        });
        d.roles = r.roles || d.roles;
        return r;
      };
    } else if (kind === "permit") {
      fields.innerHTML =
        box("reason", "Purpose of authorized motion") +
        box("distance", "Probe distance (m)", "", "number") +
        btn("permit", "Authorize motion");
      execute = async () => {
        const reason = required(
            "reason",
            "Describe the physical operation first.",
          ),
          distance = num("distance");
        if (!ask("Authorize physical motion on this station?")) return;
        await api("operator/authorize", {
          reason,
          probe_distance_m: distance,
          confirmed: true,
        });
        return { authorized: true };
      };
    } else if (kind === "hand") {
      fields.innerHTML =
        choose("side", "Gripper", ["left", "right"]) +
        choose("mode", "Command", ["Relative jog", "Absolute target"]) +
        box("delta", "Value (rad)", "", "number") +
        choose("endpoint", "Endpoint", ["open", "closed"]) +
        '<div class="actions">' +
        btn("acknowledge", "Acknowledge parked arm") +
        btn("read", "Read position") +
        btn("jog", "Jog gripper") +
        btn("record", "Record endpoint") +
        btn("discard", "Discard draft") +
        "</div>";
      execute = async (k) => {
        let b = { side: get("side") };
        if (
          k !== "read" &&
          !ask(
            "Confirm " +
              k +
              " for the " +
              b.side +
              " gripper" + (k === "jog" ? " (" + get("mode") + ", " + num("delta") + " rad)" : "") +
              "? Verify the empty gripper and workcell.",
          )
        )
          return;
        if (k === "acknowledge") b.confirmed = true;
        if (k === "jog")
          Object.assign(b, {
            [get("mode") === "Absolute target" ? "target_rad" : "delta_rad"]: num("delta"),
            request_id: crypto.randomUUID(),
          });
        if (k === "record") b.endpoint = get("endpoint") + "_rad";
        return api("gripper-calibration/" + k, b);
      };
    } else if (kind === "cap") {
      const [s, snapshot] = await Promise.all([api("cap/state"), api("state")]);
      const capabilities = snapshot.capabilities || {};
      const dual = capabilities.robot_backend === "arx_x5_2023_dual";
      const joint = dual && capabilities.synthetic === false && capabilities.station_phase === "active";
      const mock = !dual && capabilities.synthetic === true;
      if (!joint && !mock) {
        fields.innerHTML = `<p>${dual && capabilities.station_phase === "calibration" ?
          "Experiments and CaP tasks are disabled in the calibration-only workcell." :
          "No compatible CaP task is available in this session. A physical joint task requires the commissioned dual-arm station; a software mock task requires a mock adapter."}</p>`;
      } else {
        const task = joint ? "joint" : "mock";
        const taskName = joint ? "dual-joint-task" : "mock-reach-and-gripper";
        const canContinue = s.presentation?.can_continue === true && s.session_id &&
          s.task?.task_name === taskName && s.synthetic === capabilities.synthetic;
        const modes = joint ? ["configured", "codex"] : ["fixture", "configured", "codex"];
        fields.innerHTML =
          choose("mode", "Model", modes) +
          choose("task", "Task", [[task, joint ? "Dual-arm joint task" : "Mock loop"]]) +
          (joint ? box("goal", "Joint task goal") + box("reason", "Physical task authorization") : "") +
          (canContinue ? box("note", "Continuation message") : "") +
          '<div class="actions">' +
          btn("model", "Save model") +
          btn("start", "Start task") +
          (canContinue ? btn("continue", "Continue current task") : "") +
          "</div>";
        set("mode", modes.includes(s.selected_model) ? s.selected_model : modes[0]);
        execute = async (k) => {
          const model_mode = get("mode");
          if (k === "model") return api("cap/model", { mode: model_mode });
          if (!ask(joint ? "Authorize this dual-arm joint task? Both arms can move." :
            "Run this software mock task?")) return;
          if (k === "continue" && canContinue) {
            return api("cap/continue", {session: s.session_id, model_mode, message: get("note").trim()});
          }
          if (k !== "start") throw Error("Unsupported CaP action.");
          const body = { task, model_mode };
          if (joint) Object.assign(body, {
            goal: required("goal", "Enter the joint task goal."),
            confirmed: true,
            authorization: required("reason", "Describe the physical task you authorize."),
            probe_distance_m: 0.004,
          });
          return api("cap/start", body);
        };
      }
    } else if (kind === "motion" || kind === "perception") {
      await operatorBench(
        kind,
        fields,
        api,
        box,
        choose,
        btn,
        (fn, edit) => {
          execute = fn;
          change = edit;
        },
        get,
        set,
      );
    }
    if (alive()) msg.textContent = readyMessage;
  } catch (e) {
    if (alive()) {
      msg.textContent = e.message;
      if (inline) {
        fields.innerHTML = btn("retry", "Retry loading settings");
        fields.firstElementChild.onclick = () => openWorkbench(kind, c, api, sid);
      }
    }
    return;
  }
  fields.addEventListener("change", (ev) => change(ev.target.name));
  fields.addEventListener("click", async (ev) => {
    const b = ev.target.closest("[data-op]");
    if (!b || locked) return;
    locked = true;
    b.disabled = true;
    msg.textContent = "Checking…";
    try {
      const v = await execute(b.dataset.op);
      if (v !== undefined && alive()) {
        receipt(v);
        msg.textContent =
          v?.status === "failed"
            ? "Operation failed. Inspect the receipt before retrying."
            : v?.status === "accepted"
              ? "Request accepted. Check the operation receipt."
              : "Receipt received.";
      } else if (alive()) msg.textContent = "";
    } catch (e) {
      if (alive()) msg.textContent = e.message;
    } finally {
      locked = false;
      b.disabled = false;
    }
  });
}
export async function mountTeachPanel(root, api, sid, writable) {
  if (!root || root.firstElementChild) return;
  root.innerHTML = '<fieldset disabled aria-label="Teach and capture">' +
    choose("side", "Supported arm", ["left", "right"]) +
    '<label class="wf-check"><input type="checkbox" name="supported"> I am supporting the selected arm.</label>' +
    '<div class="actions"><button type="button" class="action" data-deadman disabled>Hold to guide</button><button type="button" class="action" data-teach-capture disabled>Capture</button></div></fieldset>' +
    '<p>Hold the button or Space to guide. Release to request position hold and keep supporting the arm. Check the pose, then click Capture to save one sample.</p>' +
    '<p data-teach-status role="status"></p><p data-sample-guidance></p><p data-sample-progress role="status"></p>';
  const batch = root.dataset.batch, msg = root.querySelector("[data-teach-status]"),
    fields = root.querySelector("fieldset"), select = fields.querySelector("[name=side]");
  root.querySelector("[data-sample-guidance]").textContent = sampleGuidance;
  if (!writable || !batch) {
    msg.textContent = !writable ? "Read-only preview." : "An open capture batch is required.";
    return;
  }
  msg.textContent = "Checking the station…";
  while (root.isConnected) {
    if (!document.hidden) {
      try {
        const [manual, snapshot] = await Promise.all([api("manual-control"), api("calibration/status")]);
        if (!root.isConnected) return;
        if (manual.session !== sid || typeof manual.owned !== "boolean")
          throw Error("Station session changed or control status unavailable. Refresh the page when the arm is holding.");
        if (manual.owned) {
          msg.innerHTML = 'Manual control is claimed. In the tab that owns it, choose Return control. <a href="#manual/guide">Open manual control →</a>';
        } else if (snapshot.session?.id !== batch) {
          msg.textContent = "Waiting for the current capture batch…";
        } else {
          installTeach(root, fields.querySelector("[data-deadman]"), msg, api, () => select.value, batch, snapshot.session);
          fields.disabled = false;
          msg.textContent = "";
          return;
        }
      } catch (e) {
        if (root.isConnected) msg.textContent = e.message;
      }
    }
    await new Promise(resolve => setTimeout(resolve, 1500));
  }
}

function installTeach(root, button, msg, api, side, batch, session) {
  const progress = root.querySelector("[data-sample-progress]");
  root.querySelector("[data-sample-guidance]").textContent = sampleGuidance;
  function drawSamples() {
    const rows = session.samples || [], arm = side(),
      saved = rows.filter(r => r.side === arm), rms = saved.at(-1)?.rms_px,
      metric = x => Number.isFinite(x) ? x.toFixed(3) + " px" : "—";
    progress.textContent = `Left: ${sampleProgress(rows.filter(r => r.side === "left").length)}. Right: ${sampleProgress(rows.filter(r => r.side === "right").length)}. Next ${arm} sample #${saved.length + 1}. ` +
      (saved.length ? `Last ${arm} sample #${saved.length} · reprojection RMS: wrist ${metric(rms?.wrist)}, global ${metric(rms?.global)}.` : "No reprojection measurement yet.");
  }
  drawSamples();
  let finishing = false;
  let intent = 0,
    held = false,
    token = null,
    timer,
    taking = false;
  const enabled = () =>
    root.isConnected &&
    !document.hidden &&
    root.querySelector("[name=supported]")?.checked;
  const capture = root.querySelector("[data-teach-capture]");
  let guideSide, holdReceipt = null, saving = false;
  function forgetHold() {
    holdReceipt = null;
    capture.disabled = true;
  }
  function completedHold(snapshot, arm) {
    const t = snapshot.teach;
    return snapshot.session?.id === batch && t?.active === false && t.side === arm &&
      t.phase === "held" && !t.error && t.receipt ? JSON.stringify(t.receipt) : null;
  }
  const release = async () => {
    if (!held) return;
    held = false;
    const n = ++intent, t = token, arm = guideSide;
    clearTimeout(timer);
    token = null;
    if (!t) return;
    finishing = true;
    try {
      await api("calibration/release", { token: t });
      msg.textContent = "Hold requested. Keep supporting the arm. No sample saved.";
      const deadline = Date.now() + 45000;
      while (root.isConnected && Date.now() < deadline && n === intent) {
        const state = await api("calibration/status");
        if (n !== intent || arm !== side()) return;
        if (state.session?.id !== batch || state.teach?.side !== arm || state.teach?.error)
          throw Error(state.teach?.error || "Batch or teaching session changed.");
        if (state.teach.active === false) {
          holdReceipt = completedHold(state, arm);
          capture.disabled = !holdReceipt;
          msg.textContent = holdReceipt ? "Hold command completed. Check the arm, then click Capture. No sample saved."
            : "No completed hold. No sample saved.";
          return;
        }
        await new Promise(resolve => setTimeout(resolve, 200));
      }
      if (n === intent) msg.textContent = "Hold unconfirmed. Keep supporting the arm. No sample saved.";
    } catch (e) {
      forgetHold();
      msg.textContent = "Hold unconfirmed. Keep supporting the arm. " + e.message;
    } finally {
      finishing = false;
    }
  };
  capture.onclick = async () => {
    if (capture.disabled || !holdReceipt || saving || held || finishing) return;
    saving = true;
    capture.disabled = true;
    const arm = side(), receipt = holdReceipt;
    const select = root.querySelector("[name=side]");
    select.disabled = true;
    msg.textContent = "Checking the hold before capture…";
    try {
      const state = await api("calibration/status");
      if (!root.isConnected || document.hidden) return;
      if (completedHold(state, arm) !== receipt) throw Error("The hold or batch changed. Guide and hold again.");
      msg.textContent = "Capturing the wrist and global images…";
      const result = await api("calibration/capture", {id: batch, side: arm});
      const last = result.samples?.at(-1);
      if (result.id !== batch || !last?.id || last.side !== arm || state.session.samples.some(s => s.id === last.id))
        throw Error("Sample receipt unconfirmed. Check Samples & results.");
      session = result;
      drawSamples();
      msg.textContent = `Saved ${arm} sample #${session.samples.filter(s => s.side === arm).length}.`;
    } catch (e) {
      msg.textContent = "Capture not confirmed. Check Samples & results. " + e.message;
    } finally {
      forgetHold();
      select.disabled = false;
      saving = false;
    }
  };
  async function start() {
    if (held || taking || finishing || saving || !enabled()) return;
    forgetHold();
    guideSide = side();
    held = true;
    taking = true;
    const n = ++intent;
    try {
      const r = await api("calibration/prepare", {
        id: batch,
        side: side(),
        confirmed: true,
      });
      if (!r.token) throw Error("Teach token unavailable.");
      if (!enabled() || !held || n !== intent) {
        await api("calibration/release", { token: r.token });
        return;
      }
      token = r.token;
      const pulse = async () => {
        if (!held || !enabled() || n !== intent) {
          if (n === intent) await release();
          return;
        }
        try {
          const phase = await api("calibration/heartbeat", { token: r.token });
          if (n === intent && held) {
            msg.textContent =
              "Teaching · " + (phase.phase || "waiting for feedback");
            timer = setTimeout(pulse, 140);
          }
        } catch (e) {
          if (n === intent) {
            await release();
            msg.textContent = "Keep supporting the arm. " + e.message;
          }
        }
      };
      await pulse();
    } catch (e) {
      if (n === intent) {
        await release();
        msg.textContent = e.message;
      }
    } finally {
      taking = false;
    }
  }
  button.onpointerdown = (e) => {
    if (e.button === 0) {
      button.setPointerCapture(e.pointerId);
      void start();
    }
  };
  button.onpointerup = () => void release();
  button.onpointercancel = button.onlostpointercapture = () => void release();
  button.onkeydown = (e) => {
    if (e.code === "Space") {
      e.preventDefault();
      if (!e.repeat) void start();
    }
  };
  const ctl = new AbortController(),
    opts = { signal: ctl.signal };
  window.addEventListener(
    "keyup",
    (e) => {
      if (e.code === "Space" && held) void release();
    },
    opts,
  );
  for (const ev of ["blur", "pagehide", "hashchange"])
    window.addEventListener(ev, release, opts);
  document.addEventListener(
    "visibilitychange",
    () => {
      if (document.hidden) void release();
    },
    opts,
  );
  root.addEventListener("change", ev => {
    void release();
    if (ev.target.name === "side") {
      intent++;
      forgetHold();
      root.querySelector("[name=supported]").checked = false;
      drawSamples();
    }
    button.disabled = !root.querySelector("[name=supported]").checked;
  }, opts);
  button.addEventListener("blur", release, opts);
  const dispose = () => {
    void release();
    ctl.abort();
    observer.disconnect();
  };
  const observer = new MutationObserver(() => {
    if (!root.isConnected) dispose();
  });
  observer.observe(document.getElementById("main"), { childList: true, subtree: true });
}
async function operatorBench(
  kind,
  fields,
  api,
  box,
  choose,
  btn,
  wire,
  get,
  set,
) {
  const catalog = await api("operator"),
    tools = new Map(catalog.tools.map((t) => [t.name, t]));
  const perception = kind === "perception",
    handles = new Map();
  const actions = perception
    ? [
        ["get_observation", "Freeze observation"],
        ["segment_text", "Segment text"],
        ["localize_object", "Localize object"],
        ["mask_to_point_cloud", "Project mask"],
        ["estimate_geometry", "Estimate geometry"],
        ["generate_grasps", "Generate grasps"],
        ["select_grasp", "Select grasp"],
      ]
    : [
        ["get_robot_state", "Read measured pose"],
        ["solve_ik", "Check inverse kinematics"],
        ["plan_motion", "Plan movement"],
        ["execute_trajectory", "Execute this plan"],
      ];
  fields.innerHTML =
    (perception
      ? choose("camera", "Camera", ["global", "left_wrist", "right_wrist"]) +
        box("query", "Object description") +
        box("index", "Mask index", "0", "number") +
        box("count", "Maximum candidates", "8", "number")
      : choose("side", "Arm", ["left", "right"]) +
        '<p>Read the measured pose first. Edit the target in its reported frame.</p><div class="fields">' +
        ["x", "y", "z", "qw", "qx", "qy", "qz"]
          .map((k, i) =>
            box(
              k,
              i < 3 ? k.toUpperCase() + " (m)" : k.toUpperCase(),
              "",
              "number",
            ),
          )
          .join("") +
        "</div>") +
    '<div class="actions">' +
    actions
      .map(([k, l]) =>
        tools.get(k)?.supported
          ? btn(k, l)
          : "<span>" + E(l) + " · unavailable</span>",
      )
      .join("") +
    "</div>";
  let poseFrame = null,
    signature = null,
    obs = null;
  const inputs = () =>
    JSON.stringify(
      [...fields.querySelectorAll("input,select")].map((x) => x.value),
    );
  const invalidate = () => {
    handles.clear();
    signature = null;
  };
  fields.addEventListener("input", (ev) => {
    if (
      !perception ||
      ev.target.name === "camera" ||
      ev.target.name === "query"
    ) {
      invalidate();
      if (ev.target.name === "camera") obs = null;
    } else if (ev.target.name === "index") {
      for (const k of [
        "mask_to_point_cloud",
        "estimate_geometry",
        "generate_grasps",
        "select_grasp",
      ])
        handles.delete(k);
    } else if (ev.target.name === "count") {
      handles.delete("generate_grasps");
      handles.delete("select_grasp");
    }
  });
  wire(
    async (k) => {
      const needHandle = (op) => {
        const h = handles.get(op);
        if (!h)
          throw Error(
            "Run " + op.replaceAll("_", " ") + " for the current inputs first.",
          );
        return { $ref: h };
      };
      const num = (k) => {
        const v = get(k);
        if (!v.trim() || !Number.isFinite(+v))
          throw Error("Enter a valid " + k + " value.");
        return Number(v);
      };
      const cam = get("camera"),
        query = get("query").trim(),
        side = get("side"),
        a = {},
        original = inputs();
      const frame = () => {
        if (!poseFrame || poseFrame.side !== side)
          throw Error("Read the selected arm’s measured pose first.");
        return {
          $pose: {
            frame: poseFrame.frame,
            position: ["x", "y", "z"].map(num),
            quaternion_wxyz: ["qw", "qx", "qy", "qz"].map(num),
          },
        };
      };
      if (perception && k !== "get_observation" && !obs)
        throw Error("Freeze an observation first.");
      if (k === "segment_text" || k === "localize_object") {
        if (!query) throw Error("Enter an object description.");
        Object.assign(
          a,
          k === "segment_text"
            ? { camera_name: cam, text: query }
            : { camera_name: cam, query, target_frame: "left_base" },
        );
      }
      if (k === "mask_to_point_cloud" || k === "generate_grasps") {
        const index = num("index");
        if (!Number.isInteger(index) || index < 0)
          throw Error("Choose a valid mask index.");
        Object.assign(
          a,
          {
            mask: {
              ...needHandle("segment_text"),
              path: ["segmentations", index],
            },
            camera_name: cam,
          },
          k === "mask_to_point_cloud"
            ? { target_frame: "left_base" }
            : { max_candidates: num("count") },
        );
      }
      if (k === "estimate_geometry")
        a.point_cloud = needHandle("mask_to_point_cloud");
      if (k === "select_grasp")
        Object.assign(a, {
          grasps: needHandle("generate_grasps"),
          strategy: "top_down",
        });
      if (k === "solve_ik")
        Object.assign(a, { arm: side, target_pose: frame() });
      if (k === "plan_motion") {
        signature = null;
        handles.delete(k);
        Object.assign(a, { arm: side, goal: frame() });
      }
      if (k === "execute_trajectory") {
        if (signature !== original)
          throw Error("Plan the current target first.");
        a.trajectory = { ...needHandle("plan_motion"), path: ["trajectory"] };
        if (
          !confirm(
            "Execute this reviewed " +
              side +
              " arm trajectory on the physical station?",
          )
        )
          return;
        signature = null;
        handles.delete("plan_motion");
      }
      if (k === "get_observation") {
        invalidate();
        obs = null;
      }
      const req = crypto.randomUUID();
      await api("operator/call", {
        request_id: req,
        operation: k,
        arguments: a,
      });
      for (let i = 0; i < 150; i++) {
        if (!fields.isConnected) return;
        const j = (await api("state")).jobs?.[req];
        if (j && !["accepted", "running"].includes(j.status)) {
          if (j.status !== "completed" || j.result?.value?.ok === false)
            throw Error(
              (j.error || j.result?.value?.error?.message || "Request failed") +
                ". Inspect Hardware and the execution receipt.",
            );
          if (original !== inputs())
            return {
              status: "completed",
              message: "Inputs changed. Plan or capture again.",
              request_id: req,
            };
          const r = j.result;
          if (r?.handle) handles.set(k, r.handle);
          if (k === "get_observation") obs = r?.observation_id || r?.handle;
          if (k === "get_robot_state") {
            const pose = r?.value?.end_effector_poses?.[side];
            if (pose) {
              poseFrame = { side, frame: pose.frame };
              ["x", "y", "z", "qw", "qx", "qy", "qz"].forEach((n, i) =>
                set(n, [...pose.position, ...pose.quaternion_wxyz][i]),
              );
            } else
              throw Error(
                "Measured pose unavailable. Inspect both arm connections.",
              );
          }
          if (k === "plan_motion") signature = original;
          return r;
        }
        await new Promise((done) => setTimeout(done, 400));
      }
      return {
        status: "pending",
        request_id: req,
        message:
          "Check the original job in Advanced tools. Do not repeat the command.",
      };
    },
    (name) => {
      if (name === "side") poseFrame = null;
    },
  );
}
