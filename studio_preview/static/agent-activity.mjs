// Read-only interpretation of a Runtime progress snapshot. All times are in seconds.
// A CLI heartbeat, request creation or repeated connection diagnostic isn't coding work.
const finite = Number.isFinite;
const present = (s) => typeof s === "string" && s.length > 0;
const labels = {
  thinking: "Reasoning",
  writing: "Streaming a response",
  tool: "Using a coding tool",
  reply: "Response received",
};
function evidence(p) {
  const ev = p.last_event || "",
    c = p.transport?.counts || {};
  const totals = [0, 0, 0];
  for (const [name, n] of Object.entries(c)) {
    if (!finite(n) || n <= 0 || name.endsWith(":failed")) continue;
    if (/response\.reasoning[^:]*\.(delta|done)$/.test(name)) totals[0] += n;
    if (/response\.output_text\.(delta|done)$/.test(name)) totals[1] += n;
    if (/response\.function_call_arguments\.(delta|done)$/.test(name))
      totals[2] += n;
  }
  const eventKind = ev.startsWith("reasoning.")
    ? "thinking"
    : ev.startsWith("agent_message.") ||
        ["claude.assistant", "claude.result", "turn.completed"].includes(ev)
      ? "reply"
      : /^(item\.|tool\.)/.test(ev) && present(p.last_tool)
        ? "tool"
        : ev.startsWith("todo_list.")
          ? "thinking"
          : null;
  return {
    totals,
    toolCount: p.tools_completed || 0,
    tool: p.active_tool || p.last_tool || "",
    eventKind,
    eventCount: p.event_count || 0,
    submitted: p.submission_seen === true,
  };
}
export function activityMonitor() {
  let r = null;
  return function update(s) {
    const e = s?.experiment,
      now = s?.observed_at;
    if (
      !s?.online ||
      s.paused ||
      s.stop_latched ||
      e?.status !== "generating" ||
      !present(e?.session_id) ||
      !finite(now)
    ) {
      r = null;
      return null;
    }
    const raw = e.model_progress,
      p =
        raw?.phase === "generate" &&
        present(raw.request_id) &&
        (!raw.session_id || raw.session_id === e.session_id)
          ? raw
          : null;
    if (p && p.status !== "running") {
      r = null;
      return null;
    }
    const steps = Array.isArray(e.steps) ? e.steps : [];
    const startStep = steps.findLast(
      (x) => x?.node === "CODE" && finite(x.time),
    )?.time;
    const id = [
      s.session,
      e.session_id,
      p?.request_id || "pending-" + (startStep ?? e.attempts),
    ].join("/");
    if (!r || r.id !== id)
      r = {
        id,
        start: Math.min(
          now,
          finite(p?.started_s) ? p.started_s : (startStep ?? now),
        ),
        last: null,
        lastLabel: "",
        prev: null,
        stamp: null,
      };
    // Fresh repeated samples can describe the same event. Never use the sampling
    // timestamp itself as evidence that the agent has done work.
    const stale =
      !p ||
      !finite(p.updated_s) ||
      p.telemetry_stale === true ||
      now - p.updated_s > 8;
    if (p && finite(p.updated_s) && p.updated_s !== r.stamp) {
      const a = evidence(p),
        b = r.prev;
      const added = a.totals.map((v, i) => v > (b?.totals[i] || 0));
      const stream = added[2]
        ? "tool"
        : added[1]
          ? "writing"
          : added[0]
            ? "thinking"
            : null;
      const tool =
        a.toolCount > (b?.toolCount || 0) || (a.tool && a.tool !== b?.tool);
      const event = a.eventKind && (!b || a.eventCount > b.eventCount);
      if (stream || tool || event || (a.submitted && !b?.submitted)) {
        // p.quiet_s includes API-side snapshot ageing; transport.quiet_s does not.
        const age = finite(p.snapshot_age_s) ? p.snapshot_age_s : 0;
        const time =
          stream && finite(p.transport?.quiet_s)
            ? p.updated_s - p.transport.quiet_s
            : finite(p.quiet_s)
              ? p.updated_s - Math.max(0, p.quiet_s - age)
              : p.updated_s;
        r.last = Math.max(r.start, r.last ?? r.start, Math.min(time, now));
        r.lastLabel =
          labels[
            stream || (event ? a.eventKind : null) || (tool ? "tool" : "reply")
          ];
      }
      r.prev = a;
      r.stamp = p.updated_s;
    }
    const quiet = Math.floor(Math.max(0, now - (r.last ?? r.start)));
    const level =
      quiet >= 120
        ? "extended"
        : r.last === null && quiet >= 30
          ? "initial"
          : "normal";
    return {
      knownStart: finite(p?.started_s) || finite(startStep),
      level,
      quiet,
      stale,
      lastLabel: r.lastLabel,
      seen: r.last !== null,
      tool: p?.active_tool || "",
      diagnostic: p?.reconnect_events > 0 ? "Connection retries reported." : "",
    };
  };
}
