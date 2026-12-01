'use strict';
(() => {
  const bar = document.createElement('aside');
  bar.id = 'software-stop-bar';
  bar.setAttribute('aria-label', '紧急停止 / Software stop');
  bar.innerHTML = `<button type="button" id="software-stop" aria-label="软件即停，双臂保持 / Stop and hold both arms" disabled><span class="stop-icon" aria-hidden="true">■</span><span>软件即停<small>STOP & HOLD · Esc</small></span></button>
    <details id="software-stop-details"><summary aria-label="停止通道状态与说明 / Stop status and information"><span id="software-stop-indicator">检查中</span></summary><div class="stop-info"><strong id="software-stop-status" role="alert">正在检查停止通道 / Checking stop channel</strong>
    <small>软件停止依赖网络、服务与 CAN；不能替代硬件急停。<br>Software stop depends on communication; not a hardware E-stop.</small>
    <button type="button" id="software-stop-release" hidden>确认现场安全，解除停止锁定 / Release stop latch</button></div></details>`;
  document.body.append(bar);
  const stop = document.getElementById('software-stop');
  const release = document.getElementById('software-stop-release');
  const status = document.getElementById('software-stop-status');
  const details = document.getElementById('software-stop-details');
  const indicator = document.getElementById('software-stop-indicator');
  let session = '', latest = null, pending = 0, sequence = 0, stopUnconfirmed = false, polling = false;

  async function api(suffix, body) {
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 5000);
    try {
    const response = await fetch('/api/hardware/emergency-stop' + suffix, {signal: controller.signal, ...(body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-Console-Request': '1', 'X-Session-Id': session},
      body: JSON.stringify(body)
    })});
    const value = await response.json();
    if (!response.ok) throw Error(value.error || response.status);
    return value;
    } finally { clearTimeout(timer); }
  }
  function render(value) {
    latest = value;
    if (value.latched && value.receipt?.targets_accepted) stopUnconfirmed = false;
    stop.disabled = !value.supported;
    release.hidden = !value.latched || !value.receipt?.request_id;
    if (stopUnconfirmed) status.textContent = '停止未确认！请检查现场并使用硬件急停。 / Stop UNCONFIRMED! Check the scene; use hardware E-stop.';
    else if (!value.supported) status.textContent = '停止通道未就绪，需要更新服务 / Stop channel unavailable';
    else if (value.latched && value.receipt?.targets_accepted)
      status.textContent = '已锁定后续运动，保持请求已接受；请确认实物已停。 / Motion latched; hold accepted. Verify standstill.';
    else if (value.latched)
      status.textContent = '后续运动已锁定，实物停止未确认！ / Motion latched; physical stop UNCONFIRMED!';
    else status.textContent = '停止通道就绪 / Stop channel ready';
    bar.dataset.latched = String(!!value.latched);
    indicator.textContent = stopUnconfirmed ? '未确认' : !value.supported ? '未就绪' : value.latched ? '已锁定' : '就绪';
    if (stopUnconfirmed || !value.supported || value.latched) details.open = true;
  }
  async function requestStop() {
    if (stop.disabled) return;
    const id = ++sequence;
    stopUnconfirmed = true;
    pending++;
    release.hidden = true;
    details.open = true;
    indicator.textContent = '请求中';
    status.textContent = '正在请求双臂停止；尚未确认！ / Requesting stop; NOT YET CONFIRMED!';
    try {
      const value = await api('', {});
      if (id === sequence) render(value);
    } catch (error) {
      if (id === sequence) {
        indicator.textContent = '未确认';
        status.textContent = '停止未确认！请使用现场硬件急停。 / Stop UNCONFIRMED! Use hardware E-stop. ' + error.message;
      }
    } finally { pending--; }
  }
  stop.addEventListener('click', requestStop);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !event.repeat && !stop.disabled) {
      event.preventDefault(); requestStop();
    }
  }, true);
  release.addEventListener('click', async () => {
    if (!latest?.receipt?.request_id || !window.confirm('确认双臂和夹爪已停、现场安全？解除只清除停止锁定，不会恢复实验或开启运动。\nConfirm physical standstill and a safe scene? This does not resume or enable motion.')) return;
    const id = ++sequence;
    pending++;
    try {
      const value = await api('/release', {confirmed: true, expected_stop_id: latest.receipt.request_id});
      if (id === sequence) {
        stopUnconfirmed = false;
        render(value);
        status.textContent = '停止锁定已解除；仍暂停且运动关闭。 / Latch released; still paused and disarmed.';
      }
    } catch (error) { status.textContent = '未解除 / Not released: ' + error.message; }
    finally { pending--; }
  });
  async function poll() {
    if (pending || polling) return;
    polling = true;
    const id = sequence;
    try {
      const value = await api('');
      if (pending || sequence !== id) return;
      session = value.session_id || '';
      render(value);
    } catch (_) {
      details.open = true;
      indicator.textContent = '失联';
      status.textContent = '停止通道失联，无法确认停止！ / Stop channel offline; stop cannot be confirmed!';
      release.hidden = true;
      // Retain a previously available stop button so the operator may retry.
    } finally { polling = false; }
  }
  poll();
  setInterval(poll, 1500);
})();
