// Run the actual native HTML and HTTP handler against the in-memory dual arm fixture.
const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict"),
  { spawn } = require("node:child_process"),
  { createInterface } = require("node:readline"),
  path = require("node:path");
const code = require("node:fs").readFileSync(
  path.join(__dirname, "fixtures/native_station.py"),
  "utf8",
);
(async () => {
  const child = spawn(process.env.ARX_PYTHON || "python3", ["-B", "-c", code], {
    cwd: path.resolve(__dirname, "../.."),
    env: { ...process.env, PYTHONPATH: ".:tests" },
    stdio: ["pipe", "pipe", "inherit"],
  });
  let b;
  try {
    const [port] = await Promise.race([
      new Promise((resolve) =>
        createInterface({ input: child.stdout }).once("line", (v) =>
          resolve([v]),
        ),
      ),
      new Promise((_, reject) =>
        child.once("exit", (c) => reject(Error("Fixture exited " + c))),
      ),
    ]);
    b = await chromium.launch({ executablePath: process.env.CHROMIUM_BIN });
    const page = await b.newPage({ viewport: { width: 1280, height: 850 } }),
      errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.setDefaultTimeout(10000);
    await page.goto("http://127.0.0.1:" + port + "/hardware/manual-control");
    const btn = (name) => page.getByRole("button", { name, exact: true });
    await btn("Take control").click();
    await page.getByText("You have control", { exact: true }).waitFor();
    await page.getByLabel("Target (%)").fill("42");
    await btn("Apply opening").click();
    await page
      .getByRole("status")
      .getByText(/manual:gripper · completed/)
      .waitFor();
    await page.getByText("Measured state", { exact: true }).click();
    await btn("Refresh encoders").click();
    await page.getByText("Measured 42.0%").waitFor();
    await btn("Joint").click();
    await page.getByLabel("Joint", { exact: true }).selectOption("6");
    await page.getByLabel("Relative change (°)").fill("2");
    await btn("Plan movement").click();
    await page.getByText(/Native plan/).waitFor();
    await page.getByLabel("Relative change (°)").fill("1");
    assert(await btn("Execute plan").isDisabled());
    await btn("Plan movement").click();
    await btn("Execute plan").click();
    await page
      .getByRole("status")
      .getByText(/manual:execute · completed/)
      .waitFor();
    assert(await btn("Execute plan").isDisabled());
    await btn("Pose").click();
    await btn("Use measured pose").click();
    await btn("Plan movement").click();
    await page.getByText(/Native plan/).waitFor();
    await btn("Right arm").click();
    assert(await btn("Execute plan").isDisabled());
    await btn("Guidance").click();
    await btn("Guide right arm").click();
    await page
      .getByRole("button", { name: /^(Hold position|Cancel countdown)$/ })
      .click();
    await btn("Return control").click();
    await btn("Take control").waitFor();
    assert(await btn("Guide right arm").isDisabled());
    // Test transport ambiguity without submitting a stop to any station.
    await page.route("**/api/hardware/emergency-stop", (r) => r.abort());
    await page.evaluate(() => {
      // The fixture's adapter may not implement stop. Supply a supported read-only snapshot.
      window.__reads = 0;
    });
    let observedStop = {
      supported: true,
      latched: true,
      receipt: { request_id: "old", targets_accepted: true },
    };
    await page.route("**/api/live/state", async (r) => {
      assert.equal(r.request().method(), "GET");
      const a = { available: true },
        cam = { available: false };
      await r.fulfill({
        json: {
          online: true,
          session: "fixture",
          stop_latched: observedStop.latched,
          diagnosis: { stop: observedStop },
          arms: { left: a, right: a },
          cameras: { global: cam, left_wrist: cam, right_wrist: cam },
          experiment: { status: "stopped" },
          calibration: {},
          records: [],
        },
      });
      await page.evaluate(() => ++window.__reads);
    });
    await page.waitForFunction(() => window.__reads > 0);
    await page.locator("#top [data-station-stop]").click();
    await page.getByText(/Stop not confirmed.*physical E-stop/).waitFor();
    const reads = await page.evaluate(() => window.__reads);
    await page.waitForFunction((n) => window.__reads > n + 1, reads);
    assert.match(
      await page.locator("#station-stop-message").textContent(),
      /Stop not confirmed/,
    );
    observedStop = {
      ...observedStop,
      receipt: { request_id: "new", targets_accepted: true },
    };
    await page.getByText(/Software stop latched. Check standstill/).waitFor();
    assert.deepEqual(errors, []);
    console.log(
      "Native browser → software Runtime passed: takeover, 42% measured opening, guidance and hold, joint/pose plans, single execution, return.",
    );
  } finally {
    if (b) await b.close();
    child.stdin.end("\n");
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
