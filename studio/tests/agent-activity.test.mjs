import assert from "node:assert/strict";
import test from "node:test";
import { activityMonitor } from "../static/agent-activity.mjs";
const snapshot = (t, p = {}, state = {}, experiment = {}) => ({
  observed_at: 1000 + t,
  online: true,
  session: "station",
  ...state,
  experiment: {
    session_id: "run",
    steps: [{ node: "CODE", time: 1000 }],
    status: "generating",
    model_progress:
      p === null
        ? null
        : {
            phase: "generate",
            request_id: "req",
            status: "running",
            started_s: 1000,
            updated_s: 1000 + t,
            quiet_s: 0,
            ...p,
          },
    ...experiment,
  },
});
test("initial and extended boundaries ignore CLI and diagnostic traffic", () => {
  const m = activityMonitor();
  for (const [t, level, last_event] of [
    [0, "normal", "starting"],
    [29.99, "normal", "thread.started"],
    [30, "initial", "turn.started"],
    [119.99, "initial", "diagnostic"],
    [120, "extended", "transport.activity"],
  ]) {
    const a = m(
      snapshot(t, {
        last_event,
        event_count: 1 + t,
        transport: { counts: { "websocket:response.created": 1 } },
      }),
    );
    assert.equal(a.level, level);
    assert.equal(a.seen, false);
  }
});
test("stream activity clears notices and starts a new 120-second quiet window", () => {
  const m = activityMonitor();
  assert.equal(m(snapshot(35)).level, "initial");
  const s = (t, count) =>
    snapshot(t, {
      transport: {
        counts: { "websocket:response.reasoning_text.delta": count },
        quiet_s: 0,
      },
      last_event: "transport.activity",
      event_count: t,
    });
  assert.equal(m(s(50, 1)).lastLabel, "Reasoning");
  assert.equal(m(s(90, 1)).level, "normal");
  assert.equal(m(s(169.99, 1)).level, "normal");
  assert.equal(m(s(170, 1)).level, "extended");
  assert.equal(m(s(171, 2)).level, "normal");
});
test("real tool and response receipts count, repeated polls and heartbeats do not", () => {
  const m = activityMonitor(),
    tool = {
      last_tool: "inspect_source",
      tools_completed: 1,
      event_count: 4,
      last_event: "tool.completed",
      quiet_s: 3,
    };
  assert.equal(m(snapshot(10, tool)).quiet, 3);
  assert.equal(m(snapshot(126, tool)).level, "normal");
  assert.equal(
    m(
      snapshot(127, {
        ...tool,
        last_event: "diagnostic",
        event_count: 5,
        quiet_s: 0,
      }),
    ).level,
    "extended",
  );
  assert.equal(
    m(
      snapshot(128, {
        ...tool,
        last_event: "agent_message.completed",
        event_count: 6,
        quiet_s: 0,
      }),
    ).lastLabel,
    "Response received",
  );
});
test("late join, missing telemetry, a retry and end-of-generation states", () => {
  const m = activityMonitor();
  assert.equal(m(snapshot(140, null)).stale, true);
  assert.equal(m(snapshot(140, null)).level, "extended");
  assert.equal(
    m(snapshot(141, { request_id: "retry", started_s: 1140 })).level,
    "normal",
  );
  assert.equal(
    m(snapshot(172, { request_id: "retry", started_s: 1140, updated_s: 1141 }))
      .stale,
    true,
  );
  assert.equal(m(snapshot(183, {}, { stop_latched: true })), null);
  assert.equal(m(snapshot(184, {}, { paused: true })), null);
  assert.equal(m(snapshot(185, {}, { online: false })), null);
  assert.equal(m(snapshot(185, {}, {}, { status: "reviewing" })), null);
  assert.equal(m(snapshot(185, {}, {}, { status: "error" })), null);
  assert.equal(m(snapshot(186, { status: "submitted" })), null);
});
