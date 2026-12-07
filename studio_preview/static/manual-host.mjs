import { nextStep } from "./manual-errors.mjs";
import { manualWorkspace } from "./manual.mjs";
export function mountNativeManual(root, alert, stop, boundSession = null) {
  const endpoint = "/api/hardware/manual-control";
  let token = "",
    sid = "",
    generation = 0,
    online = false,
    stopSupported = false;
  const uncertainStop =
    "Stop not confirmed. Keep clear and use the physical E-stop in an emergency. Check the stop receipt in Safety & recovery.";
  let stopWarning = false,
    stopAttempt = 0,
    lastReceipt = null,
    stopBaseline = null;
  async function send(url, body) {
    let r, value;
    try {
      r = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Console-Request": "1",
          "X-Session-Id": sid,
          "X-Manual-Control": token,
        },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(15000),
      });
      value = await r.json();
    } catch {
      throw Error("Command reply unavailable. " + nextStep("outcome_unknown"));
    }
    if (!r.ok)
      throw Error(
        String(value?.error || "Request not confirmed").replaceAll("_", " ") +
          ". " +
          (value?.next_step || nextStep(value?.error)),
      );
    return value;
  }
  const workspace = manualWorkspace(root, async (action, args, s) => {
    if (!online || !sid || s.session !== sid)
      throw Error(
        "Station unavailable. Check the connection in the authorized console and reopen Manual control.",
      );
    generation++;
    try {
      if (action.startsWith("stop_")) {
        const reply = await send("/api/hardware/emergency-stop/manual", {
          action: {
            stop_open: "open_gripper",
            stop_guide: "guide",
            stop_hold: "hold",
          }[action],
          side: args.side,
          delay_s: args.delay_s ?? 0,
          expected_stop_id: args.expected_stop_id,
          confirmed: true,
          request_id: crypto.randomUUID(),
        });
        if (reply.manual_receipt?.accepted !== true)
          throw Error(
            "Manual action not confirmed. Check the arm and the stop receipt.",
          );
        return reply;
      }
      const v = await send(endpoint, {
        epoch: s.epoch,
        version: s.version,
        run: s.run,
        action,
        args,
      });
      if (v.token) token = v.token;
      if (v.released) token = "";
      return v;
    } finally {
      await refresh();
    }
  });
  async function refresh() {
    const n = ++generation;
    try {
      const r = await fetch(endpoint, {
        cache: "no-store",
        headers: { "X-Manual-Control": token },
        signal: AbortSignal.timeout(6000),
      });
      if (!r.ok) throw Error();
      const s = await r.json();
      if (n !== generation) return;
      if (boundSession && s.session !== boundSession)
        throw Error("Session changed");
      if (s.session !== sid) token = "";
      sid = s.session;
      const receiptId = s.stop?.receipt?.request_id || null;
      // A fresh accepted latch confirms the current station state. An older
      // receipt, another session or ordinary successful poll cannot clear the warning.
      if (
        stopWarning &&
        stopBaseline?.session === sid &&
        s.stop?.latched === true &&
        receiptId &&
        receiptId !== stopBaseline.receipt &&
        s.stop.receipt.targets_accepted === true
      )
        stopWarning = false;
      lastReceipt = receiptId;
      online = s.online;
      stopSupported = !!(s.enabled && sid && s.stop?.supported === true);
      if (stop) stop.disabled = !stopSupported;
      workspace.update(s);
      alert.textContent = stopWarning
        ? uncertainStop
        : s.stop?.latched
          ? s.stop.receipt?.targets_accepted === true
            ? "Software stop latched. Check standstill on site."
            : "Hold not confirmed. Keep clear and check both arms on site."
          : s.faulted
            ? "Station fault. Inspect the affected device in the authorized console."
            : s.paused
              ? "Controls paused. Take manual control to restore dispatch."
              : "";
    } catch {
      if (n !== generation) return;
      online = false;
      if (stop) stop.disabled = !stopSupported;
      workspace.update({ online: false });
      alert.textContent = stopWarning
        ? uncertainStop
        : "Station feedback unavailable. Check the workcell on site and the Runtime connection in the authorized console.";
    }
  }
  if (stop)
    stop.onclick = async () => {
      const attempt = ++stopAttempt;
      stopBaseline = { session: sid, receipt: lastReceipt };
      stopWarning = true;
      alert.textContent = uncertainStop;
      try {
        const reply = await send("/api/hardware/emergency-stop", {});
        if (attempt !== stopAttempt) return;
        stopWarning = !(
          reply?.latched === true &&
          reply.receipt?.request_id &&
          reply.receipt.targets_accepted === true
        );
        await refresh();
      } catch {
        if (attempt === stopAttempt) alert.textContent = uncertainStop;
      }
    };
  async function poll() {
    if (!document.hidden && (root.isConnected || stop)) await refresh();
    setTimeout(poll, 1250);
  }
  poll();

  return workspace;
}
if (document.querySelector("#manual"))
  mountNativeManual(
    document.querySelector("#manual"),
    document.querySelector("#native-status"),
    document.querySelector("[data-native-stop]"),
  );
