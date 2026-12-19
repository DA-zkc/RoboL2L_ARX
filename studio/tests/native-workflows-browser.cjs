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
    const nativeGet = async (path) =>
      await (await fetch(url + "/api/hardware/" + path)).json();
    const nativePost = (path, body, token) =>
      fetch(url + "/api/hardware/" + path, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Session-Id": "fixture",
          "X-Console-Request": "1",
          ...(token ? { "X-Manual-Control": token } : {}),
        },
        body: JSON.stringify(body),
      });
    const command = async (action, args, token) => {
      const { epoch, version, run } = await nativeGet("manual-control");
      return (
        await nativePost(
          "manual-control",
          { epoch, version, run, action, args },
          token,
        )
      ).json();
    };
    const { token } = await command("take", { replace: false });
    assert.ok(token);
    const was = await nativeGet("health");
    for (const [path, body] of [
      ["recovery", { request_id: "test-lease" }],
      ["recovery/prepare", {}],
    ]) {
      const r = await nativePost(path, body);
      assert.equal(r.status, 409);
      const data = await r.json();
      assert.equal(data.error, "recovery_manual_control_owned");
      assert.match(data.next_step, /control/i);
    }
    assert.equal((await nativeGet("health")).paused, was.paused);
    assert.ok((await command("release", {}, token)).released);

    for (const [old, hash] of [
      ["/hardware?focus=exp-recovery-card#experiment-panel", "#safety"],
      ["/hardware/calibration", "#calibration/board"],
      ["/hardware/manual-control", "#manual"],
      ["/hardware?focus=exp-settings", "#library/models"],
    ]) {
      const r = await fetch(url + old, { redirect: "manual" });
      assert.equal(r.status, 302);
      assert.equal(r.headers.get("location"), "/panel" + hash);
    }
    let power,
      owned = true,
      healthy = false,
      paused = true,
      latch = true,
      captured = [],
      progress = { status: "idle" };
    const a = () => ({
      available: healthy,
      stale: false,
      mode: healthy ? "JOINT" : "PROTECT",
      holding: healthy,
      fault: healthy ? null : "Under voltage",
    });
    const stop = () => ({
      supported: true,
      latched: latch,
      receipt: { request_id: "stop1", targets_accepted: false },
      manual_override: { arms: {} },
    });
    const h = () => ({
      session_id: "fixture",
      busy: false,
      task_busy: false,
      faulted: !healthy,
      paused,
      robot: {
        stale: false,
        native_fault: !healthy,
        power_feedback: power,
        arms: { left: a(), right: a() },
      },
      cameras: { global: { available: true } },
    });
    await p.route("**/api/live/**", (r) =>
      r.fulfill({
        json: r.request().url().endsWith("/state")
          ? {
              online: true,
              session: "fixture",
              arms: { left: a(), right: a() },
              cameras: {
                global: { available: true },
                left_wrist: { available: true },
                right_wrist: { available: true },
              },
              stop_latched: latch,
              paused,
              faulted: !healthy,
              diagnosis: {
                stop: stop(),
                robot: h().robot,
                arms: h().robot.arms,
              },
              experiment: { status: "stopped" },
              calibration: {},
              records: [],
            }
          : {},
      }),
    );
    await p.route("**/api/hardware/health", (r) => r.fulfill({ json: h() }));
    await p.route("**/api/hardware/manual-control", (r) =>
      r.fulfill({
        json: {
          session: "fixture",
          epoch: "e",
          version: 1,
          owned,
          stop: stop(),
          teach: {},
        },
      }),
    );
    await p.route("**/api/hardware/recovery", (r) => {
      if (r.request().method() === "POST") {
        captured.push(r.request().postDataJSON());
        progress = {
          status: "running",
          step: "restoring_devices",
          request_id: captured[0].request_id,
        };
      }
      return r.fulfill({ json: progress });
    });
    await p.route("**/api/hardware/emergency-stop/release", (r) => {
      assert.equal(r.request().postDataJSON().expected_stop_id, "stop1");
      latch = false;
      return r.fulfill({ json: stop() });
    });
    await p.route("**/api/hardware/pause", (r) => {
      assert.deepEqual(r.request().postDataJSON(), { paused: false });
      paused = false;
      return r.fulfill({ json: {} });
    });
    await p.goto(url + "/hardware?focus=exp-recovery-card#experiment-panel");
    assert.equal(new URL(p.url()).hash, "#safety");
    const btn = (n) => p.getByRole("button", { name: n, exact: true }),
      dialog = p.getByRole("dialog");
    await btn("Inspect and recover devices").click();
    await dialog.getByText(/Manual control is claimed/).waitFor();
    assert.equal(
      await dialog
        .getByRole("link", { name: /Open manual control/ })
        .getAttribute("href"),
      "#manual/guide",
    );
    assert.deepEqual(captured, []);
    owned = false;
    const recover = dialog.getByRole("button", { name: "Recover devices" });
    await recover.waitFor();
    assert(await recover.isDisabled());
    power = "active_undervoltage";
    await dialog.getByText(/Motors still report undervoltage/).waitFor();
    assert.deepEqual(captured, []);
    power = "retained_protection";
    await dialog.getByText(/All 14 motors/).waitFor();
    await dialog
      .getByRole("button", { name: "Arms and load supported · recover" })
      .click();
    await dialog.getByText(/Recovery in progress/).waitFor();
    assert.equal(captured.length, 1);
    assert.equal(captured[0].hardware_supported, true);
    assert.equal(captured[0].inspection_confirmed, false);
    healthy = true;
    power = "clear";
    progress = {
      ...progress,
      status: "completed",
      step: "ready",
      result: { hold: { accepted: true }, stop_request_id: "stop1" },
    };
    await dialog.getByRole("button", { name: "Clear software stop" }).click();
    await Promise.all([
      p.waitForResponse(
        (r) =>
          r.url().endsWith("/api/hardware/pause") &&
          r.request().method() === "POST",
      ),
      dialog.getByRole("button", { name: "Restore controls" }).click(),
    ]);
    assert.equal(captured.length, 1);
    assert.equal(paused, false);
    await p.keyboard.press("Escape");
    for (const [hash, button, heading] of [
      ["tools/motion", "Trajectory workbench", "Trajectory workbench"],
      ["tools/perception", "Open perception workbench", "Perception workbench"],
      ["tools/agent", "Open task workbench", "CaP task workbench"],
    ]) {
      await p.evaluate((h) => (location.hash = h), hash);
      await btn(button).click();
      await dialog
        .getByRole("heading", { name: heading, exact: true })
        .waitFor();
      assert(!new URL(p.url()).pathname.startsWith("/hardware"));
      await p.keyboard.press("Escape");
    }
    // The synthetic dual-arm fixture must not advertise physical tasks.
    await btn("Open task workbench").click();
    await dialog.getByText("No compatible CaP task is available", {exact:false}).waitFor();
    assert.equal(await dialog.getByRole("button", {name:"Start task",exact:true}).count(), 0);
    await p.keyboard.press("Escape");
    // Intercept only a capability read to inspect the commissioned physical UI.
    // No physical endpoint is submitted; even the actual fixture has no robot.
    let phase = "active";
    const capabilityRoute = async route => {
      const response = await route.fetch();
      const snapshot = await response.json();
      snapshot.capabilities = {...snapshot.capabilities, synthetic:false,
        robot_backend:"arx_x5_2023_dual", station_phase:phase};
      return route.fulfill({response,json:snapshot});
    };
    await p.route("**/api/hardware/state", capabilityRoute);
    await btn("Open task workbench").click();
    const taskSelector = dialog.getByRole("combobox", {name:"Task",exact:true});
    try {
      await taskSelector.waitFor({timeout:7000});
    } catch (error) {
      throw new Error("CaP workbench contents: " + await dialog.innerText(), {cause:error});
    }
    assert.deepEqual(await dialog.locator('select[name="task"] option').allTextContents(), ["Dual-arm joint task"]);
    assert.equal(await dialog.getByLabel("Probe distance (m)").count(), 0);
    assert.equal(await dialog.getByRole("button", {name:"Prepare task",exact:true}).count(), 0);
    assert.equal(await dialog.getByLabel("Joint task goal").count(), 1);
    await p.keyboard.press("Escape");
    phase = "calibration";
    await btn("Open task workbench").click();
    await dialog.getByText("Experiments and CaP tasks are disabled in the calibration-only workcell.").waitFor();
    assert.equal(await dialog.getByRole("button", {name:"Start task",exact:true}).count(), 0);
    await p.keyboard.press("Escape");
    await p.unroute("**/api/hardware/state", capabilityRoute);
    assert(!posts.some(path=>path.endsWith("/cap/start") || path.endsWith("/cap/prepare")));
    const rejectedPrepare = await nativePost("cap/prepare", {});
    assert.equal(rejectedPrepare.status,409);
    assert.equal((await rejectedPrepare.json()).error,"use_dual_joint_task_or_experiment_panel");
    // Exercise the operator editor without a provider call or persistent settings write.
    const model = { mode: "api", reasoning: "medium", profile_id: "openai",
      profiles: Object.fromEntries([["openai","OpenAI 默认 / Default"],["claude","Claude 默认 / Default"],["custom","Lab 默认 / Default"]].map(([id,name]) => [id, {name, provider: id === "claude" ? id : "openai", model: "fixture", base_url: "https://example.invalid/v1"}])) };
    const writes = [];
    await p.route("**/api/hardware/experiment/{settings,test-api,delete-profile}", async r => {
      const req = r.request(), op = new URL(req.url()).pathname.split("/").pop();
      if (req.method() === "GET") return r.fulfill({json: model});
      const body = req.postDataJSON();
      writes.push([op, body]);
      if (op === "settings" && body.profile_name !== undefined) model.profiles[body.profile_id].name = body.profile_name;
      if (op === "delete-profile") delete model.profiles[body.delete_profile_id];
      return r.fulfill({json: {status: "ok"}});
    });
    await p.evaluate(() => { location.hash = "library/models"; });
    const editor = p.locator("#profile-editor"), name = editor.getByLabel("Profile name", {exact:true});
    await editor.locator('select[name="id"] option[value="openai"]').waitFor({state:"attached"});
    const profiles = editor.locator('select[name="id"]');
    assert.deepEqual(await profiles.locator("option").allTextContents(), ["OpenAI Default","Claude Default","Lab 默认 / Default","Create a profile"]);
    assert.equal(await name.inputValue(), "OpenAI Default");
    assert.deepEqual(writes, []);
    await btn("Save settings").click();
    await editor.getByText("Settings saved.", {exact:true}).waitFor();
    assert(!Object.hasOwn(writes[0][1], "profile_name"));
    assert.equal(model.profiles.openai.name, "OpenAI 默认 / Default");
    writes.length=0;
    await name.fill("Edited locally");
    await p.waitForResponse(r => r.url().endsWith("/api/live/state"));
    assert.equal(await name.inputValue(), "Edited locally");
    assert.deepEqual(writes, []);
    await btn("Save settings").click();
    await editor.getByText("Settings saved.", {exact:true}).waitFor();
    assert.equal(writes[0][1].profile_name, "Edited locally");
    await btn("Test saved API profile").click();
    await editor.getByText("Receipt received.", {exact:true}).waitFor();
    assert.deepEqual(writes[1], ["test-api", {profile_id:"openai"}]);
    await editor.locator('select[name="id"]').selectOption("claude");
    assert.equal(await name.inputValue(), "Claude Default");
    await btn("Delete selected profile").click();
    await editor.getByText("Delete “Claude Default”?", {exact:true}).waitFor();
    await btn("Cancel").click();
    assert.equal(writes.length, 2);
    await btn("Delete selected profile").click();
    await btn("Confirm deletion").click();
    await editor.getByText("Profile deleted.", {exact:true}).waitFor();
    assert.deepEqual(writes[2], ["delete-profile", {delete_profile_id:"claude", profile_id:"openai", confirmed:true}]);
    assert.equal(await p.locator("dialog[open]").count(), 0);
    await p.setViewportSize({width:390, height:844});
    assert(await editor.evaluate(e => e.scrollWidth <= e.clientWidth));
    assert.deepEqual(errors, []);
    console.log(
      "Legacy bookmarks, missing hold receipt, manual lease interlock, confirmation, one recovery dispatch, hold/stop/restore and native workbenches passed.",
    );
  } finally {
    if (b) await b.close();
    server.stdin.end("\n");
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
