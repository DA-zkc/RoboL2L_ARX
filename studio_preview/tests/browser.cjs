const { chromium } = require("playwright-core");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const assert = require("node:assert/strict");
const net = require("node:net");
const cwd = path.resolve(__dirname, "..");
async function port() {
  const s = net.createServer();
  await new Promise((r) => s.listen(0, "127.0.0.1", r));
  const p = s.address().port;
  await new Promise((r) => s.close(r));
  return p;
}
(async () => {
  const children = [],
    dir = fs.mkdtempSync(path.join(os.tmpdir(), "arx-ui-qa-"));
  let browser;
  try {
    const e = await port(),
      w = await port();
    for (const [role, p] of [
      ["engine", e],
      ["web", w],
    ])
      children.push(
        spawn(
          "/usr/bin/python3",
          [
            "-B",
            "server.py",
            role,
            "--port",
            String(p),
            "--peer",
            String(e),
            "--state-dir",
            dir,
          ],
          { cwd, stdio: "ignore" },
        ),
      );
    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM_BIN || undefined,
      headless: true,
      args: ["--disable-dev-shm-usage"],
    });
    const page = await browser.newPage({
      viewport: { width: 1440, height: 920 },
    });
    page.setDefaultTimeout(6500);
    const errors = [];
    page.on("pageerror", (x) => errors.push(String(x)));
    page.on("console", (x) => {
      if (x.type() === "error") errors.push(x.text());
    });
    const remote = [];
    page.on("request", (r) => {
      if (
        !r.url().startsWith("http://127.0.0.1:" + w + "/") &&
        !r.url().startsWith("http://127.0.0.1:8782/")
      )
        remote.push(r.url());
    });
    await page.goto("http://127.0.0.1:8782/simulation");
    await page.getByRole("heading", { name: "Workcell view" }).waitFor();
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: "desk-desktop.png", fullPage: true });
    console.log("Deployed preview loaded, local assets present.");
    await page.goto("http://127.0.0.1:" + w + "/simulation");
    const btn = (name) => page.getByRole("button", { name, exact: true });
    const dialog = page.getByRole("dialog");
    const heading = (name) => page.getByRole("heading", { name, exact: true });
    await btn("Right wrist").click();
    await btn("Enlarge camera view").click();
    await dialog.getByRole("heading", { name: "Right wrist view" }).waitFor();
    await page.keyboard.press("Escape");
    await btn("Preview controls").click();
    await dialog
      .locator(".row")
      .filter({ hasText: "Right wrist camera" })
      .getByRole("button")
      .click();
    await dialog.getByRole("button", { name: "Restore" }).waitFor();
    await page.keyboard.press("Escape");
    assert(await btn("Review and start").isDisabled());
    await page.getByText("No camera feedback").waitFor();
    await page.screenshot({ path: "desk-blocked.png" });
    await btn("Preview controls").click();
    await dialog.getByRole("button", { name: "Restore" }).click();
    await dialog
      .getByRole("button", { name: "Restore" })
      .waitFor({ state: "detached" });
    await page.keyboard.press("Escape");
    await btn("Review and start").click();
    await btn("Cancel").click();
    assert(await heading("New experiment").isVisible());
    await btn("Review and start").click();
    await btn("Return and start").click();
    await heading("Block transfer").waitFor();
    await heading("Reset the fixture scene").waitFor({ timeout: 26000 });
    await page.screenshot({ path: "desk-operator.png" });
    await btn("Reset and continue").click();
    await dialog.getByRole("button", { name: "Reset and continue" }).click();
    await heading("New experiment").waitFor({ timeout: 26000 });
    await btn("View history").click();
    await page.locator(".historyrow").first().click();
    await heading("Run timeline").waitFor();
    await btn("Use task again").click();
    await heading("New experiment").waitFor();
    await page.getByRole("link", { name: "Calibration", exact: true }).click();
    await btn("New calibration").click();
    await dialog.locator("#cf-profile").selectOption("Fine");
    await btn("Create batch").click();
    for (const arm of ["Left", "Right"])
      for (let i = 0; i < 4; i++)
        await btn(arm + " arm · " + i + " samples").click();
    await btn("Validate fixtures").click();
    await page.getByText("Outside limits").waitFor();
    await btn("Save result").click();
    await page.getByText("Failed", { exact: true }).waitFor();
    assert(await heading("Active calibration").isVisible());
    await page.screenshot({ path: "desk-calibration.png" });
    await page
      .getByRole("link", { name: "Experiment desk", exact: true })
      .click();
    await btn("Software stop").click();
    await btn("Stop active").waitFor();
    assert(await btn("Review and start").isDisabled());
    await btn("Stop active").click();
    await btn("Clear stop").click();
    await dialog.getByRole("button", { name: "Clear stop" }).click();
    await btn("Software stop").waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: "desk-mobile.png", fullPage: true });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await btn("Toggle navigation").click();
    await page.getByRole("link", { name: "Hardware", exact: true }).click();
    await heading("Robot arms").waitFor();
    assert.deepEqual(errors, []);
    assert.deepEqual(remote, []);
    console.log(
      "Browser workflow checks passed: review/cancel/start, awaited reset, history, reuse, hardware failure, calibration validation, software stop, mobile navigation; no external requests or console errors.",
    );
  } finally {
    if (browser) await browser.close();
    for (const c of children) c.kill("SIGTERM");
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
