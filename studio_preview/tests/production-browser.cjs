const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict"),
  { spawn } = require("node:child_process"),
  { createInterface } = require("node:readline"),
  path = require("node:path");
(async () => {
  const server = spawn(
    process.env.ARX_PYTHON || "python3",
    ["-B", path.join(__dirname, "fixtures/native_station.py")],
    {
      cwd: path.join(__dirname, "../.."),
      env: { ...process.env, PYTHONPATH: ".:tests" },
      stdio: ["pipe", "pipe", "inherit"],
    },
  );
  let b;
  try {
    const port = await Promise.race([
      new Promise((ok) =>
        createInterface({ input: server.stdout }).once("line", ok),
      ),
      new Promise((_, fail) =>
        server.once("exit", (c) => fail(Error("fixture exited " + c))),
      ),
    ]);
    const url = "http://127.0.0.1:" + port;
    assert.equal(
      (await (await fetch(url + "/api/live/state")).json()).online,
      false,
    ); // A software station never passes physical identity verification.
    b = await chromium.launch({ executablePath: process.env.CHROMIUM_BIN });
    const p = await b.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [],
      posts = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.on("request", (r) => {
      if (r.method() === "POST") posts.push(new URL(r.url()).pathname);
    });
    let supported = true, stopped = false,
      starts = [];
    await p.route("**/api/live/**", (r) => {
      const a = { available: true },
        cam = { available: false };
      const state = {
        online: true,
        session: "test",
        arms: { left: a, right: a },
        cameras: { global: cam, left_wrist: cam, right_wrist: cam },
        stop_latched: stopped,
        paused: false,
        busy: false,
        faulted: false,
        records: [],
        diagnosis: { stop: { supported, latched: stopped } },
        experiment: {
          status: "stopped",
          fixed_initial_pose: { id: "shown" },
          attempts: 1,
        },
        calibration: { batch: null },
        station: { motion_speed: { default_speed_factor: 0.2 } },
      };
      return r.fulfill({
        json: r.request().url().endsWith("/state")
          ? state
          : r.request().url().endsWith("/setup")
            ? {
                "experiment/skills": {
                  active: "A",
                  libraries: [{ name: "A" }, { name: "B" }],
                },
                "experiment/settings": { mode: "codex" },
              }
            : {},
      });
    });
    await p.route("**/api/hardware/experiment/start", (r) => {
      starts.push(r.request().postDataJSON());
      assert.equal(r.request().headers()["x-session-id"], "fixture");
      return r.fulfill({ status: 202, json: { accepted: true } });
    });
    await p.goto(url + "/panel");
    await p.getByRole("heading", { name: "New experiment" }).waitFor();
    await p.getByLabel("Meta reference library").waitFor();
    const btn = (n) => p.getByRole("button", { name: n, exact: true });
    assert.deepEqual(posts, []);
    supported = false;
    await p.locator("#top [data-station-stop]").getByText("Software stop · unverified").waitFor();
    await p.locator(".rail").getByText("Unknown").waitFor();
    supported = true;
    await p.locator("#top [data-station-stop]").getByText("Software stop", {exact: true}).waitFor();
    assert.equal(await btn("With Meta").getAttribute("aria-pressed"), "true");
    for (const h of [
      { width: 1440, height: 900 },
      { width: 390, height: 844 },
    ]) {
      await p.setViewportSize(h);
      const row = p.locator(".draft-actions");
      const xs = await row.locator("a,button").evaluateAll((es) =>
        es.map((e) => {
          const r = e.getBoundingClientRect();
          return [r.left, r.top, r.right, r.bottom];
        }),
      );
      for (let i = 1; i < xs.length; i++)
        assert(xs[i][0] - xs[i - 1][2] >= 9 || xs[i][1] - xs[i - 1][3] >= 9);
      assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    }
    await p.setViewportSize({ width: 1440, height: 900 });
    await p.getByLabel("Task goal").fill("Local fixture");
    await p.getByLabel("Success criteria").fill("Verified locally");
    await btn("Without Meta").click();
    await p.getByLabel(/Recommended experiment speed/).fill("0.8");
    await btn("Review setup →").click();
    await p
      .getByRole("dialog")
      .getByText("Without Meta", { exact: true })
      .waitFor();
    assert(!(await p.getByLabel("Reset speed multiplier").isVisible()));
    await btn("Start experiment").click();
    await p.waitForFunction(() => !document.querySelector("dialog[open]"));
    assert.equal(starts[0].meta_condition, "without");
    assert.equal(starts[0].meta_library, null);
    assert.equal(starts[0].speed_factor, 0.8);
    assert.equal(starts[0].expected_start_pose, "shown");
    await btn("With Meta").click();
    assert.equal(await p.getByLabel("Recommended experiment speed").inputValue(), "0.8");
    await p.getByLabel("Meta reference library").selectOption("B");
    assert.equal(await p.getByLabel("Recommended experiment speed").inputValue(), "0.8");
    await btn("Review setup →").click();
    await btn("Start experiment").click();
    await p.waitForFunction(() => !document.querySelector("dialog[open]"));
    assert.equal(starts[1].meta_library, "B");
    await p.getByRole("link", { name: "Manual control", exact: true }).click();
    await btn("Take control").click();
    await p.getByText("You have control", { exact: true }).waitFor();
    await p.getByLabel("Target (%)").fill("48");
    await btn("Apply opening").click();
    await p.getByText(/manual:gripper · completed/).waitFor();
    await btn("Return control").click();
    await p.route("**/api/hardware/emergency-stop", (r) => {
      assert.equal(r.request().method(), "POST");
      stopped = true;
      return r.fulfill({
        json: {
          latched: true,
          receipt: { targets_accepted: true, request_id: "local-only" },
        },
      });
    });
    await p.locator("#top [data-station-stop]").click();
    await p.getByText(/Last stop request accepted/).waitFor();
    assert.match(p.url(), /#safety$/);
    await p.unroute('**/api/hardware/emergency-stop');
    await p.goto(url+'/hardware/calibration?lang=en');
    await p.waitForFunction(()=>document.documentElement.lang==='en');
    assert.equal(await p.locator('#board button').innerText(),'New session');
    assert.deepEqual(errors, []);
    console.log(
      "Production desk, both Meta payloads, speed, desktop/mobile spacing, native gripper fixture, stop routing and no writes on load passed.",
    );
  } finally {
    if (b) await b.close();
    server.stdin.end("\n");
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
