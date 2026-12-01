'use strict';
(() => {
  const panel = document.createElement('section');
  panel.id = 'device-health';
  panel.setAttribute('aria-label', '设备监控与恢复 / Device health and recovery');
  panel.innerHTML = `<details id="device-health-details"><summary><strong>设备监控 / Device health</strong> <span id="device-health-summary" role="status">正在读取</span></summary>
    <div class="health-content"><p id="device-health-warning" role="alert"></p><div id="device-health-devices"></div>
    <p id="device-health-operation"></p><p id="device-health-recovery" role="status"></p>
    <div class="health-actions"><button id="device-health-cancel" type="button">取消当前等待 / Cancel operation</button><button id="device-health-recover" type="button" disabled>检查并恢复 / Check and recover</button></div>
    <div id="device-health-confirmations" hidden><label id="device-health-support-row" hidden><input id="device-health-support" type="checkbox"> 双臂已放稳并有实物支撑，允许恢复当前位置保持及必要的控制器重启 / Both arms supported; allow recovery</label>
    <label id="device-health-inspection-row" hidden><input id="device-health-inspection" type="checkbox"> 已检查中断动作的实际结果 / Interrupted motion inspected</label>
    <button id="device-health-confirm" type="button">确认并恢复 / Confirm recovery</button></div>
    <small>恢复保留实验记录，不自动复位、不续跑。温度为 SDK 原始读数；预警采用本次故障前读数推定的现场经验值，不是厂家保护或安全重启温度。自动停靠路线尚未确认。 / Empirical early warnings are not manufacturer limits. Automatic parking is not configured.</small></div></details><a id="device-health-alert" href="#device-health" role="alert" hidden></a>`;
  document.body.prepend(panel);
  const el = id => document.getElementById('device-health-' + id);
  let session = '', latest = null, recovery = {status:'idle'}, busy = false, polling = false, epoch = 0;
  let supportRequired = false, inspectionRequired = false, criticalUnconfirmed = false;
  const names = {left:'左臂', right:'右臂', global:'全局相机', left_wrist:'左腕相机', right_wrist:'右腕相机'};
  const steps = {checking:'正在检查设备', preserving_interruption:'保存中断记录', restarting_controllers:'正在重启双臂控制器',
    reconnecting_console:'正在重连控制台', stopping_supported_controllers:'正在关闭已支撑的控制器', restoring_can:'正在恢复 CAN 连接', can_restored:'CAN 连接已恢复',
    waiting_for_startup:'等待启动读取', restoring_devices:'恢复设备并验证新数据', ready:'恢复完成，可由你重新运行',
    support_required:'需要确认双臂有实物支撑', inspection_required:'需要检查中断动作', failed:'恢复未完成'};
  const errors = {inspect_interrupted_motion_result:'请检查中断动作的实际结果', confirm_both_arms_physically_supported:'请先可靠支撑双臂',
    fixed_can_recovery_service_not_installed:'CAN 恢复服务尚未安装，本次没有停止控制器',
    cancel_active_operation_before_recovery:'请先取消当前任务，等待退出后再恢复',
    native_health_unavailable_inspect_owner_before_recovery:'控制器健康数据不可用；请检查控制器连接',
    camera_frame_timeout:'相机超时，未取得新画面', camera_capture_failed:'相机采集失败', camera_disconnected:'相机已断开'};
  const errorText = error => !error ? '' : typeof error === 'string' ? (errors[error] || error) : error.message_zh || errors[error.message] || error.message || JSON.stringify(error);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num = value => Number.isFinite(value) ? value.toFixed(1) : '—';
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
  function render(value) {
    latest = value; session = value.session_id || '';
    const robot = value.robot || {}, arms = Object.entries(robot.arms || {}), cameras = Object.entries(value.cameras || {});
    const unknown = robot.stale || robot.client_lost || !arms.length, fault = robot.native_fault;
    const unheld = arms.filter(([,a]) => !a.holding), missing = cameras.filter(([,c]) => !c.available);
    const warming = arms.some(([,a]) => Object.values(a.motors || {}).some(m => m.temperature_change_60s > 0));
    const alerts = robot.thermal_alerts || [], critical = alerts.some(a=>a.level === 'critical');
    const warning = unknown ? '机械臂状态未知，旧数据不能确认设备正常 / Robot health unavailable' : fault ? '原生故障：可能已经失去位置保持，请检查实物支撑 / Native fault; holding may be lost' :
      unheld.length ? '机械臂未处于位置保持模式，请检查实物支撑 / Position holding is not active' : !value.busy ? '任务空闲，机械臂仍在通电保持；请留意温度和持续承重 / Idle, motors still holding' : '';
    el('warning').textContent = (alerts.length ? alerts.map(a=>`${names[a.arm] || a.arm} ${a.motor} ${num(a.temperature)}°C`).join('；')+
      (critical ? '：过热强提醒，请尽快可靠支撑并卸载；悬空暂停不能降温。 / High temperature; support and unload. ' : '：温度预警，请准备支撑和卸载。 / Temperature warning. ') : '') +
      warning + (warming ? '；近一分钟温度上升，请关注持续承重 / Temperature rising over the last minute' : '');
    el('summary').textContent = unknown ? '状态失联' : fault ? '机械臂故障' : critical ? '高温强提醒' : alerts.length ? '温度预警' : missing.length ? missing.map(([n])=>names[n] || n).join('、')+'不可用' : unheld.length ? '未保持位置' : '数据正常';
    if (!unknown) criticalUnconfirmed = critical || !!fault;
    el('alert').hidden = !criticalUnconfirmed;
    el('alert').textContent = unknown ? '监控失联，上次高温或原生故障尚未确认解除。请检查实物支撑。' : fault ? '机械臂原生故障：请确认实物支撑。点击查看详情。' :
      alerts.filter(a=>a.level==='critical').map(a=>`${names[a.arm] || a.arm} ${a.motor} ${num(a.temperature)}°C`).join('；')+'：请尽快支撑并卸载。';
    el('summary').textContent += arms.map(([side,a]) => {
      const values=Object.values(a.motors || {}).map(m=>m.temperature).filter(Number.isFinite);
      return values.length ? ` · ${names[side] || side}最高 ${num(Math.max(...values))}°C` : '';
    }).join('') + (warming ? ' · 温度上升' : '');
    panel.dataset.alert = String(!!(unknown || fault || missing.length || unheld.length || warming || alerts.length));
    panel.dataset.critical = String(critical || !!fault);
    if (unknown || fault || missing.length || unheld.length || warming || alerts.length || value.data_fault) el('details').open = true;
    const rows = arms.map(([side,a]) => {
      const motors = Object.entries(a.motors || {}).map(([name,m]) => `${esc(name)}: ${num(m.temperature)}°C / 转子 ${num(m.temp_rotor)}°C / ${num(m.current_A)}A / Δ60s ${num(m.temperature_change_60s)}°C${m.error ? ' · '+esc(m.error_name || m.error) : ''}`).join('<br>');
      return `<div><strong>${esc(names[side] || side)} · ${esc(a.stale ? '状态过期' : a.mode || a.state)} · ${a.holding ? '保持指令模式（实物未验证）' : '未确认保持'}</strong><p>${esc(a.fault || a.error || '')}</p><details><summary>关节温度 / Temperature</summary>${motors || '遥测不可用'}</details></div>`;
    });
    for (const [name,c] of cameras) rows.push(`<div><strong>${esc(names[name] || name)} · ${c.available ? '新画面' : esc(c.phase)}</strong><p>帧龄 ${num(c.frame_age_s)}s · ${esc(errorText(c.error))}</p></div>`);
    for (const [side,c] of Object.entries(robot.can || {})) rows.push(`<div><strong>${esc(names[side] || side)} CAN · ${c.up ? '链路已启用' : '链路不可用'}</strong><p>${esc(c.interface)}</p></div>`);
    el('devices').innerHTML = rows.join('');
    const op = value.active_operation;
    el('operation').textContent = op ? `当前：${op.name} · ${names[op.device] || op.device || op.phase} · 已等待 ${num(Date.now()/1000-op.started_s)}s` : value.data_fault ? '最近读取失败：'+errorText(value.data_fault.error) : '当前没有设备读取等待';
    el('cancel').disabled = busy || !(value.busy || value.task_busy || op);
    el('recover').disabled = busy || value.busy || value.task_busy || unknown || recovery.status === 'running';
  }
  function renderRecovery(value) {
    recovery = value;
    el('recovery').textContent = value.status === 'idle' ? '' : `${steps[value.step] || value.status}${value.error ? '：'+errorText(value.error) : ''}`;
    supportRequired = !!value.requires_support;
    inspectionRequired = !!value.requires_inspection;
    const confirm = ['needs_support','needs_inspection'].includes(value.status);
    el('confirmations').hidden = !confirm;
    el('support-row').hidden = !supportRequired;
    el('inspection-row').hidden = !inspectionRequired;
    if (confirm || value.status === 'failed') el('details').open = true;
  }
  async function recover(confirmed = false) {
    if (busy) return;
    if (confirmed && ((supportRequired && !el('support').checked) || (inspectionRequired && !el('inspection').checked))) {
      el('recovery').textContent = '请完成上述现场确认'; return;
    }
    busy = true; epoch++;
    el('recover').disabled = el('confirm').disabled = true;
    try {
      renderRecovery(await api('recovery', {request_id:crypto.randomUUID(),
        hardware_supported:confirmed && el('support').checked,
        inspection_confirmed:confirmed && el('inspection').checked}));
      el('support').checked = el('inspection').checked = false;
    } catch(error) { el('recovery').textContent = '恢复请求未确认，正在核对后台记录：'+error.message; }
    finally { busy = false; el('confirm').disabled = false; poll(); }
  }
  el('recover').addEventListener('click', () => recover());
  el('confirm').addEventListener('click', () => recover(true));
  el('cancel').addEventListener('click', async () => {
    busy = true; epoch++; el('cancel').disabled = true;
    try { await api('cancel', {}); el('operation').textContent = '已请求取消，正在等待本次调用退出；不会续跑'; }
    catch(error) { el('operation').textContent = '取消未确认：'+error.message; }
    finally { busy = false; poll(); }
  });
  async function poll() {
    if (polling || busy) return;
    polling = true; const generation = epoch;
    try {
      const value = await api('health');
      if (generation !== epoch) return;
      render(value);
      try { const result = await api('recovery'); if (generation === epoch) { renderRecovery(result); render(value); } }
      catch(error) { el('recovery').textContent = error.status === 404 ? '恢复服务更新待加载' : '恢复服务连接不可用：'+error.message; }
    } catch(error) {
      if (generation !== epoch) return;
      el('summary').textContent = error.status === 404 ? '监控更新待加载，当前实验仍由原服务执行' :
        recovery.status === 'running' ? '恢复中，等待服务重新连接' : '监控连接中断，状态未知';
      panel.dataset.alert = 'true'; el('details').open = true; el('recover').disabled = true;
      if (criticalUnconfirmed) el('alert').textContent = '监控失联，上次高温或原生故障尚未确认解除。请检查实物支撑。';
    } finally { polling = false; }
  }
  poll(); setInterval(poll, 1500);
})();
