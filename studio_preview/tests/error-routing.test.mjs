import test from "node:test";
import assert from "node:assert/strict";
import { recoveryState } from "../static/recovery.mjs";
import { nextStep } from "../static/manual-errors.mjs";
const station = {
  online: true,
  arms: { left: { available: true }, right: { available: true } },
  stop_latched: false,
};
test("unresolved motion precedes ordinary pause, but never masks a stop or device fault", () => {
  const s = {
    ...station,
    paused: true,
    experiment: {
      status: "waiting_operator",
      reason: "arx_owner_reply_unknown_no_retry",
    },
  };
  assert.equal(recoveryState(s), "run-error");
  assert.equal(recoveryState({ ...s, faulted: true }), "fault");
  assert.equal(recoveryState({ ...s, stop_latched: true }), "unconfirmed");
  assert.match(nextStep(s.experiment.reason), /Do not repeat/);
});
test("interrupted review can have an explicit model retry, ordinary resets remain accessible", () => {
  assert.equal(
    recoveryState({
      ...station,
      experiment: { status: "interrupted", review_retry_supported: true },
    }),
    "model",
  );
  assert.equal(
    recoveryState({ ...station, experiment: { status: "waiting_reset" } }),
    "scene",
  );
  assert.match(
    nextStep({ code: "ik_unreachable", message: "provider saw an error" }),
    /reachability/,
  );
  assert.match(nextStep(), /run ID/);
});
