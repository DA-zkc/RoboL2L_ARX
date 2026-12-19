const { chromium } = require("playwright-core");
const assert = require("node:assert/strict"),
  path = require("node:path");
const base = process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782";
const rooms = {
  desk: "Experiment desk",
  manual: "Manual control",
  history: "Run history",
  hardware: "Hardware",
  calibration: "Calibration",
  safety: "Safety & recovery",
  library: "Tasks & models",
  tools: "Advanced tools",
};
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_BIN,
    headless: true,
  });
  try {
    const page = await browser.newPage(),
      errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    let status = "idle";
    const experiment = () => ({
      status,
      session_id: status === "idle" ? null : "type-test",
      goal: "A long task goal. ".repeat(15),
      attempts: 0,
      maximum_attempts: 8,
      reason: status === "error" ? "model_request_timeout" : null,
      versions: [],
    });
    // Only static assets come from the server. No hardware, camera or control requests.
    await page.route("**/api/**", (route) => {
      const p = new URL(route.request().url()).pathname;
      assert.equal(route.request().method(), "GET");
      const arm = { available: true },
        cam = { available: false };
      let d = {};
      if (p.endsWith("/state"))
        d = {
          online: status !== "offline",
          session: "type-test",
          arms: { left: arm, right: arm },
          cameras: { global: cam, left_wrist: cam, right_wrist: cam },
          stop_latched: false,
          experiment: experiment(),
          records: [],
        };
      if (p.includes("/record/")) d = experiment();
      if (p.endsWith("/permissions")) d = { commands: [] };
      return route.fulfill({ json: d });
    });
    if (process.env.STUDIO_STAGE_ASSETS)
      for (const asset of ["live.js", "live.css", "recovery.mjs"])
        await page.route("**/" + asset, (r) =>
          r.fulfill({
            path: path.resolve(__dirname, "../static", asset),
            contentType: asset.endsWith(".css")
              ? "text/css"
              : "text/javascript",
          }),
        );
    for (const w of [1920, 1440, 820, 390]) {
      await page.setViewportSize({ width: w, height: 900 });
      status = "idle";
      await page.goto(base + "/panel");
      await page.locator("[data-draft=goal]").waitFor();
      const scale = {},
        geo = {};
      let count = 0;
      async function audit(room) {
        await page
          .getByRole("heading", { level: 1, name: rooms[room], exact: true })
          .waitFor();
        await page.evaluate(() => document.fonts.ready);
        const d = await page.evaluate(() => {
          const main = document.querySelector("#main"),
            title = main.querySelector("h1"),
            r = title.getBoundingClientRect(),
            pr = title.closest(".pageintro").getBoundingClientRect(),
            props = [
              "fontFamily",
              "fontSize",
              "fontWeight",
              "lineHeight",
              "letterSpacing",
              "fontStyle",
              "textTransform",
              "color",
            ];
          return {
            head: [
              ...document.querySelectorAll(
                "#main :is(h1,h2,h3),dialog[open] :is(h2,h3)",
              ),
            ]
              .filter((el) => el.getClientRects().length)
              .map((el) => [
                el.tagName,
                el.textContent.slice(0, 40),
                props.map((p) => getComputedStyle(el)[p]),
              ]),
            geo: [
              r.x,
              r.y + scrollY,
              r.height,
              pr.bottom + scrollY,
              main.getBoundingClientRect().width,
            ],
            font: [...document.fonts].some(
              (f) => f.family === "Manrope" && f.status === "loaded",
            ),
            overflow: document.documentElement.scrollWidth > innerWidth,
          };
        });
        assert(d.font);
        assert(!d.overflow, room + " overflow");
        assert.equal(d.head.filter((x) => x[0] === "H1").length, 1);
        for (const [level, name, style] of d.head) {
          scale[level] ??= style;
          assert.deepEqual(style, scale[level], w + " " + room + " " + name);
        }
        geo.title ??= d.geo;
        d.geo.forEach((x, i) =>
          assert(
            Math.abs(x - geo.title[i]) < 1,
            w +
              " " +
              room +
              " title aligned " +
              i +
              " " +
              d.geo +
              " vs " +
              geo.title,
          ),
        );
        count++;
      }
      for (const room of Object.keys(rooms)) {
        await page.evaluate((k) => (location.hash = k), room);
        await audit(room);
        const attr = {
          calibration: "calpane",
          library: "libtab",
          tools: "tooltab",
        }[room];
        if (attr)
          for (const val of await page
            .locator("[data-" + attr + "]")
            .evaluateAll((bs, k) => bs.map((b) => b.dataset[k]), attr)) {
            await page.locator("[data-" + attr + '="' + val + '"]').click();
            await audit(room);
          }
      }
      for (const state of ["generating", "error", "offline"]) {
        status = state;
        await page.goto(base + "/panel");
        await page
          .locator(
            state === "offline"
              ? '#connection[data-connection="offline"]'
              : ".running-desk",
          )
          .waitFor();
        await audit("desk");
        if (state === "error") {
          await page.getByRole("button", { name: /Full brief/ }).click();
          await page.getByRole("dialog").waitFor();
          await audit("desk");
          await page.keyboard.press("Escape");
        }
      }
      assert(
        parseFloat(scale.H1[1]) > parseFloat(scale.H2[1]) &&
          parseFloat(scale.H2[1]) > parseFloat(scale.H3[1]),
      );
      console.log(
        w +
          "px · " +
          count +
          " views · " +
          [scale.H1, scale.H2, scale.H3].map((a) => a[1]).join(" / ") +
          " · font and title position matched",
      );
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
