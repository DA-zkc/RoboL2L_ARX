const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict"),
  path = require("node:path");
const base = process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782";
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_BIN,
    headless: true,
  });
  try {
    const page = await browser.newPage({
        viewport: { width: 390, height: 850 },
      }),
      errors = [],
      writes = [];
    page.setDefaultTimeout(8000);
    page.on("pageerror", (e) => errors.push(e.message));
    let t = 29,
      status = "generating",
      work = false,
      stop = false;
    const early = {
      program_id: "c001",
      source: "first_revision()",
      feedback: { calls: [] },
    };
    const calls = Array.from({ length: 26 }, (_, i) => ({
      tool:
        i === 0
          ? "plan_motion"
          : i === 25
            ? "execute_trajectory"
            : "get_robot_state",
      line: i === 25 ? 3 : 2,
      ok: i !== 25,
      started_s: 20,
      finished_s: 21.25,
      inputs: { args: [] },
      output:
        i === 25
          ? { error: { code: "outcome_unknown", message: "fixture fault" } }
          : { diagnostics: { speed_factor: 0.6, duration_s: 8.28 } },
    }));
    const late = {
      program_id: "c002",
      source: "start()\nplan_motion()\nexecute_trajectory()",
      feedback: { calls },
    };
    const record = (full) => ({
      session_id: "fixture-run",
      goal: "Fixture goal",
      status,
      reason: status === "error" ? "model_request_timeout" : null,
      attempts: 1,
      versions: [
        { version: "v00", programs: [early] },
        {
          version: "v01",
          programs: [
            early,
            full
              ? late
              : {
                  ...late,
                  feedback: {
                    calls: [],
                    call_summary: { total: 26, failed: 1 },
                  },
                },
          ],
        },
      ],
      steps: [{ node: "CODE", time: 1000 }],
      model_progress: {
        request_id: "request",
        phase: "generate",
        status: "running",
        started_s: 1000,
        updated_s: 1000 + t,
        quiet_s: 0,
        last_event: work ? "reasoning.started" : "turn.started",
        event_count: work ? 2 : 1,
      },
    });
    await page.route("**/api/**", async (r) => {
      const url = new URL(r.request().url()).pathname;
      if (r.request().method() !== "GET") writes.push(url);
      const arm = { available: true },
        cam = { available: false };
      let d = url.endsWith("/state")
        ? {
            online: true,
            observed_at: 1000 + t,
            session: "station",
            stop_latched: stop,
            paused: false,
            arms: { left: arm, right: arm },
            cameras: { global: cam, left_wrist: cam, right_wrist: cam },
            experiment: record(false),
            records: [{ session_id: "fixture-run", goal: "Fixture goal" }],
          }
        : url.includes("/record-full/")
          ? record(true)
          : url.includes("/record/")
            ? record(false)
            : {};
      await r.fulfill({ json: d });
    });
    if (process.env.STUDIO_STAGE_ASSETS)
      for (const asset of [
        "live.js",
        "live.css",
        "agent-activity.mjs",
        "recovery.mjs",
      ])
        await page.route("**/" + asset, (r) =>
          r.fulfill({
            path: path.resolve(__dirname, "../static", asset),
            contentType: asset.endsWith("css") ? "text/css" : "text/javascript",
          }),
        );
    await page.goto(base + "/panel");
    const check = (sel) => page.locator(sel).first().waitFor();
    await check(".agent-activity");
    assert.equal(await page.locator(".agent-notice").count(), 0);
    t = 30;
    await check('[data-level="initial"]');
    await page.getByRole("button", { name: /View model profile/ }).click();
    await check('[data-libtab="models"][aria-pressed="true"]');
    t = 120;
    await check('[data-level="extended"]');
    assert.equal(await page.locator(".agent-notice").count(), 1);
    work = true;
    t = 121;
    await page.locator(".agent-notice").waitFor({ state: "detached" });
    await page.evaluate(() => (location.hash = "desk"));
    await check(".agent-activity");
    assert.match(
      await page.locator(".agent-activity").innerText(),
      /Reasoning/,
    );
    t = 241;
    await check('[data-level="extended"]');
    assert.equal(await page.locator("dialog[open]").count(), 0);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    status = "error";
    await page
      .getByRole("heading", { name: "Model request timed out" })
      .waitFor();
    assert.equal(await page.locator(".agent-notice").count(), 0);
    async function verifyTrace() {
      await page.locator('[data-version="v01"]').click();
      await page.locator("#revision").selectOption("c002");
      await page.getByRole("button", { name: "View execution trace" }).click();
      await check(".trace-call summary");
      assert.equal(await page.locator(".trace-call").count(), 25);
      const one = page.locator(".trace-call").first();
      assert.match(await one.innerText(), /1.25 s elapsed/);
      assert.match(await one.innerText(), /Speed ×0.6/);
      assert.match(await one.innerText(), /8.28 s planned/);
      await page.getByRole("button", { name: "Next calls" }).click();
      const last = page.locator(".trace-call").first();
      assert.match(
        await last.innerText(),
        /#26.*execute_trajectory.*Line 3.*Failed/s,
      );
      await last.locator("summary").click();
      await last.getByText(/Compare the last command receipt/).waitFor();
      await last.getByText("execute_trajectory()", { exact: true }).waitFor();
      await last
        .getByText(/fixture fault/)
        .first()
        .waitFor();
      await page.keyboard.press("Escape");
      await page.locator("#revision").selectOption("c001");
      await page.getByRole("button", { name: "View execution trace" }).click();
      await page.getByText("No API calls were recorded.").waitFor();
      await page.keyboard.press("Escape");
    }
    await verifyTrace();
    await page.evaluate(() => (location.hash = "history"));
    await page.locator("[data-run]").click();
    await verifyTrace();
    stop = true;
    await page.evaluate(() => (location.hash = "safety"));
    await page.getByRole("heading", { name: "Hold not confirmed" }).waitFor();
    await page.locator('[data-guide="unconfirmed"]').waitFor();
    assert.equal(
      await page.locator("#operator-guide input[type=checkbox]").count(),
      0,
    );
    assert.equal(await page.locator("dialog[open]").count(), 0);
    assert.equal(
      await page.locator('[data-contract$="/release-stop"]').count(),
      0,
    );
    assert.deepEqual(writes, []);
    assert.deepEqual(errors, []);
    console.log(
      "Passed generation notices, model-profile navigation, error and stop states, current and historical execution traces, pagination, revision selection and read-only controls.",
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
