const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const path = require("node:path");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.CHROMIUM_BIN,
    headless: true,
  });
  try {
    const page = await b.newPage(),
      base = process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782",
      fixture = {
        status: "error",
        session_id: "layout-example",
        attempts: 0,
        maximum_attempts: 8,
        model_retry_supported: true,
        reason: "model_request_timeout",
        goal: "把篮子从桌面左边递到右边，在空中完成交接，然后把篮子在桌面右边放稳。整个过程机械臂的腕部相机应避免发生碰撞，做完之后机械臂自动复位。",
        criteria: "篮子被稳稳地放到桌面右边，且机械臂已经完成复位。",
      };
    let long = false;
    const s = await (await page.request.get(base + "/api/live/state")).json();
    assert(s.online);
    await page.route("**/api/live/state", (r) =>
      r.fulfill({
        json: {
          ...s,
          experiment: {
            ...fixture,
            goal: fixture.goal.repeat(long ? 12 : 1),
            criteria: fixture.criteria.repeat(long ? 12 : 1),
          },
        },
      }),
    );
    await page.route("**/api/live/record/layout-example", (r) =>
      r.fulfill({ json: { ...fixture, versions: [], events: [] } }),
    );
    if (process.env.STUDIO_STAGE_ASSETS)
      for (const n of ["live.js", "live.css", "recovery.mjs"])
        await page.route("**/" + n, (r) =>
          r.fulfill({
            path: path.resolve(__dirname, "../static", n),
            contentType: n.endsWith(".css") ? "text/css" : "text/javascript",
          }),
        );
    const errors = [],
      writes = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => {
      if (r.method() !== "GET") writes.push(r.method());
    });
    for (const w of [1920, 1440, 820, 390]) {
      await page.setViewportSize({ width: w, height: w < 500 ? 844 : 1000 });
      long = false;
      await page.goto(base + "/panel");
      await page
        .getByRole("heading", { name: "Model request timed out" })
        .waitFor();
      await page.waitForFunction(
        () => document.querySelector("#frame")?.naturalWidth > 0,
      );
      await page.evaluate(() => document.fonts.ready);
      async function geometry() {
        return page.evaluate(() => {
          const rect = (s) => document.querySelector(s).getBoundingClientRect(),
            cam = rect(".running-desk .camera"),
            task = rect("#task"),
            log = rect(".logarea");
          return {
            log: log.top + window.scrollY, // document position, independent of automatic scrolling
            cam: cam.top,
            gap: log.top - Math.max(cam.bottom, task.bottom),
            taskFont: parseFloat(
              getComputedStyle(document.querySelector(".task-excerpt"))
                .fontSize,
            ),
            taskHeight: rect(".task-excerpt").height,
            width: document.documentElement.scrollWidth,
            top: task.top,
          };
        });
      }
      const start = await geometry();
      assert(start.width <= w);
      assert(start.taskFont <= 16);
      assert(start.gap < 42, "gap below desk " + JSON.stringify(start));
      const shot = process.env.STUDIO_QA_DIR;
      if (shot && (w === 1920 || w === 390))
        await page.screenshot({ path: path.join(shot, w + "-desk.png") });
      long = true;
      await page.waitForFunction(
        () => document.querySelector(".task-excerpt").textContent.length > 400,
      );
      const longer = await geometry();
      assert(longer.taskHeight < 52);
      assert(
        Math.abs(longer.log - start.log) < 28,
        "long text reflows workspace",
      );
      await page.getByRole("button", { name: "Full brief →" }).click();
      await page.getByRole("heading", { name: "Success criteria" }).waitFor();
      assert(
        (await page.locator(".brief-text").first().textContent()) ===
          fixture.goal.repeat(12),
      );
      assert(Math.abs((await geometry()).log - longer.log) < 1);
      await page.keyboard.press("Escape");
      await page.getByRole("button", { name: "Run controls →" }).click();
      assert.equal(
        await page
          .getByRole("dialog")
          .getByRole("button", { name: "View correction and recovery steps" })
          .count(),
        1,
      );
      assert.equal(
        await page
          .getByRole("dialog")
          .getByRole("button", { name: "Retry model request", exact: true })
          .count(),
        0,
      );
      assert(Math.abs((await geometry()).log - longer.log) < 1);
      if (shot && w === 1920)
        await page.screenshot({ path: path.join(shot, "controls.png") });
      await page.keyboard.press("Escape");
      assert(Math.abs((await geometry()).log - longer.log) < 1);
      console.log(
        w +
          "px: desk-to-record gap " +
          start.gap +
          "px, task font " +
          start.taskFont +
          "px, overlay moved record 0px",
      );
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(writes, []);
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
