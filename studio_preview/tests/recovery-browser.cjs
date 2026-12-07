const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.CHROMIUM_BIN,
    headless: true,
  });
  try {
    const page = await b.newPage({ viewport: { width: 390, height: 844 } }),
      errors = [],
      writes = [];
    let s = {
      online: true,
      session: "bench",
      stop_latched: false,
      paused: false,
      busy: false,
      faulted: false,
      arms: { left: { available: true }, right: { available: true } },
      cameras: {
        global: { available: false },
        left_wrist: { available: false },
        right_wrist: { available: false },
      },
      positioning: {
        teach: { active: false },
        reset: { kind: "experiment", available: true },
      },
      experiment: {
        session_id: "a",
        status: "executing",
        attempts: 2,
        maximum_attempts: 8,
      },
      diagnosis: { stop: { supported: true, latched: false } },
    };
    page.on("pageerror", (e) => errors.push(e.message));
    await page.route("**/api/**", (r) => {
      if (r.request().method() !== "GET") writes.push(r.request().method());
      return r.fulfill({ json: r.request().url().endsWith("/state") ? s : {} });
    });
    await page.goto(
      (process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782") + "/panel",
    );
    const guide = (k) => page.locator('[data-guide="' + k + '"]').waitFor(),
      cmd = (k) =>
        page.locator('#operator-guide [data-contract$="/' + k + '"]');
    await page.getByRole("button", { name: "Correct the scene" }).click();
    await guide("running");
    assert(await cmd("pause").isDisabled());
    assert.equal(await cmd("open-gripper").count(), 0);
    s.experiment.status = "reviewing";
    s.experiment.review_preparation_available = true;
    await guide("review-preparation");
    assert.equal(await cmd("review-preparation").count(), 3);
    assert.equal(await cmd("reset-continue").count(), 0);
    s.experiment.review_preparation_available = false;
    s.experiment.status = "waiting_reset";
    await guide("scene");
    await page.locator("[data-guide-side]").selectOption("right");
    assert(
      await page
        .getByRole("button", { name: "Open right gripper" })
        .isDisabled(),
    );
    assert(await cmd("reset-only").isDisabled());
    assert(await cmd("reset-continue").isDisabled());
    s.positioning.teach = { active: true, side: "left", phase: "drag" };
    await guide("guiding");
    assert.equal(await page.locator("[data-guide-side]").inputValue(), "left");
    assert.equal(await cmd("reset-only").count(), 0);
    s.positioning.teach = { active: false };
    await page.getByRole("button", { name: /Full brief/ }).click();
    s.stop_latched = true;
    s.diagnosis.stop = { supported: true, latched: true };
    await guide("unconfirmed");
    await page.getByText("Left hold requests", { exact: true }).waitFor();
    assert.equal(await page.locator("dialog[open]").count(), 0);
    assert.equal(await cmd("release-stop").count(), 0);
    s.diagnosis.stop.receipt = { targets_accepted: true, request_id: "stop-1" };
    s.diagnosis.stop.manual_override = { version: 1, arms: {} };
    await guide("latched");
    assert(await cmd("manual-open").isDisabled());
    assert(await cmd("release-stop").isDisabled());
    assert.equal(await cmd("reset-only").count(), 0);
    s.diagnosis.stop.manual_override.arms.right = { phase: "countdown" };
    await guide("takeover");
    await page.locator("[data-guide-side]").selectOption("right");
    assert(
      await page.getByRole("button", { name: "Cancel countdown" }).isDisabled(),
    );
    assert.equal(await cmd("release-stop").count(), 0);
    s.stop_latched = false;
    s.diagnosis.stop.latched = false;
    s.paused = true;
    s.faulted = true;
    await guide("fault");
    assert.equal(await cmd("enable-controls").count(), 0);
    s.faulted = false;
    await guide("paused");
    assert(await cmd("enable-controls").isDisabled());
    s.paused = false;
    await guide("scene");
    s.experiment.status = "returning";
    await guide("returning");
    assert.equal(await cmd("reset-continue").count(), 0);
    s.experiment.status = "error";
    s.experiment.model_failure = { status: "failed", phase: "generate" };
    s.experiment.model_retry_supported = true;
    await guide("model");
    assert(await cmd("retry-model").isDisabled());
    assert.equal(await cmd("reset-only").count(), 0);
    delete s.experiment.model_failure;
    s.experiment.model_retry_supported = false;
    s.experiment.initialization_retry_available = true;
    await guide("initial");
    assert(await cmd("retry-initial").isDisabled());
    s.diagnosis.robot = { stale: true };
    await guide("fault");
    s.online = false;
    await guide("offline");
    assert.equal(await cmd("manual-guide").count(), 0);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert.deepEqual(errors, []);
    assert.deepEqual(writes, []);
    console.log(
      "Recovery and correction transitions passed, including partial stops, takeover, pause, fault precedence, selected arm, model and capture retries, offline and read-only controls.",
    );
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
