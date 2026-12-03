'use strict';
(() => {
  // The experiment stop lives beside machine status; other pages use the dock.
  const viewport = document.createElement('div');
  viewport.id = 'software-stop-viewport';
  for (const child of [...document.body.children]) {
    if (['HEADER','NAV','MAIN'].includes(child.tagName)) viewport.append(child);
  }
  document.body.prepend(viewport);
  document.body.classList.add('has-stop-dock');
  const bar = document.createElement('aside');
  bar.id = 'software-stop-bar';
  bar.setAttribute('aria-label', '紧急停止 / Software stop');
  bar.innerHTML = `<button type="button" id="software-stop-jump" aria-controls="software-stop-details"><span id="software-stop-indicator">检查中</span><small>停止状态与人工接管 / Stop & manual controls ↑</small></button>
    <button type="button" id="software-stop" aria-label="软件即停，双臂保持 / Stop and hold both arms" disabled><span class="stop-icon" aria-hidden="true">■</span><span>软件即停<small>STOP & HOLD · Esc</small></span></button>`;
  document.body.append(bar);
  const details = document.createElement('details');
  details.id = 'software-stop-details';
  details.className = 'software-stop-card';
  details.innerHTML = `<summary>停止状态与人工接管 <small>Stop & manual controls</small></summary><div class="stop-info"><strong id="software-stop-status" role="alert">正在检查停止通道 / Checking stop channel</strong>
    <small>软件停止依赖网络、服务与 CAN；不能替代硬件急停。<br>Software stop depends on communication; not a hardware E-stop.</small>
    <button type="button" id="software-stop-release" hidden>1. 解除停止锁定 / Release stop latch</button>
    <button type="button" id="software-stop-resume" hidden>2. 恢复操作按钮 / Enable controls</button>
    <p id="software-stop-recovery-status" role="status"></p>
    <div id="software-stop-manual" hidden></div></div>`;
  const main = viewport.querySelector('main');
  function sizeDock() {
    const inline = bar.parentElement !== document.body;
    document.body.style.setProperty('--stop-dock-height', inline ? '0px' : bar.getBoundingClientRect().height+'px');
  }
  function locateDetails() {
    const active = document.querySelector('.page-panel:not([hidden])');
    const stopHost = active?.id === 'experiment-panel' ? document.getElementById('exp-machine-heading') : null;
    const stopParent = stopHost || document.body;
    if (bar.parentElement !== stopParent) stopParent.append(bar);
    document.body.classList.toggle('has-inline-stop', !!stopHost);
    sizeDock();
    const host = active?.id === 'experiment-panel' ? document.getElementById('exp-stop-recovery')
      : active?.querySelector('[data-stop-recovery]');
    if (host) {
      host.hidden = false;
      if (details.parentElement !== host) host.append(details);
    } else if (main && details.parentElement !== main) main.prepend(details);
  }
  locateDetails();
  document.querySelectorAll('[data-panel]').forEach(button => button.addEventListener('click', () => {
    locateDetails();
    // Panel visibility is changed by the app's later click handler.
    setTimeout(locateDetails, 0);
  }));
  document.getElementById('software-stop-jump').addEventListener('click', () => {
    locateDetails(); details.open = true;
    details.scrollIntoView({block:'nearest', behavior:'smooth'});
    details.querySelector('summary').focus({preventScroll:true});
  });
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(sizeDock).observe(bar);
  const stop = document.getElementById('software-stop');
  const release = document.getElementById('software-stop-release');
  const resume = document.getElementById('software-stop-resume');
  const recoveryStatus = document.getElementById('software-stop-recovery-status');
  const status = document.getElementById('software-stop-status');
  const indicator = document.getElementById('software-stop-indicator');
  let session = '', latest = null, health = null, pending = 0, sequence = 0, stopUnconfirmed = false, polling = false;
  let recoveryMessage = '', channelAvailable = false;
  let manualMessage = '';
  let previousAttention = '';
  const manualViews = [document.getElementById('software-stop-manual')].map(panel => {
    panel.innerHTML = `<strong>即停中的人工接管 / Manual control during stop</strong>
      <p>无需解除停止。自动程序保持锁定；手动摆位中也可单独松爪。<br>Automatic commands stay locked. Grippers remain available during guidance.</p>
      <label>摆位倒计时 / Guidance delay (s) <input data-manual-delay type="number" min="0" step="1" value="5"></label>
      <small>启动摆位后请托稳所选臂，倒计时结束进入手动引导。再次即停会取消倒计时并请求保持。<br>Support the selected arm before the countdown ends. Stop cancels guidance and requests hold.</small>
      <div class="manual-override-arms">${['left','right'].map(side => `<div>
        <strong>${side === 'left' ? '左臂 / Left' : '右臂 / Right'}</strong><p data-manual-state="${side}"></p>
        <button type="button" data-manual-guide="${side}">手动摆位 / Guide</button>
        <button type="button" data-manual-hold="${side}">锁定当前位置 / Hold</button>
        <button type="button" data-manual-open="${side}">${side === 'left' ? '松开左爪' : '松开右爪'} / Open gripper</button>
      </div>`).join('')}</div><p data-manual-feedback role="status"></p>`;
    for (const side of ['left','right']) {
      panel.querySelector(`[data-manual-guide="${side}"]`).addEventListener('click', () =>
        requestManual('guide', side, panel.querySelector('[data-manual-delay]').value.trim() === ''
          ? NaN : Number(panel.querySelector('[data-manual-delay]').value)));
      panel.querySelector(`[data-manual-hold="${side}"]`).addEventListener('click', () => requestManual('hold', side));
      panel.querySelector(`[data-manual-open="${side}"]`).addEventListener('click', () => requestManual('open_gripper', side));
    }
    return panel;
  });

  function renderManual() {
    const supported = latest?.manual_override?.version >= 1;
    const phases = {idle:'待操作 / Ready',countdown:'倒计时 / Countdown',drag:'手动引导中 / Guiding',
      held:'已请求位置保持 / Hold accepted',cancelled:'倒计时已取消 / Cancelled',
      interrupted:'已被停止中断 / Stopped',error:'未完成，请查看反馈 / Incomplete'};
    for (const panel of manualViews) {
      panel.hidden = !latest?.latched;
      panel.querySelector('[data-manual-feedback]').textContent = !supported
        ? '人工接管接口尚未加载，需要更新服务 / Manual takeover requires a service update'
        : !latest?.receipt?.request_id ? '停止回执尚未确认，请重新请求即停 / Stop receipt unconfirmed; request Stop again'
        : manualMessage;
      for (const side of ['left','right']) {
        const row = latest?.manual_override?.arms?.[side] || {phase:'idle'};
        const blocked = !channelAvailable || !supported || !latest?.latched || !latest?.receipt?.request_id || pending > 0;
        panel.querySelector(`[data-manual-state="${side}"]`).textContent = [phases[row.phase],
          row.phase === 'countdown' ? Math.ceil(row.countdown_s || 0)+' s' : '', row.error || row.receipt?.reason].filter(Boolean).join(' · ');
        panel.querySelector(`[data-manual-guide="${side}"]`).disabled = blocked || ['countdown','drag'].includes(row.phase);
        const hold = panel.querySelector(`[data-manual-hold="${side}"]`);
        hold.disabled = blocked;
        hold.textContent = row.phase === 'countdown' ? '取消倒计时 / Cancel' : '锁定当前位置 / Hold';
        panel.querySelector(`[data-manual-open="${side}"]`).disabled = blocked;
      }
    }
  }

  async function request(path, body) {
    const timeout = path === 'emergency-stop/manual' ? 1000 * (latest?.manual_override?.request_timeout_s || 15) : 5000;
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), timeout);
    try {
    const response = await fetch('/api/hardware/' + path, {signal: controller.signal, ...(body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-Console-Request': '1', 'X-Session-Id': session},
      body: JSON.stringify(body)
    })});
    const value = await response.json();
    if (!response.ok) throw Error(value.message_zh || value.error || response.status);
    return value;
    } finally { clearTimeout(timer); }
  }
  const api = (suffix, body) => request('emergency-stop' + suffix, body);
  function recoveryReason() {
    if (!channelAvailable) return '停止状态读取失败，无法恢复操作；请检查连接 / Stop status unavailable; check connection';
    if (latest?.latched && latest?.manual_override?.version >= 1)
      return '可直接使用下方人工接管，无需解除停止。恢复自动操作时才需解除锁定 / Manual control is available below; release only to restore automatic controls';
    if (health?.busy || health?.task_busy) return '正在结束当前步骤；退出后可恢复操作 / Waiting for the current worker to exit';
    if (latest?.latched) return '停止仍锁定：先确认现场安全并解除锁定，再恢复操作按钮 / Release the stop latch first';
    if (stopUnconfirmed) return '停止尚未确认，请先检查现场并重新确认停止状态 / Stop is not confirmed; check the scene and stop status';
    if (!health) return '控制台状态暂不可用，确认状态后可恢复操作 / Console status unavailable; waiting for confirmation';
    if (health.faulted || health.recovery_requires_inspection)
      return '设备故障或动作结果待核查，请先使用设备监控中的检查并恢复 / Inspect and recover the device first';
    if (health.paused) return '停止锁定已解除，控制台仍暂停。点击“恢复操作按钮”后即可选择摆位或复位 / Latch clear; enable controls to continue manually';
    return '操作按钮已恢复。请选择手动摆位或复位；本操作不续跑实验 / Controls ready; choose guidance or reset';
  }
  function renderRecovery() {
    const blocked = !channelAvailable || pending > 0 || health?.busy || health?.task_busy;
    const canRelease = !!(latest?.supported && latest.latched && latest.receipt?.request_id);
    const canResume = !latest?.latched && !!health?.paused;
    release.hidden = !canRelease;
    release.disabled = !!blocked;
    if (Object.values(latest?.manual_override?.arms || {}).some(row => ['countdown','drag'].includes(row.phase))) release.disabled = true;
    resume.hidden = !canResume;
    resume.disabled = !!(blocked || !health || stopUnconfirmed || health?.faulted || health?.recovery_requires_inspection);
    const text = (channelAvailable && recoveryMessage) || recoveryReason();
    recoveryStatus.textContent = text;
    renderManual();
  }
  function render(value) {
    latest = value;
    if (value.latched && value.receipt?.targets_accepted) stopUnconfirmed = false;
    stop.disabled = !value.supported;
    if (stopUnconfirmed) status.textContent = '停止未确认！请检查现场并使用硬件急停。 / Stop UNCONFIRMED! Check the scene; use hardware E-stop.';
    else if (!value.supported) status.textContent = '停止通道未就绪，需要更新服务 / Stop channel unavailable';
    else if (value.latched && Object.values(value.manual_override?.arms || {}).some(row => row.phase === 'drag'))
      status.textContent = '自动程序已锁定；人工引导开启。再次即停可停止人工操作。 / Automatic commands locked; manual guidance active. Stop again to hold.';
    else if (value.latched && value.receipt?.targets_accepted)
      status.textContent = '已锁定后续运动，保持请求已接受；请确认实物已停。 / Motion latched; hold accepted. Verify standstill.';
    else if (value.latched)
      status.textContent = '后续运动已锁定，实物停止未确认！ / Motion latched; physical stop UNCONFIRMED!';
    else status.textContent = health?.paused ? '停止锁定已解除；控制台仍暂停 / Latch clear; console paused' : '停止通道就绪 / Stop channel ready';
    bar.dataset.latched = String(!!value.latched);
    indicator.textContent = stopUnconfirmed ? '未确认' : !value.supported ? '未就绪' : value.latched ? '已锁定' : health?.paused ? '已暂停' : '就绪';
    const attention = stopUnconfirmed ? 'unconfirmed' : !value.supported ? 'unavailable' : value.latched ? 'latched' : health?.paused ? 'paused' : '';
    details.dataset.attention = attention;
    if (attention && attention !== previousAttention) details.open = true;
    previousAttention = attention;
    renderRecovery();
  }
  async function requestStop() {
    if (stop.disabled) return;
    const id = ++sequence;
    stopUnconfirmed = true;
    pending++;
    recoveryMessage = '';
    manualMessage = '';
    renderRecovery();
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
    } finally { pending--; renderRecovery(); }
  }
  stop.addEventListener('click', requestStop);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !event.repeat && !stop.disabled) {
      event.preventDefault(); requestStop();
    }
  }, true);
  async function requestManual(action, side, delay = 0) {
    if (pending || !channelAvailable || !latest?.latched || !latest?.receipt?.request_id || !(latest?.manual_override?.version >= 1)) return;
    if (!Number.isFinite(delay) || delay < 0) {
      manualMessage = '请输入非负的倒计时秒数 / Enter a nonnegative delay'; renderManual(); return;
    }
    const id = ++sequence;
    pending++; manualMessage = '正在提交人工操作 / Submitting manual action'; renderRecovery();
    try {
      const value = await api('/manual', {action, side, delay_s:delay, confirmed:true,
        expected_stop_id:latest.receipt.request_id, request_id:crypto.randomUUID()});
      if (id !== sequence) return;
      const receipt = value.manual_receipt;
      if (!receipt?.accepted) throw Error(receipt?.error || receipt?.receipt?.reason || 'native_command_not_accepted');
      manualMessage = action === 'guide' ? '摆位倒计时已启动，请托稳所选臂 / Countdown started; support the selected arm'
        : action === 'hold' ? '锁位或取消请求已接受，请核对现场状态 / Hold or cancellation accepted; check the arm'
        : '松爪目标已发送，请检查实际开度 / Open target sent; check physical opening';
      render(value);
    } catch (error) {
      if (id === sequence) manualMessage = '人工操作未确认，请继续托稳并检查现场；可再次即停 / Manual action not confirmed; keep supporting and check the scene. Stop remains available. '+error.message;
    } finally { pending--; renderRecovery(); }
  }
  window.robotManualOverride = requestManual;
  async function requestRelease() {
    if (release.disabled || !latest?.latched || !latest?.receipt?.request_id || !window.confirm('确认双臂和夹爪已停、现场安全？解除只清除停止锁定，不会恢复实验或开启运动。\nConfirm physical standstill and a safe scene? This does not resume or enable motion.')) return;
    const id = ++sequence;
    pending++;
    recoveryMessage = '正在解除停止锁定 / Releasing stop latch'; renderRecovery();
    try {
      const value = await api('/release', {confirmed: true, expected_stop_id: latest.receipt.request_id});
      if (id === sequence) {
        stopUnconfirmed = false;
        health = {...health, paused: true};
        recoveryMessage = '';
        render(value);
        status.textContent = '停止锁定已解除；仍暂停且运动关闭。 / Latch released; still paused and disarmed.';
      }
    } catch (error) { if (id === sequence) recoveryMessage = '未解除 / Not released: ' + error.message; }
    finally { pending--; renderRecovery(); }
  }
  async function requestResume() {
    if (resume.disabled || resume.hidden || pending) return;
    const id = ++sequence, expectedSession = session;
    pending++; recoveryMessage = '正在确认当前状态 / Checking current state'; renderRecovery();
    try {
      // Recheck immediately before the explicit operator action. A concurrent
      // stop invalidates this action; never chain release into unpausing.
      const [value, current] = await Promise.all([api(''), request('health')]);
      if (id !== sequence) return;
      if (value.session_id !== expectedSession || current.session_id !== expectedSession)
        throw Error('控制台已更换，请刷新页面 / Console changed; refresh the page');
      latest = value; health = current;
      if (typeof current.paused !== 'boolean') throw Error('控制台状态不可用 / Console state unavailable');
      if (value.latched || current.busy || current.task_busy || current.faulted || current.recovery_requires_inspection)
        throw Error(recoveryReason());
      if (current.paused) {
        const result = await request('pause', {paused: false});
        if (id !== sequence) return;
        if (result.capabilities?.paused !== false) throw Error('控制台尚未确认恢复 / Resume not confirmed');
        health = {...current, paused: false};
      }
      recoveryMessage = '操作按钮已恢复，请选择下方手动摆位或复位；实验不会自动继续 / Controls enabled; experiment not resumed';
      render(latest);
    } catch (error) { if (id === sequence) recoveryMessage = '操作未恢复 / Controls not enabled: ' + error.message; }
    finally { pending--; renderRecovery(); }
  }
  release.addEventListener('click', requestRelease);
  resume.addEventListener('click', requestResume);
  async function poll() {
    if (pending || polling) return;
    polling = true;
    const id = sequence;
    try {
      // A slow health request must not delay enabling or updating Stop itself.
      const healthRequest = request('health').catch(() => null);
      const value = await api('');
      if (pending || sequence !== id) return;
      if (latest?.receipt?.request_id !== value.receipt?.request_id || (!latest?.latched && value.latched)) recoveryMessage = '';
      session = value.session_id || '';
      channelAvailable = true;
      render(value);
      const current = await healthRequest;
      if (pending || sequence !== id) return;
      health = current?.session_id === value.session_id ? current : null;
      render(value);
    } catch (_) {
      if (pending || sequence !== id) return;
      channelAvailable = false; health = null;
      details.open = true;
      indicator.textContent = '失联';
      status.textContent = '停止通道失联，无法确认停止！ / Stop channel offline; stop cannot be confirmed!';
      release.hidden = true;
      renderRecovery();
      // Retain a previously available stop button so the operator may retry.
    } finally { polling = false; }
  }
  poll();
  setInterval(poll, 1500);
})();
