// Exercise wheel input, route destinations and recovery advice using local fixtures only.
const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROMIUM_BIN });
  try {
    const p = await b.newPage(),
      errors = [];
    p.on("pageerror", (e) => errors.push(String(e)));
    let reason = "",
      status = "waiting_reset";
    await p.route("**/api/**", (r) => {
      assert.equal(r.request().method(), "GET");
      const online = { available: true };
      return r.fulfill({
        json: r.request().url().endsWith("/state")
          ? {
              online: true,
              session: "fixture",
              stop_latched: false,
              arms: { left: online, right: online },
              cameras: {
                global: online,
                left_wrist: online,
                right_wrist: online,
              },
              experiment: {
                session_id: "fixture",
                status,
                reason,
                goal: "Local fixture",
              },
              diagnosis: { stop: { supported: true, latched: false } },
              records: [],
            }
          : {},
      });
    });
    await p.setViewportSize({ width: 1366, height: 768 });
    await p.goto(
      (process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782") + "/panel",
    );
    await p.locator("[data-guide=scene]").waitFor();
    assert.equal(await p.getByRole("link",{name:"Reset options →",exact:true}).count(),0);
    await p.locator("#task").getByRole("button",{name:"Reset",exact:true}).waitFor();
    assert.equal(await p.getByRole("link",{name:"Inspect hardware →",exact:true}).getAttribute("href"),"#hardware");
    await p.evaluate(() => (location.hash = "tools"));
    await p
      .getByRole("heading", { name: "Advanced tools", exact: true })
      .waitFor();
    await p.evaluate(() => document.fonts.ready);
    for (const height of [1080, 900, 768, 720, 680, 600, 480]) {
      await p.setViewportSize({ width: 1366, height });
      const measure = () =>
        p
          .locator("#nav a")
          .evaluateAll((a) => a.map((el) => el.getBoundingClientRect().y));
      const before = await measure();
      await p.mouse.move(58, Math.max(88, before[1] + 3));
      await p.mouse.wheel(0, 240);
      await p.waitForTimeout(180);
      assert.deepEqual(await measure(), before, "wheel over menu at " + height);
      await p.mouse.move(920, 450);
      await p.mouse.wheel(0, 440);
      await p.waitForTimeout(180);
      assert.deepEqual(
        await measure(),
        before,
        "wheel over content at " + height,
      );
    }
    await p.setViewportSize({ width: 820, height: 320 });
    await p.locator("#nav a").last().focus();
    assert(
      await p
        .locator("#nav a")
        .last()
        .evaluate((el) => {
          const y = el.getBoundingClientRect();
          return y.bottom <= innerHeight && y.top >= 0;
        }),
    );
    status = "error";
    reason = "outcome_unknown";
    await p.evaluate(() => (location.hash = "safety"));
    await p.locator("#safety-next [data-guide=run-error]").waitFor();
    await p.getByText(/Compare the last command receipt/).waitFor();
    await p
      .getByRole("button", { name: "Inspect experiment record →" })
      .click();
    await p.locator("#log").waitFor();
    assert.match(p.url(), /#desk$/);
    assert.deepEqual(errors, []);
    console.log(
      "Desk reset and hardware destinations verified. Sidebar labels stayed fixed during wheel input at seven heights. Short-window navigation and unknown-outcome recovery passed.",
    );
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
