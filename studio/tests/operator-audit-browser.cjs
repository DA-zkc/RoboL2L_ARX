// All API replies in this suite are fixtures. No physical writes are permitted.
const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROMIUM_BIN });
  try {
    const page = await b.newPage({ viewport: { width: 390, height: 844 } }),
      errors = [],
      writes = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.setDefaultTimeout(9000);
    const side = { available: true },
      camera = { available: true };
    let e = { status: "idle", attempts: 0 },
      rows = [
        { session_id: "run1", operator_summary: "blue basket", tags: [] },
      ],
      s = {
        online: true,
        session: "bench",
        arms: { left: side, right: side },
        cameras: { global: camera, left_wrist: camera, right_wrist: camera },
        stop_latched: false,
        diagnosis: { stop: { supported: true, latched: false } },
        calibration: { batch: null },
        positioning: { reset: { kind: "fixed", available: true } },
      };
    await page.route("**/api/**", (r) => {
      if (r.request().method() !== "GET") writes.push(r.request().url());
      let u = new URL(r.request().url()).pathname;
      return r.fulfill({
        json: u.endsWith("/state")
          ? { ...s, experiment: e, records: rows }
          : u.endsWith("/setup")
            ? {
                "experiment/presets": {
                  presets: [
                    {
                      id: "p",
                      name: "Basket",
                      goal: "Carry",
                      criteria: "Placed",
                      skills: "Reference A",
                      speed: 0.04,
                      record: "global,right_wrist",
                      reset_speed_multiplier: 0.5,
                    },
                  ],
                },
                "experiment/skills": { active: "Other" },
              }
            : {},
      });
    });
    const go = (k) => page.evaluate((k) => (location.hash = k), k),
      btn = (n) => page.getByRole("button", { name: n, exact: true }),
      datum = (l) =>
        page
          .locator(".datum")
          .filter({ has: page.getByText(l, { exact: true }) })
          .locator("strong");
    const base = process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782";
    await page.goto(base + "/panel#hardware");
    await page.getByRole("link", { name: /Open station launcher/ }).waitFor();
    await go("calibration");
    await datum("Left arm samples").filter({ hasText: "Unknown" }).waitFor();
    await page
      .getByRole("link", { name: /^Board and capture settings →$/ })
      .waitFor();
    assert.equal(await page.getByRole("link", {name:/^Board and capture settings →$/}).getAttribute('href'), 'http://127.0.0.1:8772/panel#calibration');
    await go("library");
    await btn("Use in draft").click();
    await btn("Review setup →").click();
    assert(await page.locator("[data-recordcam=right_wrist]").isChecked());
    assert(await page.locator("[data-recordcam=global]").isChecked());
    assert(!(await page.locator("[data-recordcam=left_wrist]").isChecked()));
    await page
      .locator("dialog summary")
      .filter({ hasText: "Agent input" })
      .click();
    await page.getByRole("dialog").getByText("Reference A", { exact: true }).waitFor();
    await page.keyboard.press("Escape");
    await go("history");
    await page.locator("#search").fill("blue basket");
    await page.locator("[data-run=run1]").waitFor();
    e = null;
    await go("desk");
    await page
      .getByRole("heading", { name: "Experiment status unavailable" })
      .waitFor();
    assert.equal(await page.locator("[data-draft=goal]").count(), 0);
    e = { status: "executing", session_id: "run1" };
    await page.locator(".running-desk").waitFor();
    await go("library");
    await btn("Use in draft").click();
    await page.getByText("The current experiment is unchanged.").waitFor();
    await page.keyboard.press("Escape");
    await go("manual/reset");
    await page.getByLabel("Return speed multiplier").fill("0.4");
    assert(await btn("Reset only").isDisabled());
    s.positioning = {
      reset: {
        kind: "experiment",
        available: true,
        speed_multiplier: 0.25,
        receipt: { command_completed: false },
      },
    };
    await page.getByText("Experiment return speed · 0.25 ×").waitFor();
    await page.getByText(/Last reset was not confirmed/).waitFor();
    assert.equal(await page.getByLabel("Return speed multiplier").count(), 0);
    await go("manual/gripper");
    await page.getByLabel("Target (%)").fill("76");
    e = { ...e, session_id: "changed-run" };
    await page.waitForFunction(
      () => document.querySelector('[data-man-input="percent"]')?.value === "",
    );
    s.stop_latched = true;
    s.diagnosis.stop.latched = true;
    await page.goto(base + "/panel#desk");
    await page.getByRole("heading", { name: "Hold not confirmed" }).waitFor();
    assert(page.url().endsWith("#safety"));
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    assert.deepEqual(errors, []);
    assert.deepEqual(writes, []);
    console.log(
      "Operator audit passed: setup links, calibration unavailable, preset recording and references, summary search, missing run data, occupied run, frozen resets and cold-start stop.",
    );
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
