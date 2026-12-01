'use strict';
(() => {
  // Compact fault handling, with a small global alert outside hidden tabs.
  const panel = document.createElement('section');
  panel.id = 'device-health';
  panel.hidden = true;
  panel.setAttribute('aria-label', '故障与恢复 / Faults & recovery');
  panel.innerHTML = `<details id="device-health-drawer"><summary id="device-health-compact">故障与恢复 / Faults &amp; recovery</summary><div class="health-heading"><h2 id="device-health-summary">故障与恢复 / Faults & recovery</h2><button id="device-health-dismiss" type="button" hidden>收起 / Dismiss</button></div>
    <p id="device-health-warning" role="alert"></p><ul id="device-health-devices"></ul>
    <p id="device-health-impact"></p><p id="device-health-plan"></p>
    <p id="device-health-operation"></p><p id="device-health-recovery" role="status"></p>
    <div id="device-health-confirmations" hidden>
      <label id="device-health-support-row" hidden><input id="device-health-support" type="checkbox"> 双臂已放稳并有实物支撑，允许恢复当前位置保持及必要的控制器重启 / Both arms supported; allow recovery</label>
      <label id="device-health-inspection-row" hidden><input id="device-health-inspection" type="checkbox"> 已检查双臂和夹持物，确认中断动作的实际结果，现场安全 / Interrupted motion inspected; site safe</label>
    </div>
    <div class="health-actions"><button id="device-health-cancel" type="button" hidden>取消当前等待 / Cancel operation</button><button id="device-health-recover" type="button" disabled>恢复设备 / Recover devices</button></div>
    <details id="device-health-details"><summary>原始故障记录 / Error details</summary><pre id="device-health-raw"></pre></details>
    <small>恢复不会自动松爪、复位或续跑。完成后由你选择下一步。 / Recovery does not open grippers, reset or resume the experiment.</small></details>`;
  const host = document.getElementById('exp-device-health');
  if (host) host.append(panel); else (document.querySelector('#software-stop-viewport main') || document.body).prepend(panel);
  const el = id => document.getElementById('device-health-' + id);
  const alert = document.createElement('a');
  alert.id = 'device-health-alert'; alert.href = '#device-health'; alert.hidden = true;
  alert.setAttribute('role', 'alert'); document.body.append(alert);
  function focusPanel(event) {
    event?.preventDefault();
    if (host) document.querySelector('[data-panel="experiment-panel"]')?.click();
    el('drawer').open = true;
    panel.scrollIntoView({block:'nearest', behavior:'smooth'});
  }
  alert.addEventListener('click', focusPanel);
  document.querySelectorAll('[data-device-fault-link]').forEach(link => link.addEventListener('click', focusPanel));
  const names = {left:'左臂 / Left arm', right:'右臂 / Right arm', global:'全局相机 / Global camera', left_wrist:'左腕相机 / Left wrist camera', right_wrist:'右腕相机 / Right wrist camera'};
  const label = name => names[name] || name;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const errors = {
    inspect_interrupted_motion_result:'请先检查中断动作的实际结果 / Inspect the interrupted motion first',
    confirm_both_arms_physically_supported:'请先可靠支撑双臂 / Support both arms first',
    fixed_can_recovery_service_not_installed:'CAN 恢复服务未安装，控制器未停止。需要先完成 CAN 维护服务安装 / CAN recovery service is not installed; controllers were not stopped',
    cancel_active_operation_before_recovery:'当前任务仍在运行，请先取消并等待退出 / Cancel the active operation and wait for it to exit',
    native_health_unavailable_inspect_owner_before_recovery:'无法确认控制器状态，请检查控制器连接 / Controller status unavailable; check its connection',
    camera_frame_timeout:'相机等待新画面超时 / Camera frame timeout', camera_capture_failed:'相机采集失败 / Camera capture failed', camera_disconnected:'相机已断开 / Camera disconnected',
    station_busy:'设备正在处理操作，请等待完成 / Device busy; wait for completion',
    recovery_process_restarted_no_replay:'恢复服务已重启，先前恢复未自动继续 / Recovery service restarted; recovery was not replayed',
    restore_current_hold_outcome_unknown_no_retry:'当前位置保持的执行结果未确认，需检查实物和原始故障后再恢复 / Hold outcome unconfirmed; inspect the arms and error details',
    current_position_hold_not_accepted:'控制器未确认位置保持，请查看各臂回执 / Position hold not accepted; inspect per-arm receipts'
  };
  const errorText = error => {
    if (!error) return '';
    if (typeof error !== 'string') return error.message_zh || errorText(error.message) || JSON.stringify(error);
    const code = error.replace(/^(safety_interlock|controller_failed):\s*/, '');
    for (const side of ['left','right']) {
      if (code === 'current_pose_outside_native_limits_'+side) return `${label(side)}：关节读数在 SDK 边界外，旧版恢复检查拒绝了请求，未派发保持；需要更新恢复代码 / Old recovery boundary check rejected the request before dispatch`;
      if (code === 'native_fault_retained_'+side) return `${label(side)}：原生故障未解除，未派发保持 / Native fault retained; hold not dispatched`;
      if (['invalid_joint_feedback_','invalid_gripper_feedback_'].some(prefix => code === prefix+side)) return `${label(side)}：设备读数无效，未派发保持 / Invalid feedback; hold not dispatched`;
    }
    return errors[code] || error;
  };
  let epoch = 0;
  let session = '', latest = null, feedback = null, faultKey = '', busy = false, polling = false;
  let pending = null, completion = '', dismissed = false, coordinatorAvailable = null, recoveryFailure = null;
  const storageKey = 'robol2l-device-recovery-v2';
  try { pending = JSON.parse(sessionStorage.getItem(storageKey) || 'null'); } catch (_) {}
  function persist() { try { if (pending) sessionStorage.setItem(storageKey,JSON.stringify(pending)); else sessionStorage.removeItem(storageKey); } catch (_) {} }
  async function api(path, body) {
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 5000);
    try {
      const response = await fetch('/api/hardware/' + path, {signal:controller.signal, cache:'no-store',
        ...(body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json','X-Console-Request':'1','X-Session-Id':session}, body:JSON.stringify(body)})});
      const value = await response.json();
      if (!response.ok) throw Object.assign(Error(errorText(value.error) || response.status), {status:response.status});
      return value;
    } finally { clearTimeout(timer); }
  }
  function conditions(value) {
    const robot = value.robot || {}, arms = Object.entries(robot.arms || {});
    const unknown = !!(robot.stale || !arms.length || arms.some(([,a])=>a.stale));
    const canDown = Object.values(robot.can || {}).some(c => !c.up);
    const native = !!robot.native_fault || canDown;
    const unavailable = arms.some(([,a])=>a.available === false);
    return {unknown, native, coordinator:native || !!robot.client_lost,
      support:native || arms.some(([,a])=>!a.holding),
      inspection:!!value.recovery_requires_inspection,
      taskBusy:!!(value.busy || value.task_busy),
      blocked:unknown || (unavailable && !native && !robot.client_lost)};
  }
  function describe(value) {
    const robot = value.robot || {}, c = conditions(value), issues = [];
    if (c.unknown || robot.client_lost) issues.push('设备连接异常，暂时无法确认机械臂状态 / Robot connection or status unavailable');
    for (const [side,a] of Object.entries(robot.arms || {})) {
      if (a.fault || a.offline?.length) issues.push(`${label(side)}：${errorText(a.fault) || '电机离线 / Motor offline'} ${a.offline?.join(', ') || ''}`);
      else if (!a.holding) issues.push(`${label(side)}：未处于位置保持模式（${a.mode || 'unknown'}） / Position holding is not active`);
    }
    for (const [side,c] of Object.entries(robot.can || {})) if (!c.up) issues.push(`${label(side)}：CAN 连接不可用 / CAN link unavailable`);
    for (const [name,camera] of Object.entries(value.cameras || {})) if (!camera.available) issues.push(`${label(name)}：${errorText(camera.error) || '画面不可用 / Image unavailable'}`);
    for (const a of robot.thermal_alerts || []) issues.push(`${label(a.arm)} ${a.motor}：${a.temperature}°C，${a.level==='critical'?'高温强提醒':'温度预警'}；请检查支撑与卸载 / High temperature; inspect support and load`);
    if (value.faulted && !c.native) {
      const perArm = feedback?.diagnostics?.per_arm || {};
      const failed = Object.entries(perArm).filter(([,a]) => a.native_reference?.reference_error);
      if (failed.length) for (const [side,a] of failed) {
        const error = a.native_reference.reference_error;
        issues.push(`${label(side)}：${/ruckig/i.test(JSON.stringify(error)) ? '运动轨迹计算失败（Ruckig），已锁定后续运动 / Trajectory calculation failed; motion locked' : '执行反馈异常，已锁定后续运动 / Execution feedback failed; motion locked'}`);
      } else issues.push('上次动作失败或结果未确认，运动已锁定 / Previous motion failed or its outcome is unverified; motion locked');
    }
    if (value.data_fault) issues.push('设备读取失败 / Device read failed：'+errorText(value.data_fault.error));
    const hasProblem = issues.length > 0 || value.faulted;
    const actionable = c.unknown || c.coordinator || c.support || !!value.faulted || !!value.data_fault || Object.values(value.cameras || {}).some(camera=>!camera.available);
    // Active operation is offered only as an optional cancellation entry, not a live monitor.
    return {issues, hasProblem, actionable, ...c};
  }
  function render(value) {
    latest = value; session = value.session_id || '';
    const d = describe(value);
    const key = JSON.stringify([session,d.issues,d.inspection,d.support,d.coordinator, value.faulted ? feedback : null]);
    if (key !== faultKey) { el('support').checked = el('inspection').checked = false; faultKey = key; dismissed = false; }
    panel.hidden = !(d.hasProblem || pending || (completion && !dismissed));
    panel.dataset.alert = String(d.hasProblem); panel.dataset.critical = String(!!value.faulted || d.native || d.unknown);
    el('compact').textContent = pending ? '正在恢复 / Recovering' : d.hasProblem ? '故障原因与恢复 / Review fault & recover' : '恢复结果 / Recovery result';
    el('summary').textContent = pending ? '正在恢复 / Recovering' : d.hasProblem ? '需要处理：故障与恢复 / Action needed: faults & recovery' : '设备恢复完成 / Recovery complete';
    el('warning').textContent = d.hasProblem ? '请先处理以下问题，再进行下一步操作。 / Resolve these issues before the next operation.' : '';
    el('devices').innerHTML = d.issues.map(text=>`<li>${esc(text)}</li>`).join('');
    el('impact').textContent = value.faulted ? '受影响：左右松爪、机械臂动作及复位。设备故障锁定解除后才能操作。 / Affected: both grippers, arm motion and reset.' : '';
    el('plan').textContent = !d.hasProblem ? '' : !d.actionable ? '请检查实物支撑并卸载、降温。清除软件锁定不能消除高温。 / Support, unload and allow cooling; clearing a software lock does not remove heat.' : d.blocked ? '先检查连接，收到新状态后才能恢复。 / Check the connection; recovery requires fresh status.' : d.coordinator ?
      '恢复方式：检查控制器与 CAN；必要时重启控制器，再恢复当前实测位置保持。 / Check controllers and CAN; restart if needed, then hold the measured position.' : d.support ?
      '恢复方式：重新读取设备，并恢复当前实测关节与夹爪位置保持。 / Read devices and hold the current measured arm and gripper positions.' :
      '恢复方式：重新读取设备与相机；通过检查后解除软件故障锁定。 / Recheck devices and cameras, then clear the software fault lock.';
    el('operation').textContent = d.taskBusy && d.hasProblem ? '当前操作尚未退出，请先取消等待。 / An operation is still active; cancel it and wait for it to exit.' : '';
    el('recovery').textContent = completion;
    el('confirmations').hidden = !d.hasProblem || !!pending || !(d.inspection || d.support);
    el('support-row').hidden = !d.support; el('inspection-row').hidden = !d.inspection;
    el('recover').hidden = !d.actionable && !pending;
    el('recover').disabled = busy || !!pending || d.taskBusy || d.blocked || (d.coordinator && coordinatorAvailable === false);
    el('recover').textContent = d.inspection || d.support ? '确认并恢复 / Confirm & recover' : '重新检查并恢复 / Recheck & recover';
    el('cancel').hidden = !d.taskBusy || !d.hasProblem; el('cancel').disabled = busy || !!pending;
    el('dismiss').hidden = d.hasProblem || !!pending || !completion;
    el('raw').textContent = JSON.stringify({recovery_failure:recoveryFailure || undefined,
      failure:value.faulted ? feedback : undefined, read_error:value.data_fault || undefined,
      devices:d.hasProblem ? {robot:value.robot,cameras:value.cameras} : undefined},null,2);
    alert.hidden = !d.hasProblem;
    alert.textContent = (d.issues[0] || '设备故障 / Device fault') + ' · 查看原因并恢复 / Review & recover';
    document.querySelectorAll('[data-device-fault-hint]').forEach(hint => { hint.hidden = !value.faulted; });
    if (d.coordinator && coordinatorAvailable === false) el('recovery').textContent = '控制器维护入口尚未加载；当前未执行恢复。请更新恢复服务后重试。 / Controller recovery service unavailable; no recovery was dispatched.';
  }
  function finish(message) { pending = null; persist(); completion = message; dismissed = false; }
  async function checkPending() {
    if (!pending) return;
    if (pending.kind === 'local') {
      if (pending.session !== session) { finish('恢复期间会话已变化，旧请求未重发，请检查当前故障。 / Session changed; the old request was not replayed.'); return; }
      const state = await api('state'), job = state.jobs?.[pending.id];
      if (!job) { completion = '恢复请求尚未找到回执，正在核对；不会重复提交。 / Awaiting recovery receipt; request will not be replayed.'; return; }
      if (job.status === 'completed') finish('恢复完成。可由你松爪或选择下一步；实验未自动继续。 / Recovery complete. Choose the next action; experiment not resumed.');
      else if (!['accepted','running'].includes(job.status)) {
        recoveryFailure = job;
        const cause = job.error_details?.details?.reason || job.error_details?.reason;
        const messages = [errorText(job.error || job.result?.error || job.status), errorText(cause)].filter(Boolean);
        finish('恢复未完成 / Recovery failed：'+[...new Set(messages)].join(' · '));
      }
      else completion = '正在检查设备并等待恢复回执… / Checking devices; awaiting receipt…';
    } else {
      const result = await api('recovery');
      if (result.request_id !== pending.id) { completion = '正在核对恢复请求；不会自动重复提交。 / Reconciling recovery request; no automatic replay.'; return; }
      if (result.status === 'completed') finish('恢复完成。请检查现场，再选择下一步；实验未自动继续。 / Recovery complete; inspect the site before choosing the next action.');
      else if (['failed','interrupted','needs_support','needs_inspection'].includes(result.status)) finish('恢复未完成 / Recovery incomplete：'+errorText(result.error || result.step));
      else completion = '正在恢复设备，请等待… / Recovering devices; please wait…';
    }
  }
  async function recover() {
    if (busy || pending || !latest || el('recover').disabled) return;
    const oldKey = faultKey, inspection = el('inspection').checked, support = el('support').checked;
    const before = conditions(latest);
    if ((before.inspection && !inspection) || (before.support && !support)) { completion = '请先勾选上方现场确认，然后恢复。 / Complete the site confirmation above first.'; render(latest); return; }
    busy = true; epoch++; render(latest);
    try {
      const fresh = await api('health');
      if (fresh.faulted) feedback = (await api('state')).last_execution;
      render(fresh);
      const d = describe(fresh);
      if (faultKey !== oldKey || d.taskBusy || d.blocked || !d.hasProblem) { completion = '设备状态已变化，请查看最新提示后操作。 / Device state changed; review the latest message.'; return; }
      pending = {kind:d.coordinator?'coordinator':'local', id:crypto.randomUUID(), session, started:Date.now()}; persist();
      completion = '恢复请求已提交，等待回执… / Recovery requested; awaiting receipt…';
      const body = {request_id:pending.id, hardware_supported:support, inspection_confirmed:inspection};
      if (!d.coordinator) body.restore_hold = d.support;
      await api(d.coordinator ? 'recovery' : 'recovery/devices', body);
      el('support').checked = el('inspection').checked = false;
    } catch(error) {
      // A lost response is not a failed action. Reconcile the same request, never retry it.
      if (error.status && error.status < 500) finish('恢复被拒绝 / Recovery rejected：'+error.message);
      else completion = '恢复响应尚未确认，正在查询原请求；不会重复执行。 / Response unconfirmed; checking the original request without replay.';
    } finally { busy = false; render(latest); await poll(); }
  }
  el('recover').addEventListener('click', recover);
  el('dismiss').addEventListener('click', () => { dismissed = true; render(latest); });
  el('cancel').addEventListener('click', async () => {
    if (busy || pending) return;
    busy = true; epoch++;
    try { await api('cancel', {}); completion = '已请求取消，请等待当前操作退出。 / Cancellation requested; wait for the operation to exit.'; }
    catch(error) { completion = '取消结果未确认 / Cancellation unconfirmed：'+error.message; }
    finally { busy = false; await poll(); }
  });
  async function poll() {
    if (polling || busy) return;
    polling = true; const generation = epoch;
    try {
      let value = await api('health');
      if (generation !== epoch) return;
      // The normal screen stays quiet. Fetch detailed receipts only for a fault/recovery.
      if (value.faulted) {
        try {
          const snapshot = await api('state'); if (generation !== epoch) return;
          feedback = snapshot.last_execution;
          recoveryFailure = Object.values(snapshot.jobs || {}).reverse().find(job => job.operation === 'device_recovery' && ['failed','outcome_unknown'].includes(job.status)) || recoveryFailure;
        } catch (_) { if (generation !== epoch) return; feedback = null; }
      } else { feedback = null; recoveryFailure = null; }
      session = value.session_id || '';
      if (pending) { await checkPending(); value = await api('health'); }
      if (conditions(value).coordinator && !pending) {
        try { await api('recovery'); coordinatorAvailable = true; }
        catch(error) { coordinatorAvailable = error.status === 404 ? false : null; }
      }
      if (generation !== epoch) return;
      render(value);
    } catch(error) {
      if (generation !== epoch) return;
      panel.hidden = false; panel.dataset.alert = 'true'; panel.dataset.critical = 'true';
      el('summary').textContent = '设备连接中断 / Device connection lost';
      el('warning').textContent = '未收到新的设备状态，无法确认当前是否正常。 / No fresh device status; current condition is unknown.';
      el('recovery').textContent = pending ? '正在核对原恢复请求；不会重复执行。 / Checking the original recovery request; no replay.' : error.message;
      el('recover').disabled = true; el('confirmations').hidden = true;
      alert.hidden = false; alert.textContent = '设备连接中断，状态未知 · 查看详情 / Device offline; review details';
    } finally { polling = false; }
  }
  poll(); setInterval(poll, 1500);
})();
