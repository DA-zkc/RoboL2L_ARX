/* Shared Controls / Experiments entry. Countdown and drag live in Runtime,
   independent of pointer, tab focus, browser timers and calibration batches. */
(() => {
  const panels = [...document.querySelectorAll('[data-manual-positioning]')];
  const api = '/api/hardware/manual-positioning/';
  let sessionId = '', pending = false, polling = false, state = null, message = '', statusError = '';
  let returnRequest = null, returnMessage = '';
  const phases = {
    idle: '尚未开始 / Ready', armed: '正在准备 / Preparing',
    countdown: '请去持稳所选机械臂 / Go support the selected arm',
    drag: '可以手动摆位；完成后点击锁定当前位置 / Guide the arm; click Hold when finished',
    locking: '正在锁位并验证反馈，请继续持稳 / Verifying hold; keep supporting the arm',
    held: '已请求当前位置保持，请现场确认 / Hold commanded; confirm physically',
    cancelled: '倒计时已取消，未进入拖动 / Cancelled before drag',
    interrupted: '已由即停接管，请使用上方人工操作 / Stopped; use the manual takeover controls above',
    error: '操作未完成，请查看反馈 / Operation incomplete; see feedback'
  };
  const reasons = {
    experiment_busy: '实验正在执行，请先暂停并等待当前步骤结束 / Pause the experiment and wait for its current step',
    cap_session_busy: 'CaP 正在执行，请先暂停并等待 / Pause CaP and wait',
    station_faulted: '存在未解除的故障；示教锁位故障可在下方复验 / Fault pending; teaching hold faults can be rechecked below',
    station_paused: '控制台已暂停，请使用上方的停止恢复入口 / Console paused; use the recovery controls above',
    station_busy: '设备正在执行其他操作 / Station busy',
    manual_positioning_requires_owner_maintenance_update: '手动摆位更新尚未加载到硬件 owner / Hardware owner update required'
  };
  async function request(url, body) {
    const response = await fetch(url, body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-Console-Request': '1', 'X-Session-Id': sessionId},
      body: JSON.stringify(body)
    });
    const value = await response.json();
    if (!response.ok) throw Error(reasons[value.error] || value.message_zh || value.error || response.statusText);
    return value;
  }
  function render() {
    const teach = state?.teach || {}, active = !!teach.active;
    for (const panel of panels) {
      panel.dataset.positioningActive = String(active && !statusError);
      panel.dataset.positioningRecovery = String(!statusError && !!(teach.can_recheck_hold || teach.can_acknowledge));
      const select = panel.querySelector('select');
      if (active && teach.side) select.value = teach.side;
      select.disabled = pending || active;
      panel.querySelector('[data-start]').disabled = pending || !state || !!statusError || active || !!state.blocked_reason;
      const reset = state?.reset;
      panel.querySelector('[data-auto-reset]').disabled = pending || !!returnRequest || !!statusError || active ||
        (!reset?.review_preparation_token && (!!state?.blocked_reason || !reset?.available));
      const speed = panel.querySelector('[data-reset-speed]');
      speed.disabled = pending || !!returnRequest || reset?.kind === 'experiment';
      if (reset?.kind === 'experiment') speed.value = reset.speed_multiplier;
      else if (speed.dataset.resetKind === 'experiment') speed.value = '0.3';
      speed.dataset.resetKind = reset?.kind || '';
      panel.querySelector('[data-reset-state]').textContent = returnMessage || (active
        ? '请先锁定当前位置，再自动复位 / Hold before resetting'
        : reset?.review_preparation_token ? '可在复盘期间仅复位 / Reset available during review' : reasons[state?.blocked_reason] || (reset?.available
          ? reset.kind === 'experiment' ? '回到本实验起点，不续跑程序 / Return to this experiment target only'
            : '回到保存的固定初始姿态 / Return to the saved fixed pose'
          : reset?.error || '请先在实验页保存固定初始姿态 / Save a fixed pose in Experiments first'));
      const hold = panel.querySelector('[data-hold]');
      hold.disabled = pending || !active || teach.phase === 'locking';
      hold.textContent = ['armed', 'countdown'].includes(teach.phase)
        ? '取消倒计时 / Cancel countdown' : '锁定当前位置 / Hold current position';
      const side = teach.side === 'left' ? '左臂 / Left · ' : teach.side === 'right' ? '右臂 / Right · ' : '';
      const countdown = teach.phase === 'countdown' ? `${Math.ceil(teach.countdown_s || 0)} s · ` : '';
      panel.querySelector('[data-state]').textContent = side + countdown + (phases[teach.phase] || '正在读取 / Loading');
      panel.querySelector('[data-feedback]').textContent = [message, statusError, teach.error,
        !active && (reasons[state?.blocked_reason] || state?.blocked_reason)].filter(Boolean).join(' · ');
      for (const action of ['recheck-hold', 'acknowledge-parked']) {
        const button = panel.querySelector(`[data-recover="${action}"]`);
        button.hidden = !(action === 'recheck-hold' ? teach.can_recheck_hold : teach.can_acknowledge);
        button.disabled = pending || !!statusError || active || ['experiment_busy', 'cap_session_busy', 'station_paused'].includes(state?.blocked_reason);
      }
    }
  }
  async function refresh() {
    if (polling) return;
    polling = true;
    try {
      const query = returnRequest?.jobId ? '?return_job=' + encodeURIComponent(returnRequest.jobId) : '';
      state = await request(api + 'status' + query); statusError = '';
      if (typeof setExperimentGripperLock === 'function' && document.getElementById('observe-panel')?.hidden === false)
        setExperimentGripperLock(state.reset);
      if (returnRequest) {
        const reset = state.reset, job = reset?.job;
        const done = returnRequest.kind === 'fixed'
          ? job && !['accepted', 'running'].includes(job.status)
          : reset && !reset.busy;
        if (done) {
          const ok = returnRequest.kind === 'fixed'
            ? job.status === 'completed' && job.result?.result?.ok
            : reset.status === 'waiting_reset' && reset.receipt?.command_completed;
          returnMessage = ok ? '复位命令完成，请核对实物位置 / Reset completed; check the physical pose'
            : '复位未完成，请查看回执 / Reset incomplete: ' + (job?.message_zh || job?.error || reset?.status || '');
          returnRequest = null;
        }
      }
    }
    catch (error) {
      if (typeof setExperimentGripperLock === 'function' && document.getElementById('observe-panel')?.hidden === false)
        setExperimentGripperLock(null);
      statusError = '状态读取失败，请继续持稳；关闭页面不会结束拖动 / Status unavailable; keep supporting. Closing the page does not end guidance. ' + error.message;
    }
    finally { polling = false; render(); }
  }
  async function act(action, body) {
    if (pending) return;
    pending = true; message = ''; render();
    try { await request(api + action, body); }
    catch (error) { message = error.message; }
    finally { pending = false; await refresh(); render(); }
  }
  for (const panel of panels) {
    panel.innerHTML = `<div class="section-heading"><h3>摆位与复位 <small>Position & reset</small></h3></div>
      <div data-stop-recovery hidden></div>
      <div class="positioning-grid"><div class="manual-guide-controls"><h4>手动摆位 <small>Manual guidance</small></h4>
      <p>点击后 10 秒开始拖动，摆好后锁定。<small>Guide after the countdown, then hold.</small></p>
      <label>机械臂 / Arm <select><option value="left">左臂 / Left</option><option value="right">右臂 / Right</option></select></label>
      <div class="actions"><button type="button" class="primary" data-start disabled>10 秒后手动摆位 / Guide after 10 s</button>
      <button type="button" data-hold disabled>锁定当前位置 / Hold current position</button></div>
      <p data-state role="status" aria-live="polite"></p><p data-feedback role="status"></p>
      <div class="actions"><button type="button" data-recover="recheck-hold" hidden>复验当前位置锁位 / Recheck hold</button>
      <button type="button" data-recover="acknowledge-parked" hidden>确认已支撑并复查 / Review supported arms</button></div></div>
      <div class="manual-reset-controls"><h4>自动复位 <small>Auto reset</small></h4>
      <p>返回保存的臂爪状态，不开始实验。<small>Restore saved arm and gripper targets only.</small></p>
      <div class="actions"><button type="button" class="primary" data-auto-reset disabled>自动复位 / Auto reset</button></div>
      <p data-reset-state role="status" aria-live="polite"></p>
      <details class="exp-inline-options"><summary>复位速度 <small>Reset speed</small></summary><label>速度系数 / Multiplier <input data-reset-speed type="number" min="0" step="0.05" value="0.3"></label></details></div></div>
      <details class="exp-inline-options"><summary>摆位与复位说明 <small>Positioning guide</small></summary>
      <p>利用倒计时去持稳所选机械臂；无需按住按钮，没有自动结束时限。切换页面不会结束拖动，完成后点击锁定当前位置。<small>Support the selected arm during the countdown. Guidance continues until Hold, including across page changes.</small></p>
      <p>自动复位恢复保存的双臂和夹爪目标；物品仍需手动整理。速度使用输入系数 × 默认倍率，未结束实验沿用其冻结倍率。<small>Arrange props manually. Reset uses multiplier × default speed; active experiments retain their frozen setting.</small></p></details>`;
    if (panel.dataset.gripperControls) {
      const grippers = document.getElementById(panel.dataset.gripperControls);
      grippers.classList.remove('card');
      panel.querySelector('.manual-reset-controls').appendChild(grippers);
    }
    panel.querySelector('[data-auto-reset]').onclick = async () => {
      if (panel.querySelector('[data-auto-reset]').disabled || pending || returnRequest) return;
      const reset = state.reset;
      pending = true; returnMessage = '正在提交复位 / Requesting reset'; render();
      try {
        if (reset.review_preparation_token) {
          const receipt = await request('/api/hardware/experiment/review-preparation', {session_id:reset.session_id,
            token:reset.review_preparation_token, action:'return', confirmed:true});
          returnMessage = receipt.command_completed ? '复位命令完成，请核对实物位置 / Reset command completed'
            : '复位未完成，请查看回执 / Reset incomplete; check the receipt';
          return;
        }
        if (reset.kind === 'experiment') {
          await request('/api/hardware/experiment/return', {session_id:reset.session_id, confirmed:true});
          returnRequest = {kind:'experiment'};
        } else {
          const job = await request('/api/hardware/experiment/fixed-initial-return', {
            confirmed:true, request_id:'manual-reset-' + crypto.randomUUID(), profile_id:reset.profile_id,
            speed_multiplier:Number(panel.querySelector('[data-reset-speed]').value)});
          returnRequest = {kind:'fixed', jobId:job.id};
        }
        returnMessage = '正在自动复位，请留意机械臂 / Resetting; watch the arms';
      } catch (error) { returnMessage = error.message; }
      finally { pending = false; await refresh(); render(); }
    };
    panel.querySelector('[data-start]').onclick = () => act('start', {side: panel.querySelector('select').value});
    panel.querySelector('[data-hold]').onclick = () => act('hold', {});
    for (const button of panel.querySelectorAll('[data-recover]')) button.onclick = () => {
      if (!state?.teach.side) return;
      if (!confirm('请确认当前两臂已稳妥支撑。复验只针对本次示教故障，不会自动开始拖动。 / Confirm both arms are supported now. Recheck only this teaching fault; no automatic drag.')) return;
      act(button.dataset.recover, {side: state.teach.side, confirmed: true});
    };
  }
  (async () => {
    try {
      const session = await request('/api/hardware/session');
      if (session.backend !== 'arx_x5_2023_dual') return;
      sessionId = session.session_id || '';
      for (const panel of panels) panel.hidden = false;
      await refresh();
      setInterval(refresh, 500);
    } catch (error) { message = error.message; render(); }
  })();
})();
