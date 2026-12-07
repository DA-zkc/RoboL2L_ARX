const $ = (id) => document.getElementById(id);
let busy = false,
  current = null;
function paint() {
  const physical =
    current?.runtime?.backend === "arx_x5_2023_dual" && !current.runtime.closed;
  const active = current?.runtime?.busy || current?.runtime?.cap_running;
  $("state").textContent = !current
    ? "Station feedback unavailable. Check the local ARX service."
    : physical
      ? "Connected to the ARX Runtime."
      : current.running
        ? "Another session is active. Close it from the station console before connecting ARX."
        : "Ready to connect. Keep the workcell clear while both arms initialize.";
  $("open").hidden = !physical;
  $("connect").hidden = physical;
  $("connect").disabled = busy || !current || current.running;
  $("reload").disabled =
    busy ||
    !physical ||
    active ||
    current.runtime.hardware_lifecycle?.mode !== "resident_arx_owner_v1";
  for (const id of ["maintain", "disconnect"])
    $(id).disabled = busy || !physical || active || !$("support").checked;
}
async function request(path, body) {
  const r = await fetch("/api/launcher/" + path, {
    cache: "no-store",
    ...(body
      ? {
          method: "POST",
          headers: {
            "X-Console-Request": "1",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
        }
      : {}),
  });
  const v = await r.json();
  if (!r.ok) throw Error(v.error);
  return v;
}
async function read() {
  if (busy) return;
  try {
    current = await request("state");
  } catch {
    current = null;
  }
  paint();
}
async function run(path, body) {
  if (busy) return;
  busy = true;
  paint();
  $("note").textContent = "Waiting for the station receipt…";
  try {
    await request(path, body);
    $("note").textContent = "Station request completed.";
    if (path === "connect" || path === "reload") location.assign("/panel");
  } catch (e) {
    $("note").textContent =
      e.message +
      ". Check the station status and the current operation before repeating this request.";
  } finally {
    busy = false;
    $("support").checked = false;
    await read();
  }
}
$("connect").onclick = () => run("connect", { backend: "arx_x5_2023_dual" });
$("reload").onclick = () => run("reload", {});
$("support").onchange = paint;
for (const [id, action] of [
  ["maintain", "reload"],
  ["disconnect", "stop"],
])
  $(id).onclick = () => {
    if ($("support").checked)
      run("maintenance/" + action, { hardware_supported: true });
  };
read();
setInterval(read, 2500);
