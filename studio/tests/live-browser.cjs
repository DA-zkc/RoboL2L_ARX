const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_BIN,
    headless: true,
    args: ["--disable-dev-shm-usage"],
  });
  try {
    const page = await browser.newPage({
        viewport: { width: 1400, height: 950 },
      }),
      requests = [],
      errors = [];
    page.on("request", (r) => {
      if (!r.url().startsWith("blob:")) requests.push([r.method(), r.url()]);
    });
    page.on("pageerror", (x) => errors.push(String(x)));
    const base = process.env.STUDIO_TEST_URL || "http://127.0.0.1:8782";
    await page.goto(base + "/panel");
    await page.getByText("Physical Runtime connected").waitFor();
    assert(
      await page
        .getByRole("button", { name: "Software stop · locked", exact: true })
        .isDisabled(),
    );
    for (const [role, name] of Object.entries({
      global: "Global",
      left_wrist: "Left wrist",
      right_wrist: "Right wrist",
    })) {
      await page.getByRole("button", { name, exact: true }).click();
      for (const kind of ["rgb", "depth"]) {
        const frame = page.waitForResponse(
          (r) =>
            r.url() === base + "/api/live/frame/" + role + "/" + kind &&
            r.status() === 200,
        );
        await page.locator("#kind").selectOption(kind);
        await frame;
        await page.waitForFunction(() => {
          const x = document.querySelector("#frame");
          return !x.hidden && x.naturalWidth > 0 && x.complete;
        });
        console.log(
          role,
          kind,
          await page
            .locator("#frame")
            .evaluate((x) => [x.naturalWidth, x.naturalHeight]),
        );
      }
    }
    await page.getByRole("link", { name: "Hardware", exact: true }).click();
    await page.getByText("Recorded pose time").first().waitFor();
    await page.getByText("Connection and maintenance", { exact: true }).click();
    assert(
      await page
        .getByRole("button", { name: "Connect hardware", exact: true })
        .isDisabled(),
    );
    await page.getByRole("link", { name: "Calibration", exact: true }).click();
    await page.getByRole("heading", { name: "Active calibration" }).waitFor();
    await page.getByRole("link", { name: "Run history", exact: true }).click();
    await page.getByRole("heading", { name: "Physical runs" }).waitFor();
    await page
      .getByRole("link", { name: "Experiment desk", exact: true })
      .click();
    await page.route("**/api/live/state", (r) =>
      r.fulfill({ json: { online: false } }),
    );
    await page.getByText("Physical Runtime unavailable").waitFor();
    assert(await page.locator("#frame").isHidden());
    assert.equal(await page.locator("#frame").getAttribute("src"), null);
    assert(requests.every(([m, u]) => m === "GET" && u.startsWith(base + "/")));
    assert.deepEqual(errors, []);
    console.log(
      "Physical controls, navigation, offline behavior and same-origin GET-only traffic verified.",
    );
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
