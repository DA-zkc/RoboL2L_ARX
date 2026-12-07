// A projection of reported Runtime state for operator guidance. No dispatch code.
export const waiting = new Set([
  "waiting_reset",
  "waiting_operator",
  "paused",
  "interrupted",
  "error",
]);
export function deviceProblem(s) {
  const d = s.diagnosis || {};
  return Boolean(
    s.faulted ||
    d.robot?.native_fault ||
    d.robot?.client_lost ||
    d.robot?.stale ||
    d.health?.recovery_requires_inspection ||
    d.health?.data_fault ||
    Object.values(d.robot?.can || {}).some((x) => x?.up === false) ||
    ["left", "right"].some(
      (k) => s.arms?.[k]?.available !== true || d.arms?.[k]?.fault,
    ),
  );
}
export function recoveryState(s, requested = false) {
  if (!s?.online) return "offline";
  const e = s.experiment || {},
    d = s.diagnosis || {},
    stop = d.stop || {};
  if (s.stop_latched === true) {
    if (!stop.receipt?.request_id || stop.receipt.targets_accepted !== true)
      return "unconfirmed";
    if (
      Object.values(stop.manual_override?.arms || {}).some((a) =>
        ["countdown", "drag"].includes(a?.phase),
      )
    )
      return "takeover";
    return "latched";
  }
  if (
    s.stop_latched !== false ||
    stop.supported === false ||
    stop.latched === true
  )
    return "unknown";
  if (deviceProblem(s)) return "fault";
  const unresolved =
    ["error", "interrupted", "waiting_operator"].includes(e.status) &&
    /outcome_unknown|owner_reply_unknown|unconfirmed|execution_failed|observation_failed_after_motion/.test(
      e.reason || "",
    );
  if (unresolved) return "run-error";
  if (s.paused) return "paused";
  if (e.status === "returning") return "returning";
  if (
    ["error", "interrupted"].includes(e.status) &&
    (e.model_failure_blocks_reset ||
      e.model_failure?.status === "failed" ||
      e.model_retry_supported ||
      e.review_retry_supported ||
      /^(model_|agent_)/.test(e.reason || ""))
  )
    return "model";
  if (e.initialization_retry_available) return "initial";
  if (["error", "interrupted"].includes(e.status)) return "run-error";
  if (s.positioning?.teach?.active) return "guiding";
  if (!requested && !waiting.has(e.status)) return "none";
  if (e.status === "reviewing" && e.review_preparation_available)
    return "review-preparation";
  if (
    s.busy ||
    e.busy ||
    (!waiting.has(e.status) &&
      e.session_id &&
      ![
        "completed",
        "ended",
        "stopped",
        "exhausted",
        "terminated",
        "idle",
      ].includes(e.status))
  )
    return "running";
  return "scene";
}
export const critical = (k) =>
  [
    "latched",
    "unconfirmed",
    "takeover",
    "fault",
    "unknown",
    "offline",
  ].includes(k);
