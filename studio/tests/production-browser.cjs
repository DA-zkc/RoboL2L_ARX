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
      env: { ...process.env, PYTHONPATH: [".", "tests", process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) },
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
      starts = [], running = false, depthAvailable = false;
    await p.route("**/api/live/**", (r) => {
      const a = { available: true },
        cam = { available: true };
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
          status: running ? "generating" : "stopped",
          session_id: running ? "desk-fixture" : null,
          fixed_initial_pose: { id: "shown" },
          recording_channels: depthAvailable ? ["color", "depth"] : undefined,
          attempts: 1,
        },
        calibration: { batch: {id:"batch"} },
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
    await p.route("**/api/live/frame/**", (r) =>
      r.fulfill({ path: path.join(__dirname, "../static/assets/left.webp") }),
    );
    await p.route("**/api/hardware/experiment/start", (r) => {
      running = true;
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
    await p.locator('[data-role="left_wrist"]').click();
    await p.locator("#kind").selectOption("depth");
    await p.waitForFunction(() => document.querySelector("#frame").naturalWidth > 0);
    await p.evaluate(() => document.fonts.ready);
    const cameraGeometry = () => p.evaluate(() =>
      [".camera", ".camtools", ".screen", "#frame", ".camfoot"].map(selector => {
        const r = document.querySelector(selector).getBoundingClientRect();
        return [r.left + scrollX, r.top + scrollY, r.width, r.height];
      }),
    );
    for (const width of [1854, 1440, 1024, 768, 390]) {
      await p.setViewportSize({width, height: 960});
      const initial = await cameraGeometry();
      for (const choice of ["Without Meta", "With Meta"]) {
        await btn(choice).click();
        assert.equal(await btn(choice).getAttribute("aria-pressed"), "true");
        assert.equal(await p.getByLabel("Meta reference library").isVisible(), choice === "With Meta");
        assert.deepEqual(await cameraGeometry(), initial, `Camera layout shifted at ${width}px selecting ${choice}`);
        assert.equal(await p.locator('[data-role="left_wrist"]').getAttribute("aria-pressed"), "true");
        assert.equal(await p.locator("#kind").inputValue(), "depth");
      }
    }
    assert.deepEqual(posts, []);
    for (const h of [
      { width: 1440, height: 900 },
      { width: 1024, height: 900 },
      { width: 800, height: 900 },
      { width: 390, height: 844 },
      { width: 320, height: 740 },
    ]) {
      await p.setViewportSize(h);
      const fits = await p.locator(".speed-caption").evaluate(el => {
        const range = document.createRange();
        range.selectNodeContents(el);
        const rects = [...range.getClientRects()].filter(r => r.width && r.height);
        const label = el.closest("label").getBoundingClientRect();
        return rects.length && Math.max(...rects.map(r => r.top)) < Math.min(...rects.map(r => r.bottom))
          && rects.every(r => r.left >= label.left - 1 && r.right <= label.right + 1 && r.right <= innerWidth);
      });
      assert(fits, `Speed caption wrapped or overflowed at ${h.width}px`);
      const row = p.locator(".draft-actions");
      const xs = await row.locator("a,button").evaluateAll((es) =>
        es.map((e) => {
          const r = e.getBoundingClientRect();
          return [r.left, r.top, r.right, r.bottom];
        }),
      );
      for (let i = 1; i < xs.length; i++)
        assert(xs[i][0] - xs[i - 1][2] >= 9 || xs[i][1] - xs[i - 1][3] >= 9);
      if (h.width !== 320) assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
    }
    await p.setViewportSize({ width: 1440, height: 900 });
    await p.getByLabel("Task goal").fill("Local fixture");
    await p.getByLabel("Success criteria").fill("Verified locally");
    await btn("Without Meta").click();
    const speed = p.getByLabel("Recommended experiment speed", {exact: true});
    for (const value of ["", "0", "-0.1", "1.0001"]) {
      await speed.fill(value);
      await btn("Review setup →").click();
      assert(await speed.evaluate(el => !el.validity.valid));
      assert.equal(await p.locator("dialog[open]").count(), 0);
      assert.equal(starts.length, 0);
    }
    for (const value of ["0.001", "1"]) {
      await speed.fill(value);
      assert(await speed.evaluate(el => el.validity.valid));
    }
    await p.getByLabel(/Recommended experiment speed/).fill("0.8");
    const start = p.locator(".draft-actions").getByRole("button", {name: "Start experiment"});
    const deskURL = p.url();
    const geometryByWidth = new Map();
    for (const width of [1440, 768, 390]) {
      await p.setViewportSize({width, height: 900});
      geometryByWidth.set(width, await cameraGeometry());
    }
    await p.setViewportSize({width: 1440, height: 900});
    await p.evaluate(() => { window.originalCamera = document.querySelector("#frame"); });
    p.once("dialog", async dialog => {
      assert.match(dialog.message(), /Both arms and grippers.*shown/);
      await dialog.dismiss();
    });
    await start.click();
    assert.equal(starts.length, 0);
    p.once("dialog", dialog => dialog.accept());
    await start.click();
    await p.getByText("Current experiment", {exact: true}).waitFor();
    assert.equal(p.url(), deskURL);
    assert(await p.evaluate(() => window.originalCamera === document.querySelector("#frame")));
    for (const [width, before] of geometryByWidth) {
      await p.setViewportSize({width, height: 900});
      const after = await cameraGeometry();
      // Status notices above the desk can change its vertical offset.
      const relative = boxes => boxes.map(([x,y,w,h]) => [x,y-boxes[0][1],w,h]);
      assert.deepEqual(relative(after), relative(before), `Camera layout changed on start at ${width}px`);
    }
    assert.equal(await p.locator('[data-role="left_wrist"]').getAttribute("aria-pressed"), "true");
    assert.equal(await p.locator("#kind").inputValue(), "depth");
    const stopRequests = [];
    for (const k of ["pause", "end"]) await p.route("**/api/hardware/experiment/" + k, r => {
      assert.deepEqual(r.request().postDataJSON(), {session_id: "desk-fixture"});
      stopRequests.push(k);
      if (k === "end") running = false;
      return r.fulfill({json: {}});
    });
    await btn("Stop next dispatch").click();
    await p.waitForResponse(r => r.url().endsWith("/api/live/state"));
    p.once("dialog", d => d.dismiss());
    await btn("End experiment").click();
    assert.deepEqual(stopRequests, ["pause"]);
    p.once("dialog", d => d.accept());
    await btn("End experiment").click();
    await start.waitFor();
    await p.setViewportSize({width: 1440, height: 900});
    assert.equal(starts[0].meta_condition, "without");
    assert.equal(starts[0].meta_library, null);
    assert.equal(starts[0].speed_factor, 0.8);
    assert.equal(starts[0].expected_start_pose, "shown");
    await btn("With Meta").click();
    assert.equal(await p.getByLabel("Recommended experiment speed").inputValue(), "0.8");
    await p.getByLabel("Meta reference library").selectOption("B");
    assert.equal(await p.getByLabel("Recommended experiment speed").inputValue(), "0.8");
    await btn("Review setup →").click();
    assert(await p.getByLabel("Global Depth", {exact:true}).isDisabled());
    assert(!(await p.getByLabel("Global Color", {exact:true}).isDisabled()));
    await btn("Close dialog").click();
    depthAvailable = true;
    await p.waitForResponse(r => r.url().endsWith("/api/live/state"));
    await btn("Review setup →").click();
    for (const key of ["Global Color", "Global Depth", "Left wrist Depth"]) await p.getByLabel(key,{exact:true}).check();
    assert(!(await p.getByLabel("Left wrist Color",{exact:true}).isChecked()));
    assert(!(await p.getByLabel("Right wrist Depth",{exact:true}).isChecked()));
    assert(!(await p.getByLabel("Reset speed multiplier").isVisible()));
    assert.equal(await p.getByRole("dialog").getByRole("button", {name: "Start experiment"}).count(), 0);
    await p.getByRole("button", {name: "Close dialog"}).click();
    p.once("dialog", dialog => dialog.accept());
    await start.click();
    await p.getByText("Current experiment", {exact: true}).waitFor();
    assert.equal(starts.length, 2);
    assert.equal(starts[1].meta_library, "B");
    assert.deepEqual(starts[0].record_cameras, []);
    assert.deepEqual(starts[1].record_cameras, ["global", "global:depth", "left_wrist:depth"]);
    await p.getByRole("link", { name: "Manual control", exact: true }).click();
    await btn("Take control").click();
    await p.getByText("You have control", { exact: true }).waitFor();
    await p.getByLabel("Target (%)").fill("48");
    await btn("Apply opening").click();
    await p.getByText(/manual:gripper · completed/).waitFor();
    await btn("Return control").click();
    let owned = true, captured = false, phase = "idle", gesture = [];
    await p.route("**/api/hardware/manual-control", r => r.fulfill({json:{session:"fixture",owned}}));
    await p.route("**/api/hardware/calibration/*", r => {
      const k = new URL(r.request().url()).pathname.split("/").pop();
      const session = () => ({id:"batch",samples:captured ? [{id:"saved-1",side:"left", rms_px:{wrist:0.42,global:0.25}}] : []});
      if (k === "status") return r.fulfill({json:{ session:session(),
        teach:{side:"left",phase,active:phase==="locking"||phase==="drag",receipt:phase==="held"?{target_rad:[0.1]}:null,error:phase==="error"?"hold failed":null}
      }});
      gesture.push(k);
      if (k === "prepare") return r.fulfill({json:{token:"gesture"}});
      if (k === "heartbeat") {phase="drag"; return r.fulfill({json:{phase}});}
      if (k === "capture") {assert.equal(phase,"held");assert.deepEqual(r.request().postDataJSON(),{id:"batch",side:"left"});captured=true;return r.fulfill({json:session()});}
      assert.equal(k, "release");
      phase="locking";
      return r.fulfill({json:{}});
    });
    await p.evaluate(() => location.hash = "calibration/board");
    assert.equal(await p.locator("#solo-capture").count(),0);
    const teachPanel = p.locator("#teach-panel");
    await teachPanel.waitFor();
    assert.equal(await p.locator("dialog[open]").count(),0);
    for (const name of ["Open supported-arm teaching","Park","Recheck hold"])
      assert.equal(await btn(name).count(),0);
    assert.equal(await btn("Capture").count(),1);
    assert.deepEqual(gesture,[]);
    await p.getByText(/Manual control is claimed/).waitFor();
    assert(await btn("Hold to guide").isDisabled());
    owned = false;
    const guide = btn("Hold to guide");
    await guide.waitFor();
    assert.match(await p.locator("[data-sample-guidance]").innerText(), /12 distinct poses per arm \(24 total\)/);
    await p.getByLabel("I am supporting the selected arm.").check();
    const capture=teachPanel.getByRole("button",{name:"Capture",exact:true});
    assert(await capture.isDisabled());
    await guide.focus();
    await p.keyboard.down("Space");
    await p.getByText(/Teaching · drag/).waitFor();
    await p.keyboard.up("Space");
    await p.getByText(/Hold requested.*No sample saved/).waitFor();
    assert(await capture.isDisabled());
    phase="held";
    await p.getByText(/then click Capture/).waitFor();
    assert.equal(gesture.filter(k=>k==="capture").length,0);
    await capture.click();
    await p.getByText("Saved left sample #1.", {exact:true}).waitFor();
    assert(await capture.isDisabled());
    assert.match(await p.locator("[data-sample-progress]").innerText(), /Left: 1 saved · 11 more to reach 12. Right: 0 saved · 12 more to reach 12/);
    assert.match(await p.locator("[data-sample-progress]").innerText(), /Next left sample #2.*0.420 px.*0.250 px/);
    await guide.focus();
    await p.keyboard.down("Space");
    await p.getByText(/Teaching · drag/).waitFor();
    await p.evaluate(() => window.dispatchEvent(new Event("blur")));
    await p.keyboard.up("Space");
    await p.getByText(/Hold requested.*No sample saved/).waitFor();
    phase="error";
    await p.getByText(/Hold unconfirmed/).waitFor();
    assert(await capture.isDisabled());
    assert.equal(gesture.filter(k=>k==="capture").length,1);
    assert.equal(gesture.filter(k=>k==="release").length,2);
    await guide.focus();
    await p.keyboard.down("Space");
    await teachPanel.getByText(/Teaching · drag/).waitFor();
    await p.getByRole("button",{name:"Samples & results",exact:true}).click();
    await p.waitForFunction(() => !document.querySelector("#teach-panel"));
    await p.keyboard.up("Space");
    await p.getByRole("button",{name:"Board & capture",exact:true}).click();
    await teachPanel.getByLabel("I am supporting the selected arm.").waitFor();
    assert(!(await teachPanel.getByLabel("I am supporting the selected arm.").isChecked()));
    assert(await capture.isDisabled());
    assert.equal(gesture.filter(k=>k==="release").length,3);
    assert.equal(gesture.filter(k=>k==="capture").length,1);
    assert.equal(await p.locator("dialog[open]").count(),0);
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
    stopped = false; // The preceding software-stop scenario has finished on this fixture.
    await p.goto(url+'/hardware/calibration?lang=en');
    await p.waitForURL('**/panel#calibration/board');
    await p.waitForFunction(()=>document.documentElement.lang==='en');
    await p.getByRole('button',{name:'New batch',exact:true}).waitFor();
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
