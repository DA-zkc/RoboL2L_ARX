import { manualWorkspace } from "./manual.mjs";
const endpoint = "/api/hardware/manual-control",
  alert = document.querySelector("#native-status"),
  stop = document.querySelector("[data-native-stop]");
let token = "",
  sid = "",
  generation = 0,
  online = false,
  stopSupported = false;
async function send(url, body) {
  const r = await fetch(url, {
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
  const value = await r.json();
  if (!r.ok)
    throw Error(
      String(value.error || "Request not confirmed").replaceAll("_", " "),
    );
  return value;
}
const workspace = manualWorkspace(
  document.querySelector("#manual"),
  async (action, args, s) => {
    if (!online || !sid || s.session !== sid)
      throw Error("Station unavailable");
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
  },
);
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
    if (s.session !== sid) token = "";
    sid = s.session;
    online = s.online;
    stopSupported = !!(s.enabled && sid && s.stop?.supported === true);
    stop.disabled = !stopSupported;
    workspace.update(s);
    alert.textContent = s.stop?.latched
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
    stop.disabled = !stopSupported;
    workspace.update({ online: false });
    alert.textContent =
      "Station feedback unavailable. Check the workcell on site.";
  }
}
stop.onclick = async () => {
  try {
    await send("/api/hardware/emergency-stop", {});
    await refresh();
  } catch {
    alert.textContent =
      "Stop not confirmed. Use the physical E-stop in an emergency.";
  }
};
async function poll() {
  await refresh();
  setTimeout(poll, 1250);
}
poll();
