// A single receipt follows an explicit recovery across a managed Runtime restart.
const storageKey = "arx.studio.recovery.v1";
function pending(id) {
  try {
    if (id === null) sessionStorage.removeItem(storageKey);
    else if (id !== undefined) sessionStorage.setItem(storageKey, id);
    return sessionStorage.getItem(storageKey);
  } catch {
    return null;
  }
}
export function recoveryRequirements(h, m) {
  const r = h.robot || {},
    arms = Object.values(r.arms || {}),
    can = Object.values(r.can || {});
  const native = !!r.native_fault || can.some((c) => c.up === false);
  const guide = Object.values(m.stop?.manual_override?.arms || {}).some((a) =>
    ["countdown", "drag"].includes(a.phase),
  );
  const problem = !!(
    native ||
    h.faulted ||
    h.data_fault ||
    h.recovery_requires_inspection ||
    r.client_lost ||
    Object.values(h.cameras || {}).some((c) => !c.available)
  );
  const block =
    !h.session_id ||
    h.session_id !== m.session ||
    r.stale ||
    arms.length !== 2 ||
    arms.some((a) => a.stale)
      ? "Device feedback is unavailable. Inspect Hardware and wait for fresh readings."
      : h.busy || h.task_busy || m.busy
        ? "An operation is active. Wait for its receipt before recovery."
        : guide || m.teach?.active
          ? "Hold the guided arm in Manual control before recovery."
          : m.owned
            ? "Manual control is claimed. Return control from the owning tab before recovery."
            : arms.some((a) => a.available === false) &&
                !native &&
                !r.client_lost
              ? "Inspect the arm connection in Hardware before recovery."
              : "";
  const power = can.some((c) => c.up === false) ? null : r.power_feedback;
  const powerBlock =
    power === "active_undervoltage"
      ? "Motors still report undervoltage. Keep the arms supported and check the station power supply."
      : ["verifying", "unverified_voltage_feedback"].includes(power)
        ? "Checking live motor feedback. Recovery waits for fresh readings from both arms."
        : "";
  return {
    problem,
    power,
    block: block || powerBlock,
    support: native || arms.some((a) => !a.holding),
    inspect: !!h.recovery_requires_inspection,
  };
}
const messages = {
  manual_control_active_or_changed:
    "Return control in Manual control, then recheck the station here.",
  manual_control_active:
    "Return control in Manual control, then recheck the station here.",
  recovery_manual_control_owned:
    "Return control in Manual control. If the original tab is gone, explicitly take control here and then return it.",
  restore_current_hold_outcome_unknown_no_retry:
    "The hold outcome is unknown. Support both arms and inspect the devices and receipt before any further action.",
};
export async function recoveryDialog({ api, modal, esc, sid }) {
  modal(
    "Device recovery",
    '<div data-recovery-form><p role="status">Reading station…</p><div data-checks></div><div data-receipt></div></div>',
  );
  const root = document.querySelector("[data-recovery-form]"),
    status = root.querySelector("[role=status]"),
    checks = root.querySelector("[data-checks]"),
    receipt = root.querySelector("[data-receipt]");
  let signature = "",
    busy = false,
    latest = null,
    request = pending(),
    trackingSince = Date.now(),
    timer;
  const alive = () => root.isConnected && root.closest("dialog")?.open;
  const check = (name, label) =>
    '<label class="wf-check"><input type="checkbox" name="' +
    name +
    '"> ' +
    label +
    "</label>";
  async function read() {
    const [h, m, c] = await Promise.all([
      api("health"),
      api("manual-control"),
      api("recovery"),
    ]);
    if (h.session_id && h.session_id !== sid && m.session === h.session_id) {
      location.reload();
      throw Error("Station session changed. Reopening the new session.");
    }
    return { h, m, c, q: recoveryRequirements(h, m) };
  }
  function key({ h, m, q }) {
    return JSON.stringify([
      h.session_id,
      m.epoch,
      m.version,
      q,
      h.robot.native_fault,
      m.stop?.receipt?.request_id,
      Object.entries(h.robot.arms || {}).map(([s, a]) => [s, a.mode, a.fault]),
    ]);
  }
  function paint(v) {
    latest = v;
    const { h, m, c, q } = v,
      tracking = request && c.request_id === request;
    const waiting = !!request && (!tracking || c.status === "running");
    const inProgress = waiting || c.status === "running";
    const verified =
      !q.problem &&
      !q.block &&
      m.stop?.latched &&
      c.status === "completed" &&
      c.result?.hold?.accepted === true &&
      c.result?.stop_request_id &&
      c.result.stop_request_id === m.stop.receipt?.request_id &&
      Object.values(h.robot.arms || {}).every(
        (a) => a.available && a.holding && a.mode === "JOINT",
      );
    const canForget =
      waiting &&
      !tracking &&
      c.status !== "running" &&
      Date.now() - trackingSince >= 30000;
    const k = key(v) + inProgress + Boolean(verified) + h.paused + canForget;
    if (signature !== k) {
      signature = k;
      checks.innerHTML = q.block
        ? '<a class="action" data-leave href="' +
          (m.owned || m.teach?.active || q.block.startsWith("Hold")
            ? "#manual/guide"
            : "#hardware") +
          '">' +
          (m.owned || m.teach?.active || q.block.startsWith("Hold")
            ? "Open manual control"
            : "Inspect hardware") +
          " →</a>"
        : q.problem && !inProgress
          ? (q.support && q.power !== "retained_protection"
              ? check(
                  "support",
                  "Both arms and the load are physically supported. Motor control may stop.",
                )
              : "") +
            (q.inspect
              ? check(
                  "inspect",
                  "I inspected the interrupted action and the physical scene.",
                )
              : "") +
            (q.power === "retained_protection"
              ? '<button class="action" data-begin>Arms and load supported · recover</button>'
              : '<button class="action" data-begin>Recover devices</button>')
          : verified && !inProgress
            ? '<button class="action" data-clear>Clear software stop</button>'
            : !q.problem &&
                !q.block &&
                !inProgress &&
                !m.stop?.latched &&
                h.paused
              ? '<button class="action" data-restore>Restore controls</button>'
              : "";
    }
    if (canForget && !checks.querySelector("[data-forget]"))
      checks.insertAdjacentHTML(
        "beforeend",
        '<button class="action" data-forget>Stop tracking missing receipt</button>',
      );
    status.textContent = inProgress
      ? waiting && !tracking
        ? "Waiting for the original recovery receipt. No request has been repeated."
        : "Recovery in progress · " +
          String(c.step || "checking").replaceAll("_", " ")
      : q.block ||
        (q.power === "retained_protection"
          ? "All 14 motors report no current fault. Controller protection remains latched. Support both arms and the load before restarting control."
          : q.problem
            ? "Inspect the affected device. Recovery may restart the controller and hold the measured position."
            : "Both arms and cameras report ready. Recovery does not resume an experiment.");
    const errors = Object.entries(h.robot.arms || {})
      .filter(([, a]) => a.fault)
      .map(
        ([side, a]) => "<p><b>" + esc(side) + "</b> · " + esc(a.fault) + "</p>",
      )
      .join("");
    const last = c.error
      ? messages[c.error] || c.error
      : String(c.step || "").replaceAll("_", " ");
    receipt.innerHTML =
      (errors
        ? "<details><summary>Native fault details</summary>" +
          errors +
          "</details>"
        : "") +
      (c.status && c.status !== "idle"
        ? "<p>Recovery receipt · " + esc(c.status) + " · " + esc(last) + "</p>"
        : "") +
      (m.stop?.latched
        ? "<p>Software stop remains latched. After resolving device faults, return to Safety &amp; recovery.</p>"
        : "");
    if (tracking && c.status !== "running") {
      pending(null);
      request = null;
    }
    const button = checks.querySelector("[data-begin]");
    if (button)
      button.disabled = !!(
        busy ||
        inProgress ||
        [...checks.querySelectorAll("input")].some((x) => !x.checked)
      );
  }
  async function poll() {
    if (!alive()) return;
    if (!busy)
      try {
        const v = await read();
        if (alive() && !busy) paint(v);
      } catch (e) {
        if (alive() && !busy) {
          status.textContent =
            (request
              ? "Reconnecting to the recovery receipt. No request was repeated. "
              : "") + e.message;
          checks.replaceChildren();
          signature = "";
        }
      }
    if (alive()) timer = setTimeout(poll, 1000);
  }
  checks.addEventListener("input", () => {
    if (latest) paint(latest);
  });
  root.addEventListener("click", async (e) => {
    if (e.target.closest("[data-forget]")) {
      if (
        !confirm(
          "This only clears browser tracking. Check the station and receipt before considering another recovery. No command will be sent.",
        )
      )
        return;
      pending(null);
      request = null;
      signature = "";
      if (latest) paint(latest);
      return;
    }
    if (e.target.closest("[data-leave]")) root.closest("dialog").close();
    const clear = e.target.closest("[data-clear]"),
      restore = e.target.closest("[data-restore]");
    if (clear || restore) {
      if (busy || request || !latest) return;
      const baseline = key(latest);
      busy = true;
      (clear || restore).disabled = true;
      try {
        const v = await read();
        if (
          !alive() ||
          key(v) !== baseline ||
          v.q.block ||
          v.q.problem ||
          v.c.status === "running"
        )
          throw Error(
            "Station conditions changed. Review the latest readings.",
          );
        if (clear) {
          const id = v.m.stop?.receipt?.request_id;
          if (
            !id ||
            !v.m.stop?.latched ||
            v.c.result?.stop_request_id !== id ||
            !v.c.result?.hold?.accepted
          )
            throw Error("Check the current stop receipt.");
          await api("emergency-stop/release", {
            confirmed: true,
            expected_stop_id: id,
          });
        } else if (v.m.stop?.latched === false && v.h.paused) {
          await api("pause", { paused: false });
        }
      } catch (e) {
        status.textContent = e.message;
      } finally {
        busy = false;
        signature = "";
      }
      return;
    }
    if (!e.target.closest("[data-begin]") || busy || request) return;
    const support =
        latest?.q.power === "retained_protection" ||
        !!checks.querySelector("[name=support]")?.checked,
      inspect = !!checks.querySelector("[name=inspect]")?.checked;
    const before = latest;
    busy = true;
    checks.querySelector("[data-begin]").disabled = true;
    try {
      const v = await read();
      if (
        !alive() ||
        key(v) !== key(before) ||
        v.c.status === "running" ||
        !v.q.problem ||
        v.q.block ||
        (v.q.support && !support) ||
        (v.q.inspect && !inspect)
      )
        throw Error(
          "Station conditions changed. Review the latest readings before recovery.",
        );
      request = crypto.randomUUID();
      trackingSince = Date.now();
      pending(request);
      await api("recovery", {
        request_id: request,
        hardware_supported: support,
        inspection_confirmed: inspect,
      });
      status.textContent =
        "Recovery submitted. Waiting for the original receipt.";
    } catch (e) {
      status.textContent = e.message;
      if (e.httpStatus >= 400 && e.httpStatus < 500) {
        pending(null);
        request = null;
      }
    } finally {
      busy = false;
      signature = "";
    }
  });
  await poll();
}
