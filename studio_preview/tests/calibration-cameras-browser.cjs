// Fully intercepted operator page. No service, cameras or hardware are contacted.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

(async () => {
  const root = path.resolve(__dirname, "../static");
  const roles = ["global", "left_wrist", "right_wrist"];
  const cam = { available: true };
  const state = {
    online: true,
    session: "fixture",
    arms: { left: cam, right: cam },
    cameras: Object.fromEntries(roles.map((k) => [k, cam])),
    diagnosis: { stop: { supported: true, latched: false } },
    stop_latched: false,
    records: [],
    experiment: { status: "idle" },
    calibration: { batch: {id:"fixture"} },
    cal_details: {samples: [...Array(13)].map(() => ({side:"left"})).concat({side:"right"})},
  };
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_BIN,
  });
  try {
    const p = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const requests = [],
      errors = [],
      writes = [];
    let fail = false;
    p.on("pageerror", (e) => errors.push(e.message));
    await p.route("**/*", async (r) => {
      const u = new URL(r.request().url()),
        name = u.pathname;
      if (r.request().method() !== "GET") writes.push(name);
      assert.equal(u.origin, "http://fixture.test");
      if (name.startsWith("/api/live/frame/")) {
        const [, , , , role, channel] = name.split("/");
        assert(roles.includes(role));
        requests.push(role + "/" + channel);
        if (fail && role === "left_wrist") return r.fulfill({ status: 503 });
        return r.fulfill({
          path: path.join(root, "assets", role.split("_")[0] + ".webp"),
        });
      }
      if (name === "/api/live/state") return r.fulfill({ json: state });
      if (name.startsWith("/api/")) return r.fulfill({ json: {} });
      if (name === "/panel") {
        const html = (
          await fs.readFile(path.join(root, "index.html"), "utf8")
        ).replace(
          '<html lang="en"',
          '<html lang="en" data-station="operator" data-session="fixture"',
        );
        return r.fulfill({ body: html, contentType: "text/html" });
      }
      return r.fulfill({
        path: path.join(root, name),
        ...(/\.(mjs|js)$/.test(name) ? { contentType: "text/javascript" } : {}),
      });
    });
    await p.goto("http://fixture.test/panel#calibration");
    await p.getByText(/12 distinct poses per arm/).waitFor();
    await p.locator("#cal-state").getByText(/13 saved · recommended minimum reached/).waitFor();
    await p.locator("#cal-tool").getByText("1 saved · 11 more to reach 12", {exact:true}).waitFor();
    const tiles = p.locator("#cal-cameras img");
    const ready = () =>
      p.waitForFunction(() => {
        const a = [...document.querySelectorAll("#cal-cameras img")];
        return a.length === 3 && a.every((i) => !i.hidden && i.naturalWidth);
      });
    await ready();
    assert.deepEqual(
      await tiles.evaluateAll((a) => a.map((i) => i.dataset.mosaic)),
      roles,
    );
    assert.equal(
      await p.locator("dialog[open], [data-calpane=view]").count(),
      0,
    );
    const top = await tiles.evaluateAll((a) =>
      a.map((i) => i.getBoundingClientRect().top),
    );
    assert(top.every((t) => t === top[0]));
    await tiles.first().evaluate((i) => {
      window.firstCalTile = i;
    });
    await p.getByRole("button", { name: "Board & capture" }).click();
    await p.getByLabel("Columns", { exact: true }).waitFor();
    assert(
      await tiles
        .first()
        .evaluate((i) => i === window.firstCalTile && !i.hidden),
    );
    await p.locator("#cal-kind").selectOption("depth");
    await ready();
    for (const k of roles) assert(requests.includes(k + "/depth"));
    fail = true;
    await p
      .locator("#cal-cameras figure")
      .nth(1)
      .getByText(/Frame unavailable/)
      .waitFor();
    const globalCount = () =>
      requests.filter((x) => x === "global/depth").length;
    const before = globalCount();
    await p.waitForRequest((r) => r.url().endsWith("/global/depth"));
    assert(await tiles.nth(0).isVisible());
    assert(await tiles.nth(2).isVisible());
    fail = false;
    await ready();
    assert(globalCount() > before);
    await p.setViewportSize({ width: 390, height: 844 });
    const boxes = await tiles.evaluateAll((a) =>
      a.map((i) => i.getBoundingClientRect().toJSON()),
    );
    assert(
      boxes.every(
        (b) => b.width > 0 && b.left >= 0 && b.right <= 390 && b.bottom <= 844,
      ),
    );
    await p.getByRole("button", { name: "Samples & results" }).click();
    assert(await tiles.first().evaluate((i) => i === window.firstCalTile));
    await p.evaluate(() => {
      location.hash = "library";
    });
    await p
      .getByRole("heading", { name: "Tasks & models", exact: true })
      .waitFor();
    const count = requests.length;
    await p.waitForTimeout(1600);
    assert.equal(requests.length, count);
    assert.deepEqual(writes, []);
    assert.deepEqual(errors, []);
    console.log(
      "Three inline feeds, calibration panes, depth, independent recovery, mobile layout and polling cleanup passed.",
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
