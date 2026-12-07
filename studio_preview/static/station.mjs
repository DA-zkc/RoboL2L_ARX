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
  "hardware/bind-camera": "observe-panel/arx-views",
  "hardware/arm": "motion-panel/arm",
  "hardware/calibrate-gripper": "observe-panel/hand-calibration",
  "safety/manual-guide": "#manual/guide",
  "safety/manual-hold": "#manual/guide",
  "safety/manual-open": "#manual/gripper",
  "safety/recover-devices": "experiment-panel/exp-recovery-card",
  "calibration/prepare": "calibrate",
  "tools/observe": "observe-panel/observe",
  "tools/measure": "perception-panel/perception-freeze",
  "tools/offset": "motion-panel/offset",
  "tools/ik": "motion-panel/ik",
  "tools/plan": "motion-panel/plan",
  "tools/execute": "motion-panel/execute",
  "tools/gripper": "#manual/gripper",
  "tools/segment": "perception-panel/segment",
  "tools/localize": "perception-panel/localize",
  "tools/project": "perception-panel/project",
  "tools/geometry": "perception-panel/geometry",
  "tools/grasps": "perception-panel/grasps",
  "tools/select-grasp": "perception-panel/select-grasp",
  "tools/cap-model": "cap-panel/cap-model",
  "tools/cap-start": "cap-panel/cap-start",
  "tools/cap-continue": "cap-panel/cap-continue",
  "tools/cap-prepare": "cap-panel/cap-prepare",
  "tools/end-session": "launcher",
  "library/profile": "experiment-panel/exp-settings",
  "library/delete-profile": "experiment-panel/exp-settings",
  "library/delete-preset": "experiment-panel/exp-preset-box",
};
const label = {
  "safety/software-stop": "Software stop",
  "experiment/start": "Start experiment",
  "experiment/replay": "Reset and replay this version",
  "library/profile": "Open model profile editor",
  "calibration/prepare": "Open supported-arm teaching",
  "safety/recover-devices": "Inspect and recover devices",
};
export function stationButton(g, k, caption, parameters) {
  const key = g + "/" + k,
    name = caption || label[key] || readable(k),
    link = specialized[key];
  if (link) {
    const [panel, focus] = link.split("/");
    const href = link.startsWith("#")
      ? link
      : link === "launcher"
        ? "http://127.0.0.1:8772/station"
        : link === "calibrate"
          ? "/hardware/calibration?lang=en"
          : "/hardware?focus=" + focus + "&lang=en#" + panel;
    return `<a class="action" href="${href}">${esc(name)} →</a>`;
  }
  if (g === "calibration" && ["activate", "restore"].includes(k)) return ""; // The installed solver saves a report; deployment is a separate maintenance operation.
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
    throw Error(
      [value.error, value.next_step || nextStep(value.error)].join(" · "),
    );
  return value;
}
async function softwareStop() {
  const seq = ++lastStop;
  document.querySelector("#details")?.close();
  location.hash = "safety";
  const msg = document.querySelector("#station-stop-message");
  msg.textContent = "Stop requested. Check standstill on site.";
  try {
    const v = await api("emergency-stop", {});
    if (seq !== lastStop) return;
    msg.textContent =
      v.latched && v.receipt?.request_id && v.receipt?.targets_accepted === true
        ? "Last stop request accepted. Check standstill and the current latch on site."
        : "Hold not confirmed. Keep clear and use the physical E-stop in an emergency. Check both arm receipts.";
  } catch {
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
  inFlight = true;
  b.disabled = true;
  report("");
  try {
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
          for (const v of [d.speed, d.reset])
            need(
              Number.isFinite(Number(v)) && Number(v) > 0,
              "Enter positive experiment and reset speed multipliers.",
            );
          const target = need(
            c.reviewedPose &&
              c.reviewedPose === e.fixed_initial_pose?.id &&
              c.reviewedPose,
            "Save a starting pose in Hardware before starting.",
          );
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
        if (
          !confirm(
            cont
              ? "Return both arms and continue this experiment?"
              : "Return both arms to this run’s saved target?",
          )
        )
          return;
        path = cont ? "experiment/authorize-reset" : "experiment/return";
        body = {
          ...exp(),
          ...ok(),
          ...(cont
            ? { expected_attempt: e.attempts, note: field("operator-note") }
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
        if (!confirm("Apply the selected physical preparation to this review?"))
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
          body.endpoint = field("endpoint").toLowerCase();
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
        "auto-capture": "auto-start",
        "cancel-capture": "auto-cancel",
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
        if (["capture", "auto-capture", "park", "recheck-hold"].includes(k))
          body.side = need(side, "Select the affected arm in Board & capture.");
        if (k === "auto-capture") {
          if (
            !confirm(
              "Support the selected arm before starting hand-guided capture. Continue?",
            )
          )
            return;
          Object.assign(body, {
            window_s: Number(field("window")),
            joint_range_rad: Number(field("jrange")),
          });
        }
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
      "This operation is available in the station diagnostics panel.",
    );
    const result = await api(path, body);
    if (details) c.modal(readable(k) + " receipt", c.pre(result));
    else {
      document.querySelector("#details")?.close();
      report(
        result?.id
          ? "Request submitted. Check the operation receipt in Safety & recovery."
          : "Request accepted. Check the updated station state.",
      );
    }
    await c.refresh();
  } catch (err) {
    report(err.message || nextStep("outcome_unknown"));
  } finally {
    inFlight = false;
    b.disabled = false;
  }
}
