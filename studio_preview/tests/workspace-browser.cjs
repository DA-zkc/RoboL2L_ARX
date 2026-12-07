const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict");
(async () => {
  const base = process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782";
  const b = await chromium.launch({
    executablePath: process.env.CHROMIUM_BIN,
    headless: true,
    args: ["--disable-dev-shm-usage"],
  });
  try {
    const page = await b.newPage({ viewport: { width: 1440, height: 960 } }),
      errors = [],
      network = [];
    page.on("pageerror", (x) => errors.push(String(x)));
    page.on("request", (x) => network.push([x.method(), x.url()]));
    await page.goto(base + "/panel");
    await page.getByText("Physical Runtime connected").waitFor();
    await page.waitForFunction(
      () => document.querySelector("#frame")?.naturalWidth > 0,
    );
    await page.evaluate(() => document.fonts.ready);
    const folder = process.env.STUDIO_QA_DIR;
    if (folder) await page.screenshot({ path: folder + "/desk.png" });
    // The deployed workstation may be executing another operator's run.
    // Only the browser sees this idle state. Never wait for, pause or reset the physical run.
    const baseline = await (
      await page.request.get(base + "/api/live/state")
    ).json();
    await page.route("**/api/live/state", (r) =>
      r.fulfill({
        json: {
          ...baseline,
          experiment: { status: "idle", attempts: 0, maximum_attempts: 8 },
        },
      }),
    );
    await page.locator("[data-draft=goal]").waitFor();
    const box = await page.evaluate(() => {
      let a = document.querySelector(".camera").getBoundingClientRect(),
        d = document.querySelector(".taskarea").getBoundingClientRect();
      return {
        camera: a.height,
        desk: d.height,
        topDelta: Math.abs(a.top - d.top),
      };
    });
    assert(box.topDelta < 12);
    assert(Math.abs(box.camera - box.desk) < 130);
    console.log("Desktop working area heights", box);
    await page.getByRole("button", { name: "View all cameras" }).click();
    await page.waitForFunction(
      () =>
        [...document.querySelectorAll("[data-mosaic]")].filter(
          (x) => x.naturalWidth > 0 && !x.hidden,
        ).length === 3,
    );
    await page.getByRole("button", { name: "Close dialog" }).click();
    await page.locator("[data-draft=goal]").fill("QA browser draft");
    await page.locator("[data-draft=criteria]").fill("Only local text");
    await page.getByRole("button", { name: "Review setup" }).click();
    await page
      .getByRole("heading", { name: "Review experiment setup" })
      .waitFor();
    assert(
      await page
        .getByRole("button", { name: "Start experiment", exact: true })
        .isDisabled(),
    );
    await page.getByRole("button", { name: "Close dialog" }).click();
    await page.reload();
    await page.locator("[data-draft=goal]").waitFor();
    assert.equal(
      await page.locator("[data-draft=goal]").inputValue(),
      "QA browser draft",
    );
    await page
      .getByRole("link", { name: "Safety & recovery", exact: true })
      .first()
      .click();
    await page.getByText("Stop channel", { exact: true }).waitFor();
    await page.getByText("Manual takeover while stopped").click();
    assert(
      await page
        .getByRole("button", { name: "Guide supported arm" })
        .isDisabled(),
    );
    await page.getByRole("link", { name: "Calibration", exact: true }).click();
    await page.getByRole("button", { name: "Board & capture" }).click();
    await page.getByLabel("Columns", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Camera view" }).click();
    await page.waitForFunction(
      () => document.querySelector("#frame")?.naturalWidth > 0,
    );
    await page.getByRole("link", { name: "Tasks & models" }).click();
    await page
      .getByRole("button", { name: "Model profiles", exact: true })
      .click();
    await page.getByText("Active profile", { exact: true }).waitFor();
    await page.getByRole("link", { name: "Advanced tools" }).click();
    await page.getByRole("button", { name: "Public API", exact: true }).click();
    await page.getByLabel("Arguments (JSON)").waitFor();
    await page.getByRole("button", { name: "Check arguments" }).click();
    await page.getByText("Valid JSON object.", { exact: false }).waitFor();
    await page.keyboard.press("Escape");
    await page
      .getByRole("link", { name: "Experiment desk", exact: true })
      .click();
    const live = await (
      await page.request.get(base + "/api/live/state")
    ).json();
    const id = "example-run-qa",
      row = {
        version: "v01",
        status: "finished",
        outcome: "task_incomplete",
        counted: true,
        programs: [
          {
            program_id: "c001",
            source: "first_program()",
            feedback: { success: false },
          },
          {
            program_id: "c002",
            source: "second_program()",
            feedback: { verified_fixture_receipt: "complete" },
            post: "Recorded review",
          },
        ],
      };
    const rec = {
      session_id: id,
      goal: "Fixture goal",
      criteria: "Fixture criterion",
      synthetic: false,
      status: "waiting_reset",
      attempts: 2,
      versions: [{ ...row, version: "v00" }, row],
      events: [{ kind: "operator_gate", time: 1 }],
      initial: { observation_id: "initial-qa", time: 2 },
      outcome: "task_incomplete",
    };
    // Browser-only fixtures; no run is created and no synthetic evidence enters the Runtime.
    const fixture = {
      ...live,
      experiment: { ...rec, maximum_attempts: 8 },
      records: [
        {
          session_id: id,
          goal: "Fixture goal",
          attempts: 2,
          status: "waiting_reset",
          tags: ["example"],
        },
      ],
      stop_latched: true,
      faulted: true,
    };
    await page.route("**/api/live/state", (r) => r.fulfill({ json: fixture }));
    await page.route("**/api/live/record/" + id, (r) =>
      r.fulfill({ json: rec }),
    );
    await page
      .locator(".task-excerpt")
      .filter({ hasText: "Fixture goal" })
      .waitFor();
    await page.locator("#revision").waitFor();
    await page.getByRole("button", { name: "v00", exact: true }).click();
    await page.locator("#revision").selectOption("c001");
    await page.getByText("Program source", { exact: true }).click();
    await page.getByText("first_program()", { exact: true }).waitFor();
    await page.locator("#revision").selectOption("c002");
    await page.getByText("second_program()", { exact: true }).waitFor();
    await page.route("**/api/live/record-full/" + id, (r) =>
      r.fulfill({ json: rec }),
    );
    await page
      .getByText("Execution feedback and measured motion", { exact: true })
      .click();
    await page.getByRole("button", { name: "View execution trace" }).click();
    await page.getByText("Raw execution receipt", { exact: true }).click();
    await page
      .locator("#modal-body pre")
      .filter({ hasText: "verified_fixture_receipt" })
      .waitFor();
    await page.getByRole("button", { name: "Close dialog" }).click();
    await page.getByRole("button", { name: "Timeline", exact: true }).click();
    await page.getByText("Operator gate", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Run controls ↗" }).click();
    assert(
      await page
        .getByRole("button", { name: "Reset and continue", exact: true })
        .first()
        .isDisabled(),
    );
    await page.getByRole("button", { name: "Close dialog" }).click();
    await page.getByRole("link", { name: /Software stop latched/ }).click();
    await page
      .getByRole("heading", { name: "Software stop latched" })
      .waitFor();
    await page.getByRole("link", { name: "Run history", exact: true }).click();
    await page.locator("[data-run]").click();
    await page.getByRole("button", { name: "Outcome & export" }).click();
    assert(
      (
        await page
          .getByRole("link", { name: "Export evidence ZIP" })
          .getAttribute("href")
      ).endsWith(id + "/export"),
    );
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(base + "/panel");
    await page.getByText("Physical Runtime connected").waitFor();
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await page.getByRole("button", { name: "Toggle navigation" }).click();
    await page.getByRole("link", { name: "Hardware", exact: true }).click();
    await page
      .getByRole("heading", { name: "Hardware", exact: true })
      .waitFor();
    if (folder)
      await page.screenshot({ path: folder + "/hardware-mobile.png" });
    assert.deepEqual(errors, []);
    assert(
      network.every(
        ([m, u]) =>
          m === "GET" && (u.startsWith(base + "/") || u.startsWith("blob:")),
      ),
    );
    console.log(
      "Read-only desk, drafts, recovery, calibration, tools, active revisions, history and mobile checks passed.",
    );
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
