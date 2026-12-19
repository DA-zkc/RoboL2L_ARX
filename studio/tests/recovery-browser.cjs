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
    page.setDefaultTimeout(11000);
    const expectGuide = (k) =>
      page
        .locator('[data-guide="' + k + '"]')
        .first()
        .waitFor();
    const setHash = (h) => page.evaluate((v) => (location.hash = v), h);
    await page.getByRole("button", { name: "Correct the scene" }).click();
    await page.locator("#task-manual .mc-workspace").waitFor();
    await page.getByRole("button", { name: "Right arm", exact: true }).click();
    await page.getByLabel("Target (%)").fill("37");
    assert(
      await page.getByRole("button", { name: "Apply opening" }).isDisabled(),
    );
    assert(
      await page
        .getByRole("button", { name: "Take control", exact: true })
        .isDisabled(),
    );
    await page.getByRole("button", { name: "Joint", exact: true }).click();
    await page.getByLabel("Relative change (°)").fill("3");
    assert(
      await page.getByRole("button", { name: "Plan movement" }).isDisabled(),
    );
    await page.getByRole("button", { name: "Pose", exact: true }).click();
    assert.equal(await page.locator(".mc-quat input").count(), 4);
    await page.getByRole("button", { name: "Gripper", exact: true }).click();
    assert.equal(await page.getByLabel("Target (%)").inputValue(), "37");
    await setHash("desk");
    s.experiment.status = "waiting_reset";
    await expectGuide("scene");
    await page.setViewportSize({ width: 1440, height: 900 });
    const strip = page.locator(".guide-strip");
    const box = await strip.boundingBox();
    assert(box.height < 66, JSON.stringify(box));
    assert.equal(await strip.locator("button,input").count(), 0);
    assert.equal(
      await strip.evaluate((e) => getComputedStyle(e).backgroundColor),
      "rgba(0, 0, 0, 0)",
    );
    if (process.env.STUDIO_QA_DIR)
      await page.screenshot({
        path: process.env.STUDIO_QA_DIR + "/correction.png",
      });
    s.stop_latched = true;
    s.diagnosis.stop = { supported: true, latched: true };
    await page.waitForURL("**/panel#safety");
    await expectGuide("unconfirmed");
    await page.getByText("Left hold requests", { exact: true }).waitFor();
    assert(
      !(await page.locator(".system-diagnostics").evaluate((e) => e.open)),
    );
    s.diagnosis.stop.receipt = { request_id: "stop-1", targets_accepted: true };
    s.diagnosis.stop.manual_override = { version: 1, arms: {} };
    await expectGuide("latched");
    await page.getByRole("link", { name: "Manual takeover" }).click();
    await page.getByLabel("Countdown (s)").fill("6");
    assert(
      await page.getByRole("button", { name: "Guide left arm" }).isDisabled(),
    );
    s.diagnosis.stop.manual_override.arms.left = { phase: "drag" };
    await page.getByText("drag", { exact: true }).waitFor();
    assert(page.url().endsWith("#manual/guide"));
    await page.getByRole("button", { name: "Gripper", exact: true }).click();
    assert(
      await page
        .getByRole("button", { name: "Open left gripper" })
        .isDisabled(),
    );
    s.stop_latched = false;
    s.diagnosis.stop.latched = false;
    s.faulted = true;
    await expectGuide("fault");
    await page.locator("#safety-next").waitFor();
    s.faulted = false;
    s.paused = true;
    await expectGuide("paused");
    s.paused = false;
    s.experiment.status = "reviewing";
    s.experiment.review_preparation_available = true;
    await expectGuide("attention"); // The fixture still reports its cameras offline.
    assert.equal(await page.locator('#safety-next [data-contract$="/review-preparation"]').count(),0);
    await setHash("desk");
    await page.locator('#task [data-contract$="/review-preparation"]').first().waitFor();
    assert.equal(await page.locator('#task [data-contract$="/review-preparation"]').count(),2);
    await setHash("safety");
    s.experiment.status = "error";
    s.experiment.model_retry_supported = true;
    await expectGuide("model");
    assert(
      await page
        .locator('#safety-next [data-contract$="/retry-model"]')
        .isDisabled(),
    );
    s.experiment.model_retry_supported = false;
    s.experiment.initialization_retry_available = true;
    await expectGuide("initial");
    s.online = false;
    await expectGuide("offline");
    await setHash("manual");
    await page.locator("#manual-workspace").waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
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
