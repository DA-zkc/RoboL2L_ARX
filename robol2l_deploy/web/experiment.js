'use strict';
// Dedicated manual replay view. It never submits a replay while loading/polling.
function directReplayBlocked(snapshot, sid, version) {
  if (!snapshot) return '正在读取设备与实验状态';
  const {hardware, experiment, positioning, record} = snapshot;
  const c = hardware.capabilities || {}, health = hardware.health || {};
  if (!hardware.session_id) return '控制台会话未就绪，请刷新';
  if (!experiment.version_replay_supported) return '当前后台不支持重跑';
  if (experiment.busy || experiment.active_replay || c.busy) return '已有任务正在执行，请等待结束';
  if (c.software_stop?.latched) return '软件即停已锁定，请通过停止面板解除';
  if (c.faulted || health.recovery_requires_inspection || health.data_fault) return '请先完成设备检查与恢复';
  if (c.paused) return '控制台已暂停，请先恢复操作';
  if (positioning.teach?.active || positioning.teach?.phase !== 'idle') return '请先结束手动摆位';
  if (experiment.session_id !== sid && !['idle','completed','exhausted','stopped'].includes(experiment.status)) return '请先结束当前实验，再重跑历史版本';
  if (record.session_id !== sid) return '实验记录不匹配';
  const entry = (record.versions || []).find(v => v.version === version);
  if (!entry || entry.status !== 'finished') return '所选版本尚无完整可重跑代码';
  return '';
}
(() => {
  const params = new URLSearchParams(window.location.search);
  if (params.get('manual_replay') !== '1') return;
  const sid = params.get('record'), version = params.get('version');
  if (!/^[a-f0-9]{32}$/.test(sid || '') || !/^v\d+$/.test(version || '')) return;
  document.body.classList.add('direct-replay-view');
  const style = document.createElement('style');
  style.textContent = '.direct-replay-view #navigation,.direct-replay-view main>.page-panel,.direct-replay-view .result-dock{display:none!important}#direct-replay-panel{max-width:960px;margin:20px auto;padding:28px}#direct-replay-run{font-size:22px;padding:18px 30px}#direct-replay-state{white-space:pre-wrap}';
  document.head.append(style);
  const panel = document.createElement('article');
  panel.id = 'direct-replay-panel'; panel.className = 'card';
  panel.innerHTML = '<h1>手动重跑 / Manual replay</h1><h2 id="direct-replay-goal"></h2><p id="direct-replay-version"></p><p>点击后先复位双臂和夹爪，再执行所选版本原代码一次。请先摆好篮子或道具。</p><p id="direct-replay-state" role="status">正在读取状态</p><div class="actions"><button id="direct-replay-run" class="primary" disabled>复位并重跑</button><button id="direct-replay-refresh">刷新状态</button></div><label><input id="direct-replay-video" type="checkbox"> global 彩色 / Color</label> <label><input id="direct-replay-depth" type="checkbox">global 深度 / Depth</label><p id="direct-replay-result" role="status"></p><a id="direct-replay-full">查看完整实验记录</a>';
  document.querySelector('main').prepend(panel);
  const node = id => document.getElementById('direct-replay-' + id);
  node('version').textContent = '所选版本：' + version;
  node('run').textContent = '复位并重跑 ' + version;
  node('full').href = '/hardware?record=' + sid + '&version=' + version + '#experiment-panel';
  let snapshot = null, refreshing = false, sending = false, uncertain = false;
  async function get(path) {
    const response = await fetch('/api/hardware/' + path, {cache:'no-store'});
    const data = await response.json();
    if (!response.ok) throw Error(data.error?.message || data.error || String(response.status));
    return data;
  }
  function render() {
    const reason = directReplayBlocked(snapshot, sid, version);
    node('run').disabled = sending || refreshing || uncertain || !!reason;
    node('state').textContent = uncertain ? '请求响应未确认。请查看完整记录，勿重复提交。' : sending ? '请求处理中，请勿重复点击' : reason || '已就绪，可以点击重跑。';
    if (snapshot) {
      node('goal').textContent = snapshot.record.goal || '';
      const last = (snapshot.record.replays || []).filter(r => r.version === version).at(-1);
      if (last && !sending) node('result').textContent = '最近一次重跑：' + last.status + (typeof last.feedback?.result === 'string' ? ' · ' + last.feedback.result : '');
    }
  }
  async function read() {
    const [hardware, experiment, positioning, archived] = await Promise.all([
      get('state'), get('experiment/state'), get('manual-positioning/status'), get('experiment/record?id=' + sid)
    ]);
    return {hardware, experiment, positioning, record: experiment.session_id === sid ? experiment : archived};
  }
  async function refresh() {
    if (refreshing || sending) return;
    refreshing = true;
    try { snapshot = await read(); }
    catch (error) { snapshot = null; node('result').textContent = '读取失败：' + error.message; }
    finally { refreshing = false; render(); }
  }
  node('run').onclick = async () => {
    if (node('run').disabled || sending) return;
    sending = true; render();
    let submitted = false;
    try {
      snapshot = await read();
      const reason = directReplayBlocked(snapshot, sid, version);
      if (reason) { node('result').textContent = reason; return; }
      const body = {session_id:sid, version, confirmed:true, expected_attempt:snapshot.record.attempts,
        expected_replays:(snapshot.record.replays || []).length, record_global:node('video').checked, ...(node('depth').checked ? {record_global_depth:true} : {})};
      submitted = true;
      const response = await fetch('/api/hardware/experiment/replay', {method:'POST',
        headers:{'Content-Type':'application/json','X-Console-Request':'1','X-Session-Id':snapshot.hardware.session_id}, body:JSON.stringify(body)});
      const result = await response.json();
      submitted = false;
      if (!response.ok) throw Error(result.error?.message || result.error || String(response.status));
      node('result').textContent = '重跑已接受：' + result.replay_id;
    } catch (error) {
      uncertain = submitted;
      node('result').textContent = error.message;
    } finally { sending = false; await refresh(); }
  };
  node('refresh').onclick = refresh;
  refresh();
  setInterval(refresh, 2500);
})();

/* Single-task physical experiment console.
 *
 * The flow diagram is the panel's instrument: it draws the approved experiment
 * graph once and then only toggles classes, so polling never relayouts. The
 * human gate in this graph is physical reset only - the operator confirms that
 * the scene and device are safe, and the agent then writes that version against
 * the fresh observation. There is no human code gate. */
(() => {
  const R = window.capRender;
  if (new URLSearchParams(window.location.search).get('manual_replay') === '1') return;
  const el = R.el, fold = R.fold, errorText_ = R.errorText, feedbackBody = R.feedbackBody;
  const NS = 'http://www.w3.org/2000/svg';
  let experiment = {status: 'idle', attempts: 0}, settings = null;
  let refreshing = false, draft = null, jumpTo = null;
  let replaySubmitting = false, replayStateReady = false;
  let apiTestBusy = false;
  let showingActiveResetSpeed = false;
  let resetOnlySubmitting = false, resetOnlyRequest = null, resetOnlyFeedback = '';
  const replayVideoChoices = new Map();

  /* ---------------------------------------------------------------- flow graph */
  /* Prologue runs once; the cycle repeats for every version v00..v07. */
  const PROLOGUE = ['START', 'SETUP', 'CLICK', 'RETURN', 'SNAP'];
  const CYCLE = ['RESET', 'CONFIRM', 'RETURN', 'OBSERVE', 'PLAN', 'CODE', 'GATE',
                 'RUN', 'RESULT', 'POST', 'SUCCESS', 'BUDGET', 'NEXT'];
  const NODES = {
    START:   {cx: 46, cy: 33, w: 72, h: 30, shape: 'pill', kind: 'terminal', one: '开始 / Start'},
    SETUP:   {x: 100, y: 14, w: 146, h: 38, kind: 'human', zh: '布置初始场景与任务', en: 'Prepare scene & task'},
    CLICK:   {x: 262, y: 14, w: 146, h: 38, kind: 'human', zh: '点击「开始实验」', en: 'Start the experiment'},
    RETURN:  {x: 424, y: 14, w: 172, h: 38, kind: 'machine', zh: '回到固定初始姿态', en: 'Return to fixed pose'},
    SNAP:    {x: 415, y: 85, w: 185, h: 42, kind: 'machine', zh: '回位后记录实验初态', en: 'Capture after return'},
    RESET:   {x: 132, y: 104, w: 196, h: 42, kind: 'human', zh: '复位准备', en: 'Reset readiness'},
    CONFIRM: {cx: 230, cy: 196, w: 168, h: 58, shape: 'diamond', kind: 'human', zh: '允许自动复位？', en: 'Return authorized?'},
    WAIT:    {x: 415, y: 175, w: 170, h: 42, kind: 'human', zh: '等待人工处理，不派发', en: 'Waiting — no dispatch'},
    OBSERVE: {x: 132, y: 248, w: 196, h: 42, kind: 'machine', zh: '读取当前场景新观测', en: 'Read fresh observation'},
    PLAN:    {x: 132, y: 316, w: 196, h: 42, kind: 'machine', zh: 'Agent 分析任务与反馈', en: 'Agent analyses feedback'},
    CODE:    {x: 132, y: 384, w: 196, h: 42, kind: 'machine', zh: 'PRE-A → 写程序 → PRE-B', en: 'Write this version'},
    REPAIR:  {kind: 'machine', zh: '未运动，同版改码，不扣额度', en: 'No motion: repair same version'},
    GATE:    {cx: 230, cy: 478, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '机器检查通过？', en: 'Machine check passed?'},
    RUN:     {x: 132, y: 530, w: 196, h: 42, kind: 'machine', zh: 'Runtime 授权并执行', en: 'Authorize & execute'},
    RESULT:  {x: 132, y: 598, w: 196, h: 42, kind: 'machine', zh: '保存结果·轨迹·图像', en: 'Save results & evidence'},
    POST:    {x: 132, y: 666, w: 196, h: 42, kind: 'machine', zh: 'Agent 记录 POST', en: 'Agent records POST'},
    SUCCESS: {cx: 230, cy: 760, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '任务完成？', en: 'Task complete?'},
    BUDGET:  {cx: 230, cy: 854, w: 168, h: 58, shape: 'diamond', kind: 'machine', zh: '本轮结束？', en: 'End this run?'},
    NEXT:    {x: 132, y: 906, w: 196, h: 42, kind: 'machine', zh: '推进下一版，留存证据', en: 'Next version, keep evidence'},
    DONE:    {x: 415, y: 800, w: 170, h: 42, kind: 'machine', zh: '归档实验结果', en: 'Archive results'},
    END:     {cx: 500, cy: 900, w: 84, h: 30, shape: 'pill', kind: 'terminal', one: '结束 / End'}
  };
  // Group adjacent recorded events into readable stages; event IDs stay intact.
  const FLOW_STAGES = [
    {id:'setup', nodes:['START','SETUP'], zh:'布置场景与任务', en:'Prepare scene & task', kind:'human'},
    {id:'authorize', nodes:['CLICK','RESET','CONFIRM','WAIT'], zh:'开始实验 / 授权复位', en:'Start / authorize return', kind:'human'},
    {id:'return', nodes:['RETURN'], zh:'返回臂爪初始状态', en:'Return arms & grippers', kind:'machine'},
    {id:'capture', nodes:['SNAP'], zh:'回位后记录初态（首轮）', en:'First run: capture after return', kind:'machine'},
    {id:'observe', nodes:['OBSERVE'], zh:'读取新观测', en:'Read fresh observation', kind:'machine'},
    {id:'generate', nodes:['PLAN','CODE','REPAIR'], zh:'Agent 写程序', en:'Agent writes code', kind:'machine'},
    {id:'check', nodes:['GATE'], zh:'机器检查', en:'Validate · revise if rejected', kind:'machine'},
    {id:'execute', nodes:['RUN'], zh:'Runtime 执行', en:'Execute the checked program', kind:'machine'},
    {id:'review', nodes:['RESULT','POST','SUCCESS'], zh:'保存反馈 · 评估结果', en:'Save feedback & assess outcome', kind:'machine'},
    {id:'next', nodes:['BUDGET','NEXT'], zh:'已运动？计次，授权后下一版', en:'Motion counts · reset for next', kind:'machine'},
    {id:'done', nodes:['DONE','END'], zh:'归档实验结果', en:'Archive results', kind:'terminal'}
  ];

  const make = (tag, attrs, text) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const nodeElements = {}, edgeElements = {};

  function buildFlow() {
    const root = make('svg', {viewBox:'0 0 360 590', xmlns:NS});
    FLOW_STAGES.forEach((step, i) => {
      const y = 10 + i * 50;
      if (i) {
        const edge = make('g');
        edge.append(make('path', {class:'exp-edge', d:`M180,${y-11} V${y-5}`}),
          make('polygon', {class:'exp-edge-head', points:`180,${y} 176,${y-6} 184,${y-6}`}));
        edgeElements[step.id] = edge;
        root.append(edge);
      }
      const group = make('g', {class:`exp-node k-${step.kind}`, 'data-stage':step.id});
      group.append(make('title', {}, step.nodes.map(id => NODES[id].zh || NODES[id].one).join(' → ')),
        make('rect', {class:'exp-shape', x:44, y, width:272, height:39, rx:10}),
        make('text', {class:'exp-stage-number', x:60, y:y+25}, String(i+1).padStart(2,'0')),
        make('text', {class:'exp-label', x:196, y:y+17, 'text-anchor':'middle'}, step.zh),
        make('text', {class:'exp-label-en', x:196, y:y+31, 'text-anchor':'middle'}, step.en));
      nodeElements[step.id] = group;
      root.append(group);
    });
    // Explicit branches: validation retries, next attempt, and completed outcome.
    root.append(make('path', {class:'exp-edge exp-loop', d:'M44,329 H30 V279 H40'}),
      make('polygon', {class:'exp-edge-head', points:'44,279 38,275 38,283'}),
      make('path', {class:'exp-edge exp-loop', d:'M44,479 H16 V79 H40'}),
      make('polygon', {class:'exp-edge-head', points:'44,79 38,75 38,83'}),
      make('path', {class:'exp-edge exp-loop', d:'M316,429 H344 V529 H320'}),
      make('polygon', {class:'exp-edge-head', points:'316,529 322,525 322,533'}),
      make('path', {class:'exp-edge exp-loop', d:'M316,429 H334 V279 H320'}),
      make('polygon', {class:'exp-edge-head', points:'316,279 322,275 322,283'}),
      make('text', {class:'exp-branch-label', x:16, y:570}, '未运动：复用观测，同版改码；运动后计次'),
      make('text', {class:'exp-branch-en', x:16, y:585}, 'No motion: same scene & version. Motion spends a try.'));
    $('exp-flow').replaceChildren(root);
  }

  /* Status → where we are in the graph. `through` is how far the current pass got. */
  const STAGE = {
    idle:             {node: 'SETUP', actor: 'idle'},
    capturing:        {node: 'SNAP', actor: 'machine'},
    waiting_reset:    {node: 'CONFIRM', actor: 'human'},
    returning:        {node: 'RETURN', actor: 'machine'},
    finalizing:       {node: 'RESULT', actor: 'machine'},
    observing:        {node: 'OBSERVE', actor: 'machine'},
    generating:       {node: 'CODE', actor: 'machine'},
    executing:        {node: 'RUN', actor: 'machine'},
    feedback:         {node: 'RESULT', actor: 'machine'},
    reviewing:        {node: 'POST', actor: 'machine'},
    paused:           {node: 'WAIT', actor: 'human', stop: true},
    interrupted:      {node: 'WAIT', actor: 'human', stop: true},
    waiting_operator: {node: 'WAIT', actor: 'human', stop: true},
    error:            {node: 'WAIT', actor: 'error', stop: true},
    completed:        {node: 'END', actor: 'done', through: ['SUCCESS'], extra: ['DONE']},
    exhausted:        {node: 'END', actor: 'done', through: ['BUDGET'], extra: ['DONE']},
    stopped:          {node: 'END', actor: 'done'}
  };
  const TITLES = {
    idle: ['填写任务，布置好场景再开始', 'Describe the task, prepare the scene, then start.'],
    capturing: ['正在记录回位后的初始状态', 'Freezing the initial state. No motion is sent.'],
    waiting_reset: ['等待你授权自动复位', 'Authorize return to the frozen experiment target; after the return command completes, the agent writes the next version.'],
    returning: ['机械臂正在回到实验起点', 'The arm is planning back to the recorded initial joints.'],
    observing: ['正在读取当前场景新观测', 'Reading a fresh observation of the current scene.'],
    generating: ['Agent 正在写这一版程序', 'The agent is analysing and writing this version. Machine checks run before dispatch.'],
    executing: ['Runtime 正在执行这一版', 'The runtime is executing this version.'],
    finalizing: ['正在保存重跑记录', 'Finalizing replay evidence.'],
    feedback: ['正在保存执行结果与证据', 'Saving results, trajectory and images.'],
    reviewing: ['Agent 正在分析执行结果', 'The agent is reading the feedback and fresh images.'],
    paused: ['已暂停派发，等你确认后继续', 'Dispatch is paused. Pause is not an emergency stop. Authorize return to continue.'],
    interrupted: ['进程重启过，需重新检查并确认', 'The process restarted. Nothing was replayed — inspect the device, then authorize return.'],
    waiting_operator: ['需要你处理后才能继续', 'The agent asked for help, or the run stopped. Resolve it, then authorize return.'],
    error: ['出错了，等你处理', 'The experiment stopped on an error. Nothing is dispatched until you authorize return.'],
    completed: ['Agent 报告任务完成', 'The agent reported completion. This is an AI-reported outcome, not an independent physical verification.'],
    exhausted: ['版本额度已用完', 'The configured version budget has been used.'],
    stopped: ['实验已由你结束', 'You ended this experiment.']
  };
  const ACTORS = {idle: '尚未开始 / Not started', human: '轮到你 / Your turn',
    machine: '机器在做 / Machine working', done: '已结束 / Finished', error: '需要处理 / Needs attention'};

  /* The server records every node the run passes through, including PLAN, GATE,
     SUCCESS, BUDGET, NEXT and DONE, which have no status of their own. The panel
     replays that list one node at a time so the path lights up in order instead
     of jumping; the timestamps shown are the recorded ones, not the replay's. */
  const TRAIL_DEPTH = 4;
  const REPLAY_MS = 260;
  let shown = 0, replayTimer = null;

  function workflowReset() {
    return summaryTerminal(experiment) && !!experiment.operator_summary_updated_s && !experiment.active_replay;
  }

  function steps() { return workflowReset() ? [] : experiment.steps || []; }

  function pumpReplay() {
    if (replayTimer) return;
    if (shown >= steps().length) return;
    replayTimer = setTimeout(() => {
      replayTimer = null;
      // Catch up fast when far behind (a reload), step by step when live.
      const behind = steps().length - shown;
      shown += behind > 12 ? behind - 6 : 1;
      render();
      pumpReplay();
    }, REPLAY_MS);
  }

  function trailNodes() {
    const list = steps().slice(0, shown).reverse(), seen = [];
    for (const item of list) {
      if (seen.length && seen[seen.length - 1].node === item.node) continue;
      seen.push(item);
      if (seen.length > TRAIL_DEPTH + 1) break;
    }
    return seen;
  }

  function renderTrailStrip(trail) {
    const host = $('exp-flow-trail');
    if (!host) return;
    host.replaceChildren();
    const catching = shown < steps().length;
    if (trail.length < 2) {
      host.append(el('span', 'exp-trail-hint', '流程推进后这里按顺序显示经过的步骤 / Steps appear here in order as the run advances'));
      return;
    }
    trail.forEach((item, index) => {
      if (index) host.append(el('span', 'exp-trail-sep', '←'));
      const node = NODES[item.node] || {};
      const chip = el('span', 'exp-trail-chip', node.one || node.zh || item.node);
      chip.dataset.depth = String(index);
      chip.dataset.kind = node.kind || 'machine';
      chip.title = (node.en || '') + ' · ' + new Date((item.time || 0) * 1000).toLocaleTimeString();
      host.append(chip);
    });
    if (catching) host.append(el('span', 'exp-trail-catching',
      `回放中 ${shown}/${steps().length} / replaying`));
  }

  function renderFlow() {
    const stage = workflowReset() ? STAGE.idle : STAGE[experiment.status] || STAGE.idle;
    const list = steps();
    if (shown > list.length) shown = list.length;
    const caught = shown >= list.length;
    const trail = trailNodes();
    // While replaying, the lit node is the one being replayed; once caught up it
    // is wherever the run actually rests.
    const current = experiment.active_replay ? stage.node : caught ? stage.node : (trail[0] ? trail[0].node : stage.node);
    const done = new Set();
    for (const item of list.slice(0, shown)) done.add(item.node);
    if (!list.length) {
      // Nothing recorded yet: fall back to the prologue position.
      for (const id of PROLOGUE) { if (id === stage.node) break; done.add(id); }
    }
    done.delete(current);
    const depth = new Map();
    trail.slice(1).forEach((item, i) => {
      if (item.node !== current && !depth.has(item.node)) depth.set(item.node, i + 1);
    });
    for (const step of FLOW_STAGES) {
      const group = nodeElements[step.id];
      const active = step.nodes.includes(current);
      const visited = step.nodes.some(id => done.has(id));
      const recent = step.nodes.map(id => depth.get(id)).filter(value => value !== undefined);
      group.classList.toggle('is-active', active);
      group.classList.toggle('is-done', !active && visited);
      group.classList.toggle('k-stop', active && Boolean(stage.stop) && caught);
      if (!active && recent.length) group.dataset.trail = String(Math.min(...recent));
      else delete group.dataset.trail;
      if (active) group.setAttribute('aria-current', 'step'); else group.removeAttribute('aria-current');
      const edge = edgeElements[step.id];
      if (edge) {
        edge.classList.toggle('is-active', active);
        edge.classList.toggle('is-done', !active && visited);
        edge.querySelector('.exp-edge-head').classList.toggle('is-active', active);
      }
    }
    renderTrailStrip(trail);
    if (!experiment.active_replay) pumpReplay();
    return Object.assign({}, stage, {node: current});
  }

  /* ------------------------------------------------------------------ readouts */
  /* A version is green only when the agent's review judged the TASK complete.
     `feedback.ok` only means the Python program did not raise: a program can run
     cleanly and move nothing, so colouring by it reads as success when it is not. */
  const VERDICTS = {
    ok:       ['任务完成 / Task complete', '这一版被判定完成任务 / Review judged the task complete'],
    failed:   ['未完成 / Not complete', '程序结束但任务未完成 / Program finished, task did not'],
    crashed:  ['程序报错 / Program error', '程序抛出异常 / The program raised'],
    blocked:  ['需人工处理 / Blocked', 'Agent 请求人工协助 / The agent asked for help'],
    pending:  ['待复盘 / Awaiting review', '已执行，等待 Agent 判定 / Executed, awaiting the verdict'],
    repairing: ['同版改码 / Same-version repair', '未达到运动边界，不扣额度 / Below motion boundary, no try spent'],
    running:  ['执行中 / Running', '正在执行 / Executing now'],
    empty:    ['尚未执行 / Not executed', '']
  };

  function verdict(version) {
    if (!version) return 'empty';
    if (version.status === 'awaiting_program') return version.outcome === 'blocked' ? 'blocked' : 'repairing';
    if (version.status !== 'finished') return 'running';
    if (version.outcome === 'task_complete') return 'ok';
    if (version.outcome === 'blocked') return 'blocked';
    if (!version.outcome) return (version.feedback || {}).ok === false ? 'crashed' : 'pending';
    return (version.feedback || {}).ok === false ? 'crashed' : 'failed';
  }

  function renderBudget() {
    const slots = $('exp-budget'), versions = workflowReset() ? [] : experiment.versions || [];
    slots.replaceChildren();
    for (let i = 0; i < Math.max(experiment.maximum_attempts ?? 1, versions.length); i += 1) {
      const version = versions[i], id = 'v' + String(i).padStart(2, '0');
      const fill = verdict(version);
      const slot = el('button', 'exp-slot', id);
      slot.type = 'button';
      slot.dataset.fill = fill;
      slot.dataset.jump = version ? 'yes' : 'no';
      slot.disabled = !version;
      slot.title = id + '：' + VERDICTS[fill][0] + (VERDICTS[fill][1] ? ' — ' + VERDICTS[fill][1] : '');
      if (version) slot.onclick = () => { jumpTo = id; render(); };
      slots.append(slot);
    }
    const used = experiment.attempts || 0;
    const won = versions.filter(v => verdict(v) === 'ok').length;
    $('exp-budget-note').textContent = experiment.session_id && !workflowReset()
      ? `已用 ${used}${experiment.maximum_attempts == null ? "" : " / " + experiment.maximum_attempts} 次 · ${versions.reduce((n, v) => n + (v.programs?.length || 1), 0)} 份程序 · 完成 ${won} 版 · ${experiment.synthetic ? 'Mock 软件验证 / Synthetic' : '实机 / Physical'}`
      : '版本记录 / Program versions';
  }

  const RECORDS = [['pre_a', 'PRE-A · 根因与改动 / Root cause & change'],
                   ['pre_b', 'PRE-B · 预测与风险 / Predictions & risks'],
                   ['post', 'POST · 结果分析 / Outcome analysis']];

  const REPLAY_LABELS = {
    returning:'正在复位 / Resetting', observing:'读取场景 / Observing',
    executing:'执行存档代码 / Running archived code', finalizing:'收尾 / Finalizing',
    finished:'程序执行完成（非任务成功判定） / Program finished, task not assessed',
    reset_failed:'复位失败，未执行代码 / Reset failed; code not run',
    execution_failed:'执行失败 / Execution failed', paused:'已停止派发 / Dispatch stopped',
    interrupted:'进程中断，未自动重跑 / Interrupted; no automatic replay', error:'未完成 / Error'
  };

  function replayControls(entry, record) {
    const row = el('span', 'exp-replay-controls');
    row.onclick = event => event.stopPropagation();
    const button = el('button', '', '复位重跑 / Rerun');
    button.type = 'button';
    if (entry.program_id) button.textContent = `复位并重跑 ${entry.program_id} / Reset & replay ${entry.program_id}`;
    button.dataset.versionReplay = entry.version;
    button.dataset.replaySession = record.session_id;
    button.dataset.finished = String(entry.status === 'finished');
    const label = el('label', 'exp-replay-video');
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.title = '同时开启 global 相机录像 / Record the global camera during replay';
    const key = record.session_id + ':' + entry.version;
    check.checked = replayVideoChoices.get(key) || false;
    check.onchange = () => replayVideoChoices.set(key, check.checked);
    label.append(check, document.createTextNode('global 彩色 / Color'));
    const depthLabel = el('label', 'exp-replay-video'), depth = document.createElement('input');
    depth.type = 'checkbox';
    depth.checked = replayVideoChoices.get(key + ':depth') || false;
    depth.onchange = () => replayVideoChoices.set(key + ':depth', depth.checked);
    depthLabel.append(depth, document.createTextNode('global 深度 / Depth'));
    button.onclick = async event => {
      event.preventDefault(); event.stopPropagation();
      if (button.disabled || replaySubmitting) return;
      const current = record.session_id === experiment.session_id ? experiment : record;
      const body = {session_id: record.session_id, version: entry.version, confirmed: true,
        expected_attempt: current.attempts, expected_replays: (current.replays || []).length,
        record_global: check.checked, ...(depth.checked ? {record_global_depth:true} : {})};
      replaySubmitting = true; renderReplayControls();
      try {
        await request('experiment/replay', body);
        notice('已提交独立重跑：先复位，再执行存档代码；不占八版预算。 / Independent replay requested.');
        await refresh();
      } catch (error) { notice(error); }
      finally { replaySubmitting = false; renderReplayControls(); }
    };
    row.append(button, label, depthLabel);
    return row;
  }

  function renderReplayControls() {
    const terminal = ['idle','completed','exhausted','stopped'].includes(experiment.status || 'idle');
    for (const button of document.querySelectorAll('[data-version-replay]')) {
      const unavailable = !replayStateReady || !experiment.version_replay_supported || replaySubmitting ||
        experiment.busy || handBusy || calling || state?.capabilities?.busy ||
        state?.capabilities?.faulted || state?.capabilities?.paused || button.dataset.finished !== 'true' ||
        (button.dataset.replaySession !== experiment.session_id && !terminal);
      button.disabled = !!unavailable;
      button.title = experiment.version_replay_supported
        ? '将移动机械臂并执行一次存档代码；请先整理道具和夹爪。 / Moves arms and runs archived code once.'
        : '后端重载后可用 / Available after backend reload';
      button.parentElement.querySelector('input').disabled = !!unavailable;
    }
  }

  function replayReceipts(record, version) {
    const host = el('div', 'exp-replay-receipts');
    for (const run of (record.replays || []).filter(r => r.version === version)) {
      const box = el('details', 'exp-source');
      box.append(el('summary', '', '独立重跑 / Replay · ' + new Date(run.requested_s * 1000).toLocaleString() +
        ' · ' + (REPLAY_LABELS[run.status] || run.status)));
      if (run.reason) box.append(el('p', 'chat-error', run.reason));
      for (const [camera, clip] of Object.entries(run.videos || {})) {
        if (clip.written && clip.file) {
          const video = document.createElement('video');
          video.controls = true; video.preload = 'none'; video.style.width = '100%';
          video.src = '/api/hardware/experiment/video?' + new URLSearchParams({session:record.session_id, file:clip.file});
          box.append(el('p', '', camera + ' · ' + clip.frames + ' frames'), video);
        }
        if (clip.error || !clip.written) box.append(el('p', 'chat-error', camera + ': ' + (clip.error || '未写入 / Not written')));
      }
      fold(box, '重跑回执 / Replay receipt', run);
      host.append(box);
    }
    return host;
  }

  function renderVersions() {
    const host = $('exp-versions'), versions = workflowReset() ? [] : experiment.versions || [];
    if (workflowReset()) { host.replaceChildren(); jumpTo = null; }
    $('exp-version-count').textContent = String(versions.length);
    $('exp-versions-empty').hidden = versions.length > 0;
    for (const entry of versions) {
      const outcome = verdict(entry);
      const signature = JSON.stringify([outcome, entry.pre_a, entry.pre_b, entry.post, entry.player_pre, entry.player_post, entry.rejected,
        entry.feedback?.call_summary?.total ?? entry.feedback?.calls?.length ?? 0,
        entry.programs, (experiment.replays || []).filter(r => r.version === entry.version)]);
      let box = host.querySelector(`[data-version="${entry.version}"]`);
      if (box && box.dataset.signature === signature) continue;
      const open = box ? box.open : false;
      if (!box) { box = el('details', 'exp-version'); box.dataset.version = entry.version; host.append(box); }
      box.dataset.outcome = outcome;
      box.dataset.signature = signature;
      const summary = el('summary');
      summary.append(el('span', 'exp-version-id', entry.version),
        el('span', `chat-tag ${['failed', 'crashed'].includes(outcome) ? 'error' : ''}`, VERDICTS[outcome][0]),
        el('span', 'exp-version-sum', entry.reason || ''), replayControls(entry, experiment));
      const body = el('div', 'exp-version-body');
      if (entry.programs) {
        body.append(programHistory(entry));
        body.append(replayReceipts(experiment, entry.version));
        box.replaceChildren(summary, body);
        box.open = open;
        continue;
      }
      if (entry.rejected) body.append(el('p', 'exp-rejected',
        `机器检查退回 ${entry.rejected} 次后通过，未占用尝试次数 / Bounced by the machine check ${entry.rejected} time(s) before passing; no attempt spent`));
      appendProgramRecords(body, entry);
      const source = el('details', 'exp-source');
      source.append(el('summary', '', `这一版执行的程序 / Program executed for ${entry.version}`),
        el('pre', '', entry.source || ''));
      body.append(source);
      if (entry.feedback) {
        body.append(el('strong', '', '执行轨迹 / Execution trace'));
        body.append(feedbackBody(el('div', 'chat-body'), entry.feedback));
      }
      body.append(replayReceipts(experiment, entry.version));
      box.replaceChildren(summary, body);
      box.open = open;
    }
    if (jumpTo) {
      const target = host.querySelector(`[data-version="${jumpTo}"]`);
      if (target) { target.open = true; target.scrollIntoView({block: 'center', behavior: 'smooth'}); }
      jumpTo = null;
    }
  }

  function appendPlayerRecords(host, program) {
    const {pre_a: a, pre_b: b} = program.player_pre;
    host.append(el('strong', '', 'PRE-A · 方案与依据 / Approach'),
      el('p', '', '已知 / Known · ' + a.known), el('p', '', '待确认 / Unknown · ' + a.unknowns), el('p', '', a.approach),
      el('p', '', a.change + ' · ' + a.failure_mode + ' · ' + a.relation),
      el('strong', '', 'PRE-B · 风险与预测 / Risks and predictions'));
    b.risks.forEach((risk, i) => {
      host.append(el('p', '', 'R' + (i + 1) + ' · ' + risk.risk + ' · ' + risk.prediction),
        el('small', '', [risk.checkpoint, risk.cost, risk.fallback, risk.if_confirmed].join(' · ')));
    });
    host.append(el('small', '', 'SHA-256 · ' + b.source_sha256), el('strong', '', 'POST · 逐项复核 / Verdicts'));
    const post = program.player_post;
    if (!post) {
      host.append(el('p', '', '尚无复核记录 / No review recorded'));
      return;
    }
    for (const row of post.verdicts) {
      host.append(el('p', '', row.risk_id + ' · ' + row.verdict + ' · ' + row.finding),
        el('small', '', row.evidence));
    }
    host.append(el('p', '', post.unexpected + ' · ' + post.root_cause));
  }

  function appendProgramRecords(host, program) {
    if (program.player_pre) { appendPlayerRecords(host, program); return; }
    const notes = {};
    function collect(line, origin) {
      const match = line.trim().match(/^pre[-_ ]([ab])(?:\s*[:：]\s*|\s+)(.+)$/i);
      if (!match) return;
      const key = 'pre_' + match[1].toLowerCase();
      if (!notes[key]) notes[key] = {origin, lines:[]};
      if (notes[key].origin === origin && !notes[key].lines.includes(match[2])) notes[key].lines.push(match[2]);
    }
    if (!program.pre_a || !program.pre_b) {
      if (typeof program.feedback?.stdout === 'string') {
        for (const line of program.feedback.stdout.split('\n')) collect(line, '执行输出 / Output');
      }
      // Older API runs put PRE text in literal print calls. Read only the saved text.
      for (const line of (program.source || '').split('\n')) {
        const literal = line.match(/^\s*print\(\s*(?:'([^'\\]*)'|"([^"\\]*)")\s*\)\s*$/i);
        if (literal) collect(literal[1] ?? literal[2], '源码标注 / Source note');
      }
    }
    for (const [key, label] of RECORDS) {
      const note = !program[key] && notes[key];
      const text = program[key] || note?.lines.join('\n');
      const record = el('div', 'exp-record');
      record.dataset.kind = key;
      if (!text) record.dataset.missing = 'yes';
      record.append(el('span', '', note ? label + ' · ' + note.origin : label),
        el('p', '', text || '未记录 / No record'));
      host.append(record);
    }
  }

  function programHistory(entry) {
    const history = el('div', 'exp-program-history');
    history.append(el('p', '', `${entry.programs.length} 份代码 · ${entry.counted ? '已计 1 次 / One try spent' : '未扣额度 / No try spent'}`));
    for (const program of entry.programs) {
      const row = el('section', 'exp-program');
      const count = program.counted === null ? '判定待完成 / Pending' : program.counted ? '计入额度 / Counted' : '不计额度 / Uncounted';
      row.append(el('h4', '', `${entry.version} / ${program.program_id} · ${count}`));
      appendProgramRecords(row, program);
      const details = el('details', 'exp-source');
      details.append(el('summary', '', '源码与执行反馈 / Source & execution feedback'),
        el('p', '', program.reason || ''), el('pre', '', program.source || ''));
      if (program.feedback) details.append(feedbackBody(el('div', 'chat-body'), program.feedback));
      if (program.motion) details.append(el('pre', '', JSON.stringify(program.motion, null, 2)));
      row.append(details);
      history.append(row);
    }
    if (entry.post && !entry.player_pre) history.append(el('strong', '', 'POST'), el('p', '', entry.post));
    return history;
  }

  const FIELDS = [
    ['关节角 / Joint angles · rad', (s,a) => s.joint_positions[a], v => v.map(n => n.toFixed(4)).join('  ')],
    ['TCP 位置 / TCP position · m', (s,a) => s.end_effector_poses[a].position, v => v.map(n => n.toFixed(4)).join('  ')],
    ['TCP 姿态 / TCP quaternion wxyz', (s,a) => s.end_effector_poses[a].quaternion_wxyz, v => v.map(n => n.toFixed(4)).join('  ')],
    ['夹爪开度 / Gripper opening', (s,a) => s.gripper_positions[a], v => Number(v).toFixed(3)],
    ['基座坐标系 / Base frame', (s,a) => s.end_effector_poses[a].frame, String]
  ];

  function renderInitial() {
    const initial = experiment.initial, table = $('exp-initial-table');
    $('exp-initial').textContent = initial ? JSON.stringify(initial.observation, null, 2) : '尚未记录 / Not captured';
    table.replaceChildren();
    if (initial) {
      const state = initial.observation.robot_state || {};
      for (const arm of Object.keys(state.joint_positions || {})) for (const [label, pick, format] of FIELDS) {
        let value;
        try { value = pick(state,arm); } catch (_) { value = undefined; }
        if (value === undefined || value === null) continue;
        const row = document.createElement('tr');
        row.append(el('th', '', arm === 'primary' ? label : arm+' · '+label), el('td', '', format(value)));
        table.append(row);
      }
      const row = document.createElement('tr');
      row.append(el('th', '', '设备绑定 / Device binding'),
        el('td', '', JSON.stringify(initial.device_binding)));
      table.append(row);
    }
    const images = $('exp-initial-images');
    if (images.dataset.session !== (experiment.session_id || '')) {
      images.replaceChildren();
      images.dataset.session = experiment.session_id || '';
    }
    if (initial && !images.childElementCount) for (const item of initial.images) {
      const figure = document.createElement('figure'), image = document.createElement('img');
      image.src = '/api/hardware/experiment/image?session=' + encodeURIComponent(experiment.session_id) +
        '&file=' + encodeURIComponent(item.file);
      image.alt = '初始场景 / Initial scene · ' + item.camera;
      image.loading = 'lazy';
      figure.append(image, el('figcaption', '', item.camera));
      images.append(figure);
    }
  }

  const TRAIL = {
    human_started_experiment: ['你开始了实验 / You started the experiment', 'human'],
    human_unlocked_controller: ['你恢复了控制器故障 / You recovered the controller fault', 'human'],
    human_manual_positioning: ['你操作了手动摆位 / You operated manual positioning', 'human'],
    human_authorized_reset: ['你授权了自动复位 / You authorized automatic return', 'human'],
    automatic_small_motion_reset: ['系统自动复位并继续（依据见记录） / Automatic return and retry (see recorded evidence)', 'machine'],
    human_reset_confirmed: ['你确认了场景复位 / You confirmed the scene reset', 'human'],
    human_requested_arm_return: ['你要求机械臂回到起点 / You asked the arm to return', 'human'],
    arm_return_result: ['回位结果 / Arm return result', 'machine'],
    pause_requested: ['你暂停了派发 / You paused dispatch', 'human'],
    human_ended_experiment: ['你结束了实验 / You ended the experiment', 'end']
  };

  function renderTrail() {
    const host = $('exp-trail'), entries = experiment.interventions || [];
    host.replaceChildren();
    if (!entries.length) {
      host.append(el('li', 'exp-trail-empty', '尚无人工干预记录 / No interventions recorded yet'));
    }
    for (const entry of entries) {
      const [label, kind] = TRAIL[entry.kind] || [entry.kind, 'event'];
      const item = el('li');
      item.dataset.kind = kind;
      item.append(el('strong', '', label),
        el('small', '', new Date(entry.time * 1000).toLocaleString() +
          (entry.before_attempt !== undefined ? ` · 第 ${entry.before_attempt} 版之前 / before version ${entry.before_attempt}` : '')));
      if (entry.note) item.append(el('p', '', entry.note));
      if (entry.result) item.append(el('p', '', (entry.result.ok && entry.command_completed && entry.verified == null ? '指令完成；实测到位未验证 / Command completed; arrival unverified' : entry.result.ok && entry.verified === true ? '已验证 / Verified' : '未完成 / Not completed') +
        (entry.result.error ? ' · ' + errorText_(entry.result.error) : '')));
      host.append(item);
    }
    $('exp-events').textContent = JSON.stringify({status: experiment.status, reason: experiment.reason,
      gate: experiment.gate, assistance_validation: experiment.assistance_validation, events: experiment.events || [], history: experiment.history || []}, null, 2);
  }

  /* ------------------------------------------------------------------ controls */
  const summaryDrafts = new Map(), summarySaving = new Set();
  const summaryTerminal = record => ['completed', 'exhausted', 'stopped'].includes(record.status);

  function summaryEditor(record) {
    const id = record.session_id;
    const form = el('form', 'exp-summary-editor');
    const label = el('label', '', '实验者总结 / Operator summary');
    const input = el('textarea');
    input.rows = 2;
    input.placeholder = '用一句话记录结果、关键条件或复现要点 / Result, key conditions or reproduction notes';
    input.value = summaryDrafts.has(id) ? summaryDrafts.get(id) : (record.operator_summary || '');
    input.oninput = () => summaryDrafts.set(id, input.value);
    label.append(input);
    const save = el('button', 'quiet', '保存总结 / Save summary');
    save.type = 'submit';
    const status = el('p', 'exp-trail-hint');
    status.setAttribute('role', 'status');
    const unavailable = !experiment.operator_summary_supported || record.busy || record.locked || summarySaving.has(id);
    input.disabled = save.disabled = !!unavailable;
    status.textContent = !experiment.operator_summary_supported
      ? '总结功能待后台更新后可用 / Available after backend update'
      : summarySaving.has(id) ? '正在保存… / Saving…'
      : record.operator_summary_updated_s ? '已保存 / Saved · ' + new Date(record.operator_summary_updated_s * 1000).toLocaleString()
      : '可留空，也可稍后在历史实验中补写。 / Optional; you can add this later in history.';
    form.onsubmit = async event => {
      event.preventDefault();
      if (save.disabled || summarySaving.has(id)) return;
      const text = input.value;
      summaryDrafts.set(id, text);
      summarySaving.add(id);
      input.disabled = save.disabled = true;
      status.textContent = '正在保存… / Saving…';
      try {
        const value = await request('experiment/summary', {session_id:id, summary:text});
        if (summaryDrafts.get(id) === text) summaryDrafts.delete(id);
        if (experiment.session_id === id) Object.assign(experiment, value);
        for (const row of recordRows) if (row.session_id === id) Object.assign(row, value);
        Object.assign(record, value);
        status.textContent = '已保存 / Saved';
      } catch (error) {
        status.textContent = '保存失败，输入已保留 / Save failed; draft kept · ' + errorText_(error);
        return;
      } finally {
        summarySaving.delete(id);
        input.disabled = save.disabled = false;
      }
      renderSummary();
      renderRecords();
      if (experiment.session_id === id) render();
    };
    form.append(label, save, status);
    return form;
  }

  function renderSummary() {
    const host = $('exp-summary-editor');
    $('exp-summary-card').hidden = !experiment.session_id || !summaryTerminal(experiment);
    const saved = !!experiment.operator_summary_updated_s;
    $('exp-summary-title').textContent = saved ? '上次实验总结' : '本次实验总结';
    $('exp-summary-title-en').textContent = saved ? 'Previous experiment summary' : 'Experiment summary';
    const signature = JSON.stringify([experiment.session_id, experiment.operator_summary,
      experiment.operator_summary_updated_s, experiment.operator_summary_supported, experiment.busy]);
    // Polling must not replace a focused field or discard an unsaved draft.
    if (host.dataset.signature !== signature) {
      host.dataset.signature = signature;
      host.replaceChildren(summaryEditor(experiment));
    }
  }

  let initializationRetrySubmitting = false;
  function renderInitializationRetry() {
    const waiting = ['waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'].includes(experiment.status);
    const missing = waiting && !!experiment.session_id && !experiment.initial &&
      experiment.attempts === 0 && !(experiment.versions || []).length && !experiment.active_replay;
    const box = $('exp-initialization-retry'), button = $('exp-retry-initialization');
    box.hidden = !missing;
    if (!missing) return;
    const supported = experiment.initialization_retry_supported === true;
    const available = experiment.initialization_retry_available === true;
    const blocked = experiment.initialization_retry_blocked;
    $('exp-initialization-retry-detail').textContent = !supported
      ? '首次初态未记录成功，旧后台无法继续本次初始化。可点击“结束实验”后重新开始；新重试入口需实验结束后普通重载后台。 / Initial capture failed. End this run and start again; reload after the run to enable initialization retry.'
      : available
        ? '首次初态尚未记录。请整理道具、确认回位路径畅通；点击后按本次冻结目标重新复位双臂和夹爪，采集初态，再生成并执行首版。保留失败记录，不因本次初始化重试扣实验次数。 / Retry returns to the frozen target, captures the initial scene, then generates and executes the first program.'
        : blocked === 'initialization_retry_recover_devices_first'
          ? '首次初态尚未记录。请先在“故障恢复与人工接管”完成设备恢复、解除停止或暂停，再重新复位并记录初态。 / Recover devices and release stop or pause before retrying initialization.'
          : blocked === 'initialization_retry_target_missing'
            ? '旧实验缺少冻结复位目标，请点击“结束实验”后重新开始。 / No frozen target; end this run and start again.'
            : '首次初态尚未记录，当前步骤尚未退出或状态已变化，请等待状态更新。 / Awaiting the current step or a state update.';
    button.hidden = !supported;
    button.disabled = initializationRetrySubmitting || !replayStateReady || !available ||
      !!experiment.busy || handBusy || !!calling || !!state?.capabilities?.busy ||
      !!document.querySelector('[data-positioning-active="true"]');
    button.onclick = async () => {
      if (button.disabled || initializationRetrySubmitting) return;
      initializationRetrySubmitting = true;
      const body = {session_id: experiment.session_id, confirmed: true,
        expected_retries: experiment.initialization_retry_count || 0};
      renderInitializationRetry();
      try { await request('experiment/retry-initialization', body); await refresh(); }
      catch (error) { notice(error); }
      finally { initializationRetrySubmitting = false; renderInitializationRetry(); }
    };
  }

  function renderControls() {
    const status = experiment.status || 'idle';
    const terminal = ['idle', 'completed', 'exhausted', 'stopped'].includes(status);
    const waiting = ['waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'].includes(status) && !experiment.busy;
    const exhausted = experiment.maximum_attempts != null && (experiment.attempts || 0) >= experiment.maximum_attempts;
    $('exp-start').disabled = referenceFormBusy || !terminal || experiment.busy ||
      !experiment.start_returns_before_capture || (experiment.fixed_pose_required && !experiment.fixed_initial_pose);
    $('exp-goal').disabled = !terminal;
    $('exp-criteria').disabled = !terminal;
    for (const id of ['exp-preset-search', 'exp-preset-name', 'exp-speed', 'exp-reset-speed'])
      $(id).disabled = !terminal || experiment.busy;
    if (!terminal && Number.isFinite(experiment.speed_factor))
      $('exp-speed').value = experiment.speed_factor;
    if (!terminal && Number.isFinite(experiment.reset_speed_multiplier ?? experiment.speed_factor)) {
      $('exp-reset-speed').value = experiment.reset_speed_multiplier ?? experiment.speed_factor;
      showingActiveResetSpeed = true;
    } else if (terminal && showingActiveResetSpeed) {
      $('exp-reset-speed').value = '0.3';
      showingActiveResetSpeed = false;
    }
    renderRecordCameras();
    renderSkillChoice();
    renderPresets();
    renderModelFailure();
    renderInitializationRetry();
    $('exp-review-retry-controls').hidden = !experiment.review_retry_supported;
    $('exp-retry-review').disabled = !experiment.review_retry_supported || !!experiment.busy;
    $('exp-confirm').disabled = resetOnlySubmitting || !!resetOnlyRequest || handBusy || !waiting || !experiment.initial || !experiment.reset_authorization_supported || !!experiment.review_retry_supported || !!experiment.model_failure_blocks_reset;
    $('exp-confirm').textContent = !experiment.reset_authorization_supported ? '复位流程更新待重载 / Reload required for reset update' : exhausted ? '继续最终评估（不再执行） / Final assessment only'
      : '授权自动复位并继续 / Authorize reset & continue';
    $('exp-unlock').disabled = !!experiment.busy;
    $('exp-pause').disabled = terminal;
    const canAbort = state?.capabilities?.execution_abort_supported === true;
    $('exp-end').disabled = terminal || !!experiment.end_requested || (experiment.busy && !canAbort);
    $('exp-end').textContent = experiment.end_requested ? '正在结束… / Ending…' : '结束实验 / End experiment';
    $('exp-end').title = status === 'generating' && canAbort
      ? '可请求结束；等待当前模型调用退出后归档，生成结果不再派发。 / End after the model call exits; no generated program will be dispatched.'
      : '';
    renderSummary();
    $('exp-reset-card').hidden = !experiment.session_id;
    renderResetOnlyControls();
    renderModelControls();
    renderReplayControls();
  }

  function renderModelFailure() {
    const failure = experiment.model_failure;
    const host = $('exp-model-failure'), button = $('exp-retry-model');
    host.hidden = !failure;
    if (!failure) return;
    const labels = {
      agent_request_timeout: 'Coding agent 超时，进程已停止 / Coding agent timed out and was stopped',
      agent_request_failed: 'Coding agent API 请求失败 / Coding agent API request failed',
      agent_auth_failed: 'Coding agent API 鉴权失败 / Coding agent authentication failed',
      agent_rate_limited: 'Coding agent API 额度或速率受限 / Coding agent rate or quota limit',
      agent_endpoint_incompatible: 'Coding agent 接口或 CLI 不兼容 / Incompatible agent endpoint or CLI',
      agent_incomplete: 'Coding agent 未完整结束 / Coding agent did not complete',
      agent_submission_missing: 'Coding agent 未通过工具提交结果 / Coding agent did not submit a result',
      agent_invalid_submission: 'Coding agent 提交结果无效 / Invalid coding agent submission',
      agent_unexpected_tool: 'Coding agent 返回未授权工具 / Unauthorized coding agent tool',
      agent_cli_unavailable: 'Coding agent 无法启动 / Coding agent could not start',
      model_request_timeout: '等待模型响应超时 / Model response timed out',
      model_proxy_failed: '代理连接失败 / Proxy connection failed',
      model_tls_failed: 'TLS 安全连接失败 / TLS connection failed',
      model_connection_failed: '模型服务连接失败 / Model connection failed',
      model_stream_incomplete: '模型响应中断或未完整结束，请重试模型请求 / Model response incomplete; retry the model request',
      model_transport_failed: '请求传输或响应读取失败 / Request transport or response read failed',
      model_request_invalid_response: '模型响应格式无效 / Invalid model response',
      model_requests_still_finishing: '此前请求仍在结束中 / Earlier requests still finishing',
      model_request_internal_error: '模型调用内部异常，具体原因见留档 / Internal model-call error; see archived evidence'
    };
    const categories = {context_limit:'请求超过模型容量 / Context limit exceeded', rate_limit:'模型服务限流 / Rate limited',
      provider_unavailable:'模型服务暂不可用 / Model service unavailable', invalid_request:'模型服务拒绝参数 / Request rejected'};
    const phase = failure.phase === 'generate' ? '生成代码 / Code generation' : '复盘 / Review';
    const status = failure.status === 'resolved' ? '上次模型错误已重试成功 / Previous model error resolved'
      : failure.status === 'retrying' ? '正在重试模型请求 / Retrying model request' : '模型请求失败，已停止等待 / Model request failed; waiting';
    $('exp-model-failure-title').textContent = `${status} · ${phase}`;
    const detail = labels[failure.code] || categories[failure.category] || failure.code;
    const http = Number.isInteger(failure.http_status) ? ` · HTTP ${failure.http_status}` : '';
    const timing = Number.isFinite(failure.elapsed_s) ? ` · ${failure.elapsed_s.toFixed(1)} s` : '';
    const retryBudget = experiment.model_retry_timeout_s === 300
      ? '\n每次重试最多等待 5 分钟；服务仍可能提前报错。 / Each retry waits up to 5 minutes; the service may fail earlier.' : '';
    const action = failure.phase === 'generate'
      ? '点击重试后，沿用原观察和反馈继续当前版本的生成与执行，不复位、不因重试扣次数。 / Retry resumes this version using the original scene; no reset or retry charge.'
      : '点击重试只重新评估原结果，不复位、不执行程序、不增加次数。 / Retry only reviews the original result; no reset, execution or attempt charge.';
    $('exp-model-failure-detail').textContent = `${detail}${http}${timing}\n请求 / Request: ${failure.request_id}\n` +
      (failure.status === 'resolved' ? '失败记录已保留。 / Failure record retained.' : action + retryBudget +
        (!experiment.model_retry_supported && failure.status !== 'retrying' ? '\n原场景或运行状态已变化，当前不可直接重试；请检查状态。 / Original scene or runtime state changed; direct retry unavailable.' : ''));
    button.hidden = failure.status === 'resolved';
    button.disabled = !experiment.model_retry_supported || !!experiment.busy || !!calling;
    button.textContent = failure.phase === 'generate' ? '重试生成并继续当前版本 / Retry generation & continue this version' : '重试原复盘请求 / Retry original review';
  }

  function renderResetOnlyControls() {
    const button = $('exp-return-only');
    const waiting = ['waiting_reset', 'paused', 'interrupted', 'waiting_operator', 'error'].includes(experiment.status);
    const receipts = (experiment.interventions || []).filter(item => item.kind === 'arm_return_result');
    if (resetOnlyRequest && resetOnlyRequest.sessionId !== experiment.session_id) {
      resetOnlyRequest = null;
      resetOnlyFeedback = '';
    }
    const hasNewResult = resetOnlyRequest && (receipts.length > resetOnlyRequest.receiptCount ||
      (experiment.events || []).length > resetOnlyRequest.eventCount);
    if (resetOnlyRequest && hasNewResult && !resetOnlySubmitting && !experiment.busy && experiment.status !== 'returning') {
      const receipt = receipts.length > resetOnlyRequest.receiptCount ? receipts[receipts.length - 1] : null;
      resetOnlyFeedback = receipt?.command_completed && experiment.status === 'waiting_reset'
        ? '仅复位命令已完成，等待你的下一步操作；未生成或执行下一版。请核对实物状态。 / Reset completed; awaiting your next action. No next version started. Check the physical state.'
        : '仅复位未完成或已暂停，请查看阶段详情。未启动下一版。 / Reset incomplete or paused; check stage details. No next version started.';
      resetOnlyRequest = null;
    }
    button.disabled = !replayStateReady || resetOnlySubmitting || !!resetOnlyRequest ||
      (!(waiting && !experiment.busy) && !experiment.review_preparation_token) || !experiment.initial || !!handBusy || !!calling || !!state?.capabilities?.busy ||
      !!document.querySelector('[data-manual-positioning][data-positioning-active="true"]');
    if (resetOnlySubmitting || resetOnlyRequest) $('exp-confirm').disabled = true;
    button.textContent = resetOnlySubmitting || resetOnlyRequest ? '正在仅复位… / Resetting…' : '仅复位 / Reset only';
    $('exp-return-only-result').textContent = resetOnlyFeedback;
  }

  $('exp-return-only').onclick = async () => {
    renderResetOnlyControls();
    if ($('exp-return-only').disabled) return;
    resetOnlySubmitting = true;
    resetOnlyRequest = {sessionId: experiment.session_id, eventCount: (experiment.events || []).length,
      receiptCount: (experiment.interventions || []).filter(item => item.kind === 'arm_return_result').length};
    resetOnlyFeedback = '正在回到本实验的初始臂爪状态，不启动下一版。 / Returning to this experiment target without continuing.';
    renderResetOnlyControls();
    try {
      if (experiment.review_preparation_token) {
        const receipt = await request('experiment/review-preparation', {session_id: resetOnlyRequest.sessionId,
          token: experiment.review_preparation_token, action: 'return', confirmed: true});
        resetOnlyRequest = null;
        resetOnlyFeedback = receipt.command_completed ? '仅复位命令完成，请核对实物位置。 / Reset command completed.'
          : '仅复位未完成，请查看回执。 / Reset incomplete; check the receipt.';
      } else {
        await request('experiment/return', {session_id: resetOnlyRequest.sessionId, confirmed: true});
      }
      resetOnlySubmitting = false;
      await refresh();
    } catch (error) {
      resetOnlyRequest = null;
      resetOnlyFeedback = '复位状态未确认，请查看阶段详情 / Reset status unconfirmed; check stage details: ' + error.message;
    } finally {
      resetOnlySubmitting = false;
      renderResetOnlyControls();
    }
  };

  function renderModelControls() {
    const locked = !['idle', 'completed', 'exhausted', 'stopped'].includes(experiment.status || 'idle') || !!experiment.busy;
    // Editing is local. Only mutations of the saved model are locked during a run.
    for (const id of ['exp-new-profile', 'exp-mode', 'exp-cancel-edit']) $(id).disabled = !settings;
    $('exp-save-settings').disabled = locked || !settings;
    $('exp-profile-list').querySelectorAll('button.danger').forEach(button => { button.disabled = locked; });
    $('exp-settings-lock').hidden = !locked;
    $('exp-settings-lock').textContent = experiment.busy
      ? state?.capabilities?.execution_abort_supported
        ? '当前实验正在运行。可以编辑 API 配置；点击「结束实验」，待结束完成后保存。 / You can edit API settings now. Click End experiment and wait for it to finish before saving.'
        : '当前实验正在运行。可以选择和编辑 API 配置；请先暂停，等待本次处理结束，再结束实验并保存。 / You can edit API settings now. Pause, wait for the current operation to finish, then end the experiment before saving.'
      : '当前实验尚未结束。可以选择和编辑 API 配置；点击「结束实验」后即可保存。 / You can edit API settings now. End the current experiment before saving.';
    $('exp-machine-settings').textContent = locked ? '锁定 · 先结束实验 / Locked until experiment ends' : '可保存 / Ready to save';
  }

  function renderSpeedRecommendation() {
    const caps = state?.capabilities;
    const arx = (caps?.embodiment || '').startsWith('arx_');
    const speed = $('exp-speed'), speedNote = document.querySelector('.exp-speed-note');
    speed.closest('label').hidden = false;
    speed.min = arx ? '0' : '0.01';
    speed.step = arx ? 'any' : '0.01';
    speed.max = '1';
    speedNote.hidden = false;
    $('exp-reset-speed-field').hidden = !arx;
    $('exp-reset-speed-note').hidden = !arx;
    $('exp-reset-speed-note').textContent = experiment.independent_reset_speed_supported
      ? '复位速度 = 此系数 × 默认运动倍率。新实验默认 0.3，开始时冻结，首轮回位、后续复位和重跑共用。 / Reset speed = multiplier × configured speed. Default 0.3, frozen at Start for initial return, retries and replays.'
      : '独立复位速度待后台普通重载；当前实验继续使用已保存速度。 / Reload the console backend to enable independent reset speed; existing runs retain their saved speed.';
    $('exp-speed-label').textContent = arx
      ? '4 · 推荐速度系数（相对默认） / Recommended speed multiplier'
      : '4 · 推荐运行速度 / Recommended speed factor';
    speedNote.textContent = arx
      ? '取值 0 < s ≤ 1；1 为默认速度，0.1 约为默认速度的 1/10，越小越慢。 / 0 < s ≤ 1; 1 = default speed, 0.1 ≈ 1/10 speed; smaller is slower.'
      : '取值 0 < s ≤ 1；1 为默认速度，越小越慢。 / Range: 0 < s ≤ 1; 1 = default speed; smaller is slower.';
  }

  function renderMachineStatus() {
    const caps = state?.capabilities, connection = state?.connection;
    const arx = (caps?.embodiment || '').startsWith('arx_');
    renderSpeedRecommendation();
    $('exp-machine-connection').textContent = !caps ? '读取中 / Loading'
      : connection?.error ? '异常 / Error' : connection?.status === 'observation_read' ? '已连接 / Connected' : '等待状态 / Waiting for state';
    $('exp-machine-fault').textContent = !caps ? '未知 / Unknown'
      : caps.faulted ? '已闭锁 / Fault latched' : '未闭锁 / Not latched';
    $('exp-machine-motion').textContent = !caps ? '未知 / Unknown'
      : caps.paused ? '已暂停 / Paused' : caps.busy ? '正在处理 / Busy'
      : caps.motion_enabled ? '已授权 / Enabled' : '未授权 / Disabled';
    R.renderError($('exp-machine-error'), connection?.error);
    $('exp-machine-status').dataset.fault = caps?.faulted || connection?.error ? 'yes' : 'no';
  }

  function sizeWorkspace() {
    document.body.classList.toggle('experiment-view', !$('experiment-panel').hidden);
  }

  function renderCurrentCard() {
    // Follow live state, not the pipeline's historical replay animation.
    const cards = {
      idle: 'exp-start-card', capturing: 'exp-initial-card',
      waiting_reset: 'exp-reset-card', returning: 'exp-reset-card',
      observing: 'exp-prompt-card', generating: 'exp-prompt-card',
      executing: 'exp-current-card', feedback: 'exp-current-card', reviewing: 'exp-current-card', finalizing: 'exp-current-card',
      paused: 'exp-reset-card', interrupted: 'exp-reset-card', waiting_operator: 'exp-reset-card', error: 'exp-reset-card',
      completed: 'exp-summary-card', exhausted: 'exp-summary-card', stopped: 'exp-summary-card'
    };
    let current = cards[experiment.status || 'idle'] || 'exp-start-card';
    // A saved summary closes the operator's wrap-up, including an empty summary.
    // Use persisted metadata so polling and service reloads preserve this step.
    if (summaryTerminal(experiment) && experiment.operator_summary_updated_s) current = 'exp-start-card';
    if (experiment.error_category === 'model_configuration' && !summaryTerminal(experiment)) current = 'exp-settings';
    if (experiment.active_replay) current = experiment.active_replay.status === 'returning'
      ? 'exp-reset-card' : 'exp-current-card';
    const manual = $('exp-manual-positioning');
    if (!manual.hidden && (manual.dataset.positioningActive === 'true' || manual.dataset.positioningRecovery === 'true'))
      current = manual.id;
    for (const card of $('exp-editor').querySelectorAll('.card')) {
      const active = card.id === current && !card.hidden;
      card.classList.toggle('exp-stage-active', active);
      if (active) card.setAttribute('aria-current', 'step');
      else card.removeAttribute('aria-current');
    }
  }

  function modelProgressText() {
    if (!['generating', 'reviewing'].includes(experiment.status)) return '';
    const p = experiment.model_progress;
    if (!p || p.session_id !== experiment.session_id) return experiment.model_progress_supported
      ? '等待模型进程启动 / Waiting for model process'
      : '当前后台未提供实时模型进度 / Live model progress unavailable';
    const seconds = n => Number.isFinite(n) ? Math.max(0, Math.floor(n)) : 0;
    const names = {list_files:'查看文件', read_file:'读取文本', read_image:'读取图片',
      write_file:'写入源码', validate_program:'静态检查', submit_decision:'提交判定',
      submit_pre_a:'提交 PRE-A', submit_pre_b:'提交 PRE-B', submit_post:'提交复盘'};
    const events = {starting:'启动中', 'thread.started':'会话已启动', 'turn.started':'请求已开始',
      'turn.completed':'模型回合已结束', 'reasoning.started':'收到分析事件',
      'reasoning.completed':'收到分析事件', 'agent_message.completed':'收到模型回复',
      'tool.completed':'工具已返回', 'tool.error':'工具返回错误',
      'item.started':'工具已开始', 'item.completed':'工具已返回',
      diagnostic:'收到连接或错误诊断', 'claude.assistant':'收到模型事件',
      'transport.activity':'收到模型流式输出',
      'claude.result':'收到模型结果', 'claude.system':'会话已启动'};
    let text = `已用 ${seconds(p.elapsed_s)} 秒 · 本次上限 ${seconds(p.timeout_s)} 秒 · 距最近活动 ${seconds(p.quiet_s)} 秒`;
    text += '\n' + (events[p.last_event] || '等待后续事件');
    if (names[p.last_tool]) text += ' · 最近工具：' + names[p.last_tool];
    const streaming = {tool_arguments_streaming:'工具参数／代码', reasoning_streaming:'模型分析增量', text_streaming:'回复文本', response_events:'模型响应事件'};
    if (p.transport?.received_batches > 0 && streaming[p.transport_phase]) {
      text += '\n最近流式事件：' + streaming[p.transport_phase] + '（约1秒采样）';
      if (Number.isFinite(p.transport.quiet_s)) text += ` · 距最近流式活动 ${seconds(p.transport.quiet_s)} 秒`;
    }
    if (Number.isFinite(p.turn_completed_s) && p.status === 'running') text += '\n模型回合已完成，正在关闭本次 CLI';
    if (p.submission_seen && p.status === 'running') text += '\n已收到提交，等待模型正常结束及最终校验';
    if (p.reconnect_events > 0) text += `\n连接重试事件：${seconds(p.reconnect_events)} 次（不等于重新运行实验）`;
    if (p.tool_errors > 0) text += `\n工具错误：${seconds(p.tool_errors)} 次；详见本次请求记录`;
    if (p.waiting_unknown) text += p.wait_stage === 'model_response'
      ? '\n模型服务已开始响应，目前在等待后续数据；尚不能区分服务端计算、排队或传输等待。'
      : '\n暂无新事件：无法区分模型计算与连接等待，尚不能判定卡死。可使用现有暂停或结束入口。';
    if (p.telemetry_stale) text += `\n本机进度采集已 ${seconds(p.snapshot_age_s)} 秒未更新，模型状态待确认。`;
    if (p.archive_write_failed) text += '\n进度记录写入失败；当前显示来自内存';
    return text;
  }

  function render() {
    const stage = renderFlow();
    const reset = workflowReset();
    const [title, detail] = TITLES[reset ? 'idle' : experiment.status] || TITLES.idle;
    $('exp-now').dataset.actor = stage.actor;
    $('exp-actor').textContent = ACTORS[stage.actor];
    const configurationError = !reset && experiment.error_category === 'model_configuration';
    const protocolError = !reset && experiment.error_category === 'model_protocol';
    const modelServiceError = !reset && experiment.error_category === 'model_service';
    $('exp-now-title').textContent = modelServiceError ? '模型请求失败 / Model request failed' : configurationError ? '模型配置错误 / Model configuration error' : protocolError ? '模型协助请求错误 / Invalid assistance request' : title;
    $('exp-now-detail').textContent = (configurationError ? '请结束当前实验后修改模型配置；不会自动重试或派发。 / End this experiment to edit model settings; no automatic retry or dispatch.' : protocolError ? '模型未能提供有效的外部问题依据，已停止；不是要求你开启运动授权。 / The model failed to identify an external problem. Stopped; no manual motion authorization is requested.' : detail) + (!reset && experiment.reason ? '\n' + errorText_({message: experiment.reason}) : '');
    if (modelServiceError) {
      const categories = {context_limit: '请求超过模型容量 / Context limit exceeded', rate_limit: '模型服务限流 / Provider rate limit', provider_unavailable: '模型服务暂不可用 / Provider unavailable', invalid_request: '模型服务拒绝请求参数 / Provider rejected request', http_error: '模型接口错误 / Model HTTP error'};
      const diagnostic = experiment.model_error;
      $('exp-now-detail').textContent = (diagnostic && Number.isInteger(diagnostic.http_status) ? (categories[diagnostic.category] || categories.http_error) + ` · HTTP ${diagnostic.http_status} · ${diagnostic.request_bytes} bytes` : experiment.reason) +
        (experiment.review_retry_supported ? '\n可仅重试复盘，无需复位或开启运动授权。 / Retry review without resetting or enabling motion.' : '\n已停止派发；请检查模型服务。 / Dispatch stopped; check the model service.');
    }
    if (experiment.active_replay) $('exp-now-title').textContent = '独立重跑 ' + experiment.active_replay.version + ' · ' + (REPLAY_LABELS[experiment.active_replay.status] || experiment.active_replay.status);
    const modelProgress = modelProgressText();
    if (modelProgress && !reset && !experiment.active_replay) {
      $('exp-now-title').textContent = experiment.status === 'generating' ? 'Agent 正在生成程序' : 'Agent 正在复盘';
      $('exp-now-detail').textContent = modelProgress;
    }
    $('exp-device').textContent = !experiment.session_id || reset ? '未启动 / Idle'
      : (experiment.synthetic ? 'Mock 软件验证 / Synthetic' : '实机 / Physical') + ' · ' + (experiment.attempts || 0) + (experiment.maximum_attempts == null ? '' : ' / ' + experiment.maximum_attempts);
    renderBudget();
    renderVersions();
    renderInitial();
    renderTrail();
    renderControls();
    renderFixedInitial();
    renderMachineStatus();
    renderCurrentCard();
    sizeWorkspace();
  }

  let fixedReturnJob = null;
  function renderFixedInitial() {
    $('exp-gripper-reset-loading').hidden = !!experiment.gripper_reset_supported;
    const profile = experiment.fixed_initial_pose;
    const active = !['idle', 'completed', 'exhausted', 'stopped'].includes(experiment.status);
    const busy = active || experiment.busy || !!state?.capabilities?.busy;
    $('exp-fixed-save').disabled = busy;
    $('exp-fixed-return').disabled = busy || !profile;
    $('exp-fixed-initial-state').textContent = experiment.fixed_initial_pose_error || (profile
      ? '已保存 / Saved: ' + new Date(profile.saved_at * 1000).toLocaleString() + '\n' +
        Object.entries(profile.robot_state.joint_positions).map(([arm, q]) =>
          arm + ': [' + q.map(x => x.toFixed(5)).join(', ') + '] rad').join('\n') + '\n夹爪开度 / Gripper openings (0–1): ' + JSON.stringify(profile.robot_state.gripper_positions || {})
      : '未配置：真实实验开始前请保存固定姿态 / Save a fixed pose before physical experiments');
    if (fixedReturnJob && state?.jobs?.[fixedReturnJob]) {
      const job = state.jobs[fixedReturnJob];
      if (job.status === 'failed') {
        $('exp-fixed-return-result').textContent = '回位失败 / Return failed: ' + (job.error || '');
      } else if (job.status === 'completed') {
        const result = job.result?.result;
        $('exp-fixed-return-result').textContent = result?.ok
          ? '回位指令完成，请核查实际姿态 / Return command completed; check the physical pose'
          : '回位未完成 / Return unsuccessful: ' + JSON.stringify(result?.error || job.result);
      }
    }
  }

  function bind(id, fn) {
    $(id).onclick = async () => {
      const button = $(id);
      const referenceAction = ['exp-start', 'exp-preset-save'].includes(id);
      if (referenceAction && referenceFormBusy) return;
      if (referenceAction) { referenceFormBusy = true; renderControls(); }
      button.disabled = true;
      notice('');
      try { await fn(); await refresh(); } catch (error) { notice(error); }
      finally { if (referenceAction) referenceFormBusy = false; renderControls(); }
    };
  }
  bind('exp-fixed-save', async () => {
    await request('experiment/fixed-initial-capture', {confirmed: true});
  });
  bind('exp-fixed-return', async () => {
    const profile = experiment.fixed_initial_pose;
    if (!profile) throw Error('尚未保存固定初始姿态 / No fixed pose saved');
    const job = await request('experiment/fixed-initial-return', {
      confirmed: true, request_id: 'fixed-initial-' + crypto.randomUUID(),
      profile_id: profile.id, speed_multiplier: Number($('exp-reset-speed').value)});
    fixedReturnJob = job.id;
    $('exp-fixed-return-result').textContent = '回位请求已提交，等待回执 / Return requested; awaiting receipt';
  });
  bind('exp-start', async () => {
    const arx = (state?.capabilities?.embodiment || '').startsWith('arx_');
    if (arx && !experiment.independent_reset_speed_supported)
      throw Error('请在当前实验结束后普通重载后台，加载默认 0.3 的独立复位速度 / Reload the console after the current run to enable independent reset speed');
    // The button itself is the authorization: no separate box to tick first.
    // Selected reference files are saved before the experiment starts.
    if (pendingReference) await uploadPendingReference();
    const wanted = $('exp-skills-pick').value;
    if (wanted !== (skillSet.active || '')) {
      renderSkills(await request('experiment/skills-select', {name: wanted}));
    }
    await request('experiment/start', {goal: $('exp-goal').value, criteria: $('exp-criteria').value,
      confirmed: true, speed_factor: Number($('exp-speed').value),
      ...(arx ? {reset_speed_multiplier: Number($('exp-reset-speed').value)} : {}),
      record_cameras: [...recordWanted]});
    if (selectedPreset) request('experiment/presets-use', {id: selectedPreset}).catch(() => {});
  });
  bind('exp-confirm', async () => {
    if (handBusy) throw Error('请等候夹爪操作反馈，整理好物品后再授权复位。 / Wait for gripper feedback and arrange the objects before authorizing reset.');
    await request('experiment/authorize-reset', {session_id: experiment.session_id, confirmed: true,
      note: $('exp-note').value, expected_attempt: experiment.attempts});
    $('exp-note').value = '';
  });
  bind('exp-unlock', () => request('unlock', {}));
  bind('exp-retry-review', () => request('experiment/retry-review', {session_id: experiment.session_id, expected_attempt: experiment.attempts}));
  bind('exp-retry-model', () => request('experiment/retry-model', {session_id: experiment.session_id,
    expected_attempt: experiment.attempts, request_id: experiment.model_failure?.request_id}));
  bind('exp-pause', () => request('experiment/pause', {session_id: experiment.session_id}));
  bind('exp-end', () => request('experiment/end', {session_id: experiment.session_id}));

  /* ------------------------------------------------------------ model settings */
  const PROVIDERS = {openai: 'ChatGPT / OpenAI-compatible', claude: 'Claude Messages'};
  const defaultBase = provider => provider === 'claude' ? 'https://api.anthropic.com/v1' : 'https://api.openai.com/v1';

  $('exp-test-api').onclick = async () => {
    if (!settings || !settings.api_test_supported || apiTestBusy) return;
    const button = $('exp-test-api'), output = $('exp-api-test-result');
    const profileId = settings.profile_id, profile = settings.profiles[profileId];
    apiTestBusy = true;
    button.disabled = true;
    const lightweight = settings.api_test_mode === 'cli_smoke_v1';
    const started = Date.now(), timeout = settings.api_test_timeout_s || 30;
    const showWaiting = () => {
      const elapsed = Math.floor((Date.now() - started) / 1000);
      output.textContent = `正在测试 / Testing: ${profile.name} · ${profile.model}…` +
        (lightweight ? `\n${elapsed} s · 最多等待 ${timeout} 秒 / Up to ${timeout} s` : '');
    };
    showWaiting();
    const timer = lightweight ? setInterval(showWaiting, 1000) : null;
    const details = {
      ok: lightweight ? '官方 CLI 已正常返回 / Official CLI replied successfully' :
        (settings.api_coding_agent_supported ? '官方 agent 读写、校验与提交流程通过 / Official agent read, write, validation and submission passed' : '网络、鉴权与模型响应通过 / Network, authentication and model response passed'),
      agent_codex_not_installed: '未安装官方 Codex CLI / Official Codex CLI is not installed',
      agent_claude_not_installed: '未安装官方 Claude Code CLI / Official Claude Code CLI is not installed',
      agent_cli_unavailable: '无法启动官方 agent / Cannot start official agent',
      agent_auth_failed: 'Agent API 鉴权失败 / Agent API authentication failed',
      agent_rate_limited: 'Agent API 额度或速率受限 / Agent API quota or rate limit reached',
      agent_endpoint_incompatible: '接口或 CLI 不兼容：Codex 需要 Responses，Claude Code 需要 Messages 工具调用 / Incompatible endpoint or CLI',
      agent_request_failed: '官方 agent 请求失败；未退回聊天接口 / Official agent request failed; no chat fallback',
      agent_request_timeout: '官方 agent 超时，进程已停止 / Official agent timed out and was stopped',
      agent_submission_missing: 'Agent 未通过工具提交结果 / Agent did not submit through the coding tool',
      agent_invalid_submission: 'Agent 提交结果无效 / Invalid agent submission',
      agent_unexpected_tool: 'Agent 返回未授权工具 / Agent returned an unauthorized tool',
      agent_incomplete: 'Agent 未完整结束 / Agent did not complete',
      model_request_timeout: '连接或响应超时 / Connection or response timed out',
      model_connection_failed: '网络连接失败，请检查 DNS、网络或代理 / Connection failed; check DNS, network or proxy',
      model_proxy_failed: '代理连接失败 / Proxy connection failed',
      model_tls_failed: 'TLS/证书验证失败 / TLS or certificate verification failed',
      model_stream_incomplete: '模型响应中断或未完整结束，请重试模型请求 / Model response incomplete; retry the model request',
      model_transport_failed: '请求传输失败 / Request transport failed',
      model_configuration_error_key_missing: '未配置 API key / API key missing',
      model_configuration_error_key_format: 'API key 格式错误 / Invalid API key format',
      model_configuration_error_model_missing: '未配置模型名称 / Model name missing',
      model_configuration_error_request_header: '请求头配置无效 / Invalid request header configuration',
      model_configuration_error_http_401: '鉴权失败（HTTP 401） / Authentication failed (HTTP 401)',
      model_configuration_error_http_403: '访问被拒绝（HTTP 403） / Access denied (HTTP 403)',
      invalid_model_json: '服务已响应，但响应格式不符合要求 / Service responded with an invalid format',
      unexpected_model_response: '服务已响应，但模型未返回预期测试结果 / Model response did not match the test',
      model_test_failed: '测试失败 / Test failed'
    };
    try {
      const result = await request('experiment/test-api', {profile_id: profileId});
      const http = /^model_request_failed_http_(\d+)$/.exec(result.code);
      const detail = details[result.code] || (http ? `服务返回 HTTP ${http[1]} / Service returned HTTP ${http[1]}` : result.code);
      output.textContent = `${result.ok ? '通过 / Passed' : '失败 / Failed'} · ${result.profile_name} · ${result.model} · ${(result.elapsed_ms / 1000).toFixed(1)} s\n${detail}`;
    } catch (error) {
      output.textContent = '测试未完成 / Test did not complete: ' + error.message;
    } finally {
      if (timer !== null) clearInterval(timer);
      apiTestBusy = false;
      button.disabled = !settings?.api_test_supported;
    }
  };

  function renderSettings() {
    if (!settings) return;
    const lightweight = settings.api_test_mode === 'cli_smoke_v1';
    $('exp-test-api').textContent = lightweight ? '快速测试当前 API / Quick API test' : '测试当前 API Agent / Test active API agent';
    $('exp-api-test-help').textContent = lightweight
      ? `测试已保存的默认 API 配置，修改后请先保存。官方 CLI 正常回复即通过，最多等待 ${settings.api_test_timeout_s || 30} 秒；会产生少量 API 费用。 / Tests the saved API profile with a short official CLI reply; save edits first. Waits up to ${settings.api_test_timeout_s || 30} s; incurs a small API charge.`
      : '当前后台仍使用旧版 API 测试流程，快速测试等待后台重载后启用。 / The backend still uses the previous API test; a reload is required for the quick test.';
    $('exp-test-api').disabled = apiTestBusy || !settings.api_test_supported;
    if (!settings.api_test_supported) $('exp-api-test-result').textContent =
      '新功能等待后台重启后启用 / Backend restart required to enable this feature';
    const mode = $('exp-mode').value;
    $('exp-codex-fields').hidden = mode !== 'codex';
    $('exp-api-fields').hidden = mode !== 'api';
    $('exp-api-key-env').disabled = !settings.api_key_env_editable;
    $('exp-api-connection').disabled = !settings.connection_mode_supported;
    $('exp-route-reload').hidden = !!settings.connection_mode_supported;
    $('exp-env-reload').hidden = !!settings.api_key_env_editable;
    const active = settings.profiles[settings.profile_id];
    const harness = settings.api_agent_harnesses?.[active?.provider];
    $('exp-agent-status').textContent = settings.api_coding_agent_supported
      ? `API 执行框架：${harness?.harness || '—'} · ${harness?.installed ? 'CLI 已安装 / installed' : 'CLI 未安装 / missing'}。通过测试后再开始实验 / Test the agent before starting an experiment.`
      : '官方 API coding agent 等待后台重载；当前后台仍使用原 API 路径 / Official API coding agents require a backend reload; the current backend still uses the previous API path.';
    $('exp-active-model').textContent = settings.mode === 'codex' ? '生效：Codex 额度 / Active: Codex plan'
      : settings.mode === 'fixture' ? '生效：Mock 软件模型 / Active: software fixture'
      : (settings.api_coding_agent_supported ? `API · ${harness?.harness || 'Coding agent'}: ` : '生效 API / Active API: ') + (active ? `${active.name} · ${active.model || '未设模型 / No model'}` : settings.profile_id);
    const host = $('exp-profile-list');
    host.replaceChildren();
    for (const [id, profile] of Object.entries(settings.profiles)) {
      const row = el('div', 'exp-profile');
      row.dataset.active = settings.mode === 'api' && id === settings.profile_id ? 'yes' : 'no';
      const main = el('div', 'exp-profile-main');
      main.append(el('strong', '', profile.name || '（未命名） / (unnamed)'),
        el('small', '', `${PROVIDERS[profile.provider] || profile.provider} · ${profile.model || '未设模型 / no model'} · ` +
          (settings.connection_mode_supported ? (profile.connection_mode === 'direct' ? '直连 / Direct · ' : '代理 / Proxy · ') : '') +
          (profile.key_saved ? '已存 key / key saved' : profile.environment_key_loaded ? '环境 key / env key' : '无 key / no key')));
      row.append(main);
      const edit = el('button', '', draft && draft.id === id ? '正在编辑 / Editing' : '编辑 / Edit');
      edit.type = 'button';
      edit.onclick = () => { loadDraft(id); };
      row.append(edit);
      const remove = el('button', 'danger', '删除 / Delete');
      remove.type = 'button';
      remove.onclick = () => deleteProfile(id, profile.name);
      row.append(remove);
      host.append(row);
    }
    $('exp-form').hidden = !draft;
    $('exp-form-title').textContent = draft && draft.id === null
      ? '新配置：填写名称后保存 / New profile — name it, then save'
      : '编辑配置 / Edit profile';
    renderModelControls();
  }

  function loadDraft(id) {
    const profile = settings.profiles[id];
    draft = {id};
    $('exp-profile-name').value = profile.name || '';
    $('exp-provider').value = profile.provider;
    $('exp-base-url').value = profile.base_url || '';
    $('exp-api-connection').value = profile.connection_mode || 'proxy';
    $('exp-api-model').value = profile.model || '';
    $('exp-api-reasoning').value = profile.reasoning || settings.reasoning || 'medium';
    $('exp-api-key').value = '';
    $('exp-api-key-env').value = profile.api_key_env || '';
    $('exp-clear-key').checked = false;
    $('exp-key-status').textContent = profile.key_saved ? '已保存 key；留空即保留 / Key saved; blank keeps it'
      : profile.environment_key_loaded ? '可用服务端环境 key / Server environment key available'
      : '尚无 key / No key stored';
    renderSettings();
  }

  async function loadSettings() {
    settings = await request('experiment/settings');
    $('exp-mode').value = settings.mode;
    $('exp-codex-model').value = settings.codex_model;
    $('exp-reasoning').value = settings.reasoning;
    if (draft && draft.id !== null && !settings.profiles[draft.id]) draft = null;
    if (!draft && settings.mode === 'api') loadDraft(settings.profile_id);
    else renderSettings();
  }

  async function deleteProfile(id, name) {
    const others = Object.keys(settings.profiles).filter(key => key !== id);
    if (!others.length) return notice('至少要保留一套配置 / Keep at least one profile');
    if (!confirm(`删除配置「${name}」？已保存的 key 一并删除，无法撤销。\nDelete the profile "${name}"? Its saved key goes with it and this cannot be undone.`)) return;
    notice('');
    try {
      settings = await request('experiment/delete-profile',
        {delete_profile_id: id, profile_id: id === settings.profile_id ? others[0] : settings.profile_id, confirmed: true});
      if (draft && draft.id === id) draft = null;
      await loadSettings();
      notice('已删除配置 / Profile deleted');
    } catch (error) { notice(error); }
  }

  $('exp-mode').onchange = () => {
    // Switching to API with nothing open would leave Save with no profile to
    // save; open the active profile so the form is visible and Save just works.
    if ($('exp-mode').value === 'api' && !draft && settings) loadDraft(settings.profile_id);
    else renderSettings();
  };
  $('exp-provider').onchange = () => {
    if (draft && draft.id === null) $('exp-base-url').value = defaultBase($('exp-provider').value);
  };
  $('exp-new-profile').onclick = () => {
    draft = {id: null};
    $('exp-profile-name').value = '';
    $('exp-provider').value = 'openai';
    $('exp-base-url').value = defaultBase('openai');
    $('exp-api-connection').value = 'proxy';
    $('exp-api-model').value = '';
    $('exp-api-reasoning').value = 'medium';
    $('exp-api-key').value = '';
    $('exp-api-key-env').value = '';
    $('exp-clear-key').checked = false;
    $('exp-key-status').textContent = '新配置不会复制其他配置的 key / A new profile never copies a saved key';
    renderSettings();
    $('exp-profile-name').focus();
  };
  $('exp-cancel-edit').onclick = async () => { draft = null; notice(''); await loadSettings(); };
  bind('exp-save-settings', async () => {
    const mode = $('exp-mode').value;
    const body = {mode, codex_model: $('exp-codex-model').value, reasoning: $('exp-reasoning').value};
    if (mode === 'api') {
      if (!draft) loadDraft(settings.profile_id);
      Object.assign(body, {provider: $('exp-provider').value, profile_name: $('exp-profile-name').value,
        profile_reasoning: $('exp-api-reasoning').value,
        profile: {base_url: $('exp-base-url').value, model: $('exp-api-model').value, api_key: $('exp-api-key').value},
        clear_key: $('exp-clear-key').checked},
        draft.id === null ? {create_profile: true} : {profile_id: draft.id});
      if (settings.connection_mode_supported) body.profile.connection_mode = $('exp-api-connection').value;
      if (settings.api_key_env_editable) body.profile.api_key_env = $('exp-api-key-env').value;
    }
    settings = await request('experiment/settings', body);
    draft = null;
    await loadSettings();
    notice('模型配置已保存 / Model settings saved');
  });

  /* --------------------------------------------------- what the agent receives */
  const PROMPT_ROWS = [
    ['task', '任务 / Task', '你填的目标和完成条件 / Your goal and completion criteria'],
    ['skills', '技能库 / Skill library', '你上传的参考资料 / Reference material you uploaded'],
    ['api', '可用接口 / Available API', '机器生成：24 个公开函数的签名与语义 / Machine-generated: signatures and semantics'],
    ['observation', '观测 / Observation', '机器生成：机器人状态与相机标定 / Machine-generated: robot state and calibration'],
    ['history', '历史 / History', '机器生成：此前每一版的程序与反馈 / Machine-generated: previous versions and feedback'],
    ['experiment', '实验进度与推荐速度 / Experiment & speed', '第几版、剩余次数、授权状态，以及你填的推荐速度 / Attempt, budget, authorization, and your recommended speed']
  ];

  async function loadPrompt() {
    const summary = $('exp-prompt-summary'), body = $('exp-prompt-body');
    body.replaceChildren();
    summary.textContent = '正在读取 / Loading…';
    try {
      // Before a run exists, preview the first message from what is in the form.
      const payload = experiment.session_id && experiment.initial ? {}
        : {goal: $('exp-goal').value, criteria: $('exp-criteria').value};
      const data = await request('experiment/preview', payload);
      const context = data.context || {};
      const images = (data.blocks || []).filter(b => b.type === 'image');
      summary.replaceChildren();
      summary.append(el('strong', '', `system ${data.system_chars} 字符 + user ${data.context_chars} 字符 + ${images.length} 张相机图像`),
        el('span', '', ' / system + user JSON + camera images'));
      const table = el('table', 'exp-table');
      for (const [key, label, note] of PROMPT_ROWS) {
        if (context[key] === undefined) continue;
        const row = document.createElement('tr');
        const size = JSON.stringify(context[key]).length;
        row.append(el('th', '', label), el('td', '', `${size} 字符 — ${note}`));
        table.append(row);
      }
      body.append(table);
      const yours = el('div', 'exp-prompt-yours');
      yours.append(el('span', '', '你填的部分，原样送出 / Your input, sent verbatim'),
        el('pre', '', (context.task || {}).language || '(empty)'));
      if (context.skills) yours.append(el('span', '', `技能库 / Skill library: ${context.skills.name} · ${context.skills.included}/${context.skills.file_count} 个文件`));
      body.append(yours);
      fold(body, 'system 消息全文 / Full system message', data.system);
      fold(body, 'user 消息 JSON 全文 / Full user JSON', context);
    } catch (error) {
      R.renderError(summary, error);
    }
  }
  $('exp-prompt-refresh').onclick = loadPrompt;

  /* ------------------------------------------------------------ saved cases */
  /* Selection is by NAME: each saved case is a named row you click. The name
     field is only used when saving, so picking and naming never share a box. */
  let presets = [], skillSet = {libraries: []}, selectedPreset = null, pendingReference = null, referenceFormBusy = false;

  const presetById = id => presets.find(p => p.id === id);
  const TEXT_SUFFIX = /\.(md|markdown|txt|py|json|ya?ml|rst|cfg|ini|toml)$/i;

  function currentMatches(preset) {
    return preset && preset.goal === $('exp-goal').value.trim()
      && preset.criteria === $('exp-criteria').value.trim()
      && (preset.skills || '') === chosenLibrary()
      && Number(preset.speed || 0.05) === Number($('exp-speed').value)
      && Number(preset.reset_speed_multiplier ?? 0.3) === Number($('exp-reset-speed').value)
      && (preset.record || '') === [...recordWanted].join(',');
  }

  function locked() {
    return referenceFormBusy || !['idle', 'completed', 'exhausted', 'stopped'].includes(experiment.status || 'idle')
      || Boolean(experiment.busy);
  }

  function renderPresets() {
    const host = $('exp-preset-list');
    const filter = $('exp-preset-search').value.trim().toLowerCase();
    const shown = presets.filter(p => !filter || p.name.toLowerCase().includes(filter)
      || (p.goal || '').toLowerCase().includes(filter));
    $('exp-preset-count').textContent = presets.length ? presets.length + ' 个 / saved' : '暂无 / none';
    $('exp-preset-box').hidden = false;
    host.replaceChildren();
    if (!presets.length) {
      host.append(el('p', 'exp-trail-hint', '还没有常用任务。填好上面三步后，在下方「存为常用任务」里命名保存。 / None yet — fill the three steps, then name and save it below.'));
    } else if (!shown.length) {
      host.append(el('p', 'exp-trail-hint', '没有匹配的常用任务 / No case matches that search'));
    }
    for (const preset of shown) {
      const row = el('div', 'exp-preset-row');
      row.dataset.active = preset.id === selectedPreset ? 'yes' : 'no';
      const main = el('button', 'exp-preset-main');
      main.type = 'button';
      main.disabled = locked();
      main.append(el('strong', '', preset.name),
        el('small', '', (preset.goal || '').slice(0, 70) + (preset.skills ? ' · 参考资料 ' + preset.skills : '')));
      main.onclick = () => applyPreset(preset);
      row.append(main);
      const drop = el('button', 'danger', '删除 / Delete');
      drop.type = 'button';
      drop.disabled = locked();
      drop.onclick = () => deletePreset(preset);
      row.append(drop);
      host.append(row);
    }
    const picked = presetById(selectedPreset);
    const named = $('exp-preset-name').value.trim();
    $('exp-preset-save').disabled = locked() || !named;
    $('exp-preset-save').textContent = named && presets.some(p => p.name === named) ? '更新 / Update' : '保存 / Save';
    $('exp-preset-state').textContent = !named ? '填名称后可保存 / Name it to save'
      : picked && !currentMatches(picked) ? `「${picked.name}」已被修改 / "${picked.name}" has unsaved edits` : '';
  }

  function applyPreset(preset) {
    selectedPreset = preset.id;
    $('exp-goal').value = preset.goal;
    $('exp-criteria').value = preset.criteria;
    $('exp-preset-name').value = preset.name;
    $('exp-speed').value = preset.speed || 0.05;
    $('exp-reset-speed').value = preset.reset_speed_multiplier ?? 0.3;
    recordWanted = new Set((preset.record || '').split(',').map(x => x.trim()).filter(Boolean));
    renderRecordCameras();
    pendingReference = null;
    if (preset.skills && (skillSet.libraries || []).some(l => l.name === preset.skills)) {
      $('exp-skills-pick').value = preset.skills;
    } else {
      $('exp-skills-pick').value = '';
    }
    renderSkillChoice();
    renderPresets();
    renderSpeedRecommendation();
  }

  async function deletePreset(preset) {
    if (!confirm(`删除常用任务「${preset.name}」？\n\nDelete the saved case "${preset.name}"?`)) return;
    try {
      presets = (await request('experiment/presets-delete', {id: preset.id, confirmed: true})).presets || [];
      if (selectedPreset === preset.id) selectedPreset = null;
      renderPresets();
    } catch (error) { notice(error); }
  }

  async function loadPresets() {
    try { presets = (await request('experiment/presets')).presets || []; renderPresets(); }
    catch (error) { notice(error); }
  }

  $('exp-preset-search').oninput = renderPresets;
  $('exp-preset-name').oninput = renderPresets;
  for (const id of ['exp-goal', 'exp-criteria', 'exp-speed', 'exp-reset-speed']) $(id).oninput = () => {
    renderPresets();
    renderSpeedRecommendation();
  };

  bind('exp-preset-save', async () => {
    const name = $('exp-preset-name').value.trim();
    if (!name) throw Error('先给这个任务起个名字 / Name this case first');
    if (pendingReference) await uploadPendingReference();
    presets = (await request('experiment/presets', {
      name, goal: $('exp-goal').value, criteria: $('exp-criteria').value,
      skills: chosenLibrary(), speed: Number($('exp-speed').value),
      ...(experiment.independent_reset_speed_supported ? {reset_speed_multiplier: Number($('exp-reset-speed').value)} : {}),
      record: [...recordWanted].join(',')})).presets || [];
    const saved = presets.find(p => p.name === name);
    selectedPreset = saved ? saved.id : null;
    renderPresets();
    notice('常用任务已保存 / Case saved');
  });

  /* ------------------------------------------------- reference material (Markdown or ZIP) */
  /* Selection is local until starting an experiment or saving a named case. */
  const chosenLibrary = () => pendingReference ? pendingReference.label : $('exp-skills-pick').value;

  function readZipEntries(bytes) {
    const view = new DataView(bytes.buffer), text = new TextDecoder();
    let eocd = -1;
    for (let i = bytes.length - 22; i >= 0 && i > bytes.length - 66000; i -= 1) {
      if (view.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
    }
    if (eocd < 0) throw Error('这不是一个有效的 zip 文件 / Not a valid zip file');
    let offset = view.getUint32(eocd + 16, true);
    const count = view.getUint16(eocd + 10, true), entries = [];
    for (let i = 0; i < count; i += 1) {
      if (view.getUint32(offset, true) !== 0x02014b50) break;
      const nameLength = view.getUint16(offset + 28, true);
      const extra = view.getUint16(offset + 30, true), comment = view.getUint16(offset + 32, true);
      const name = text.decode(bytes.subarray(offset + 46, offset + 46 + nameLength));
      entries.push({name, bytes: view.getUint32(offset + 24, true)});
      offset += 46 + nameLength + extra + comment;
    }
    return entries;
  }

  function markdownSelection(files) {
    if (!files.length) return null;
    return {label: files[0].name + (files.length > 1 ? ' +' + (files.length - 1) : ''),
      size: files.reduce((total, file) => total + file.size, 0),
      keep: files.map(file => ({name: file.name, bytes: file.size})), drop: [], files};
  }

  function removeMarkdownFile(name) {
    if (locked() || !pendingReference?.files) return;
    pendingReference = markdownSelection(pendingReference.files.filter(file => file.name !== name));
    renderSkillChoice();
    renderPresets();
  }

  function renderSkillChoice() {
    const preview = $('exp-skills-preview'), picker = $('exp-skills-pick');
    const scrollTop = preview.querySelector('.exp-skills-list')?.scrollTop || 0;
    $('exp-skills-drop').setAttribute('aria-disabled', String(locked()));
    $('exp-skills-choose').textContent = pendingReference?.files
      ? '继续添加 .md / Add more .md' : '选择 .md / .zip';
    // Pending files take precedence over the saved library selection below.
    // Keep that selection for Clear all, but do not display its stale label.
    picker.hidden = Boolean(pendingReference);
    picker.disabled = locked() || Boolean(pendingReference);
    $('exp-skills-choose').disabled = locked();
    preview.replaceChildren();
    if (pendingReference) {
      const head = el('div', 'exp-attach-chosen');
      head.append(el('strong', '', '已选择 / Chosen: ' + pendingReference.label),
        el('small', '', `${pendingReference.keep.length} 个文本文件将保存为参考资料，${pendingReference.drop.length} 个会被忽略 · ${Math.round(pendingReference.size / 1024)} KB`));
      const clear = el('button', 'quiet', '清空选择 / Clear all');
      clear.type = 'button';
      clear.disabled = locked();
      clear.onclick = () => { pendingReference = null; $('exp-skills-file').value = ''; renderSkillChoice(); renderPresets(); };
      head.append(clear);
      preview.append(head);
      const list = el('div', 'exp-skills-list');
      for (const entry of pendingReference.keep) {
        const row = el('div', 'exp-skill-row');
        row.append(el('strong', '', entry.name), el('small', '', entry.bytes + ' B'));
        if (pendingReference.files) {
          const remove = el('button', 'quiet exp-reference-remove', '移除 / Remove');
          remove.type = 'button';
          remove.disabled = locked();
          remove.setAttribute('aria-label', '移除 / Remove ' + entry.name);
          remove.onclick = () => removeMarkdownFile(entry.name);
          row.append(remove);
        }
        list.append(row);
      }
      for (const entry of pendingReference.drop.slice(0, 8)) {
        list.append(el('p', 'exp-skill-skipped', '将忽略 / Ignored: ' + entry.name));
      }
      preview.append(list);
      list.scrollTop = scrollTop;
      preview.append(el('p', 'exp-trail-hint', '开始实验或保存常用任务时上传；每轮模型输入最多 60 KiB，超出会标注截断 / Uploaded on Start or Save case; model reference context is limited to 60 KiB per turn, with truncation reported'));
      return;
    }
    const name = picker.value;
    const library = (skillSet.libraries || []).find(l => l.name === name);
    if (!library) {
      preview.append(el('p', 'exp-trail-hint', '本次不使用参考资料 / This run carries no reference material'));
      return;
    }
    preview.append(el('p', 'exp-records-path', `${library.file_count} 个文件 · ${Math.round((library.bytes || 0) / 1024)} KB · ${library.path}`));
    const list = el('div', 'exp-skills-list');
    for (const file of (library.files || []).slice(0, 40)) {
      const row = el('div', 'exp-skill-row');
      row.append(el('strong', '', file.title || file.file), el('small', '', file.file));
      list.append(row);
    }
    preview.append(list);
  }

  $('exp-skills-choose').onclick = () => $('exp-skills-file').click();
  $('exp-skills-pick').onchange = () => { pendingReference = null; renderSkillChoice(); renderPresets(); };
  $('exp-skills-file').onchange = async () => {
    const input = $('exp-skills-file');
    try { await addReferenceFiles(Array.from(input.files)); }
    finally { input.value = ''; }
  };
  const referenceDrop = $('exp-skills-drop');
  const referenceArea = $('exp-meta-attach');
  referenceDrop.ondragover = event => {
    event.preventDefault();
    event.dataTransfer.dropEffect = locked() ? 'none' : 'copy';
    referenceDrop.classList.toggle('is-dragover', !locked());
  };
  referenceDrop.ondragleave = event => {
    if (!referenceArea.contains(event.relatedTarget)) referenceDrop.classList.remove('is-dragover');
  };
  referenceDrop.ondrop = async event => {
    event.preventDefault();
    event.stopPropagation?.();
    referenceDrop.classList.remove('is-dragover');
    await addReferenceFiles(Array.from(event.dataTransfer.files));
  };
  // Dropping onto the picker, instructions or preview uses the same importer.
  for (const event of ['ondragover', 'ondragleave', 'ondrop']) referenceArea[event] = referenceDrop[event];

  async function addReferenceFiles(files) {
    if (!files.length || locked()) return;
    referenceFormBusy = true;
    renderControls();
    notice('');
    try {
      const first = files[0];
      const size = files.reduce((total, file) => total + file.size, 0);
      if (files.length === 1 && /\.zip$/i.test(first.name)) {
        if (pendingReference?.files) throw Error('已选 .md 文件；请先清空选择再改用 ZIP / Clear the Markdown selection before switching to ZIP');
        if (size > 8 * 1024 * 1024) throw Error('ZIP 最大 8 MiB / ZIP limit is 8 MiB');
        const bytes = new Uint8Array(await first.arrayBuffer());
        const entries = readZipEntries(bytes).filter(e => !e.name.endsWith('/'));
        const usable = e => TEXT_SUFFIX.test(e.name) && !e.name.split('/').some(p => p.startsWith('.')) && !e.name.startsWith('/') && !e.name.split('/').includes('..');
        const keep = entries.filter(usable), drop = entries.filter(e => !usable(e));
        if (!keep.length) throw Error('这个 ZIP 里没有可用的文本文件 / This ZIP has no usable text files');
        pendingReference = {label: first.name, size, keep, drop, bytes};
      } else {
        if (!files.every(f => /\.md$/i.test(f.name))) {
          throw Error('请选择一个 ZIP，或只选 .md 文件 / Choose one ZIP or only .md files');
        }
        if (pendingReference && !pendingReference.files) throw Error('已选 ZIP；请先清空选择再添加 .md / Clear the ZIP selection before adding Markdown');
        const combined = [...(pendingReference?.files || []), ...files];
        if (combined.reduce((total, file) => total + file.size, 0) > 24 * 1024 * 1024)
          throw Error('已选文件合计超过 24 MiB / Combined selection exceeds 24 MiB');
        const names = new Set();
        for (const file of combined) {
          if (file.name.startsWith('.') || /[\\/]/.test(file.name)) throw Error('无效文件名 / Invalid filename · ' + file.name);
          if (names.has(file.name)) throw Error('文件名重复，请先移除同名文件 / Duplicate filename; remove the existing file first · ' + file.name);
          if (file.size > 256 * 1024) throw Error('文件超过 256 KiB / File exceeds 256 KiB · ' + file.name);
          names.add(file.name);
        }
        pendingReference = markdownSelection(combined);
      }
    } catch (error) {
      notice(error.message);
    } finally {
      referenceFormBusy = false;
      renderControls();
    }
  }

  async function uploadPendingReference() {
    const selection = pendingReference;
    let body;
    if (selection.files) {
      const markdown = [];
      const decoder = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true});
      for (const file of selection.files) {
        const bytes = await file.arrayBuffer();
        let content;
        try { content = decoder.decode(bytes); }
        catch { throw Error('文件需要使用 UTF-8 编码 / Save the file as UTF-8 · ' + file.name); }
        markdown.push({name: file.name, content});
      }
      body = {markdown_files: markdown};
    } else {
      let binary = '';
      for (let i = 0; i < selection.bytes.length; i += 0x8000) {
        binary += String.fromCharCode.apply(null, selection.bytes.subarray(i, i + 0x8000));
      }
      body = {name: selection.label.replace(/\.zip$/i, ''), archive_base64: btoa(binary)};
    }
    const value = await request('experiment/skills', body);
    pendingReference = null;
    renderSkills(value, value.active);
  }

  /* -------------------------------------------------------- stored libraries */
  function renderSkills(value, chosen = $('exp-skills-pick').value) {
    skillSet = value;
    const picker = $('exp-skills-pick');
    picker.replaceChildren();
    const none = document.createElement('option');
    none.value = ''; none.textContent = '不使用参考资料 / No reference material';
    picker.append(none);
    for (const library of value.libraries || []) {
      const option = document.createElement('option');
      option.value = library.name;
      option.textContent = `${library.name} · ${library.file_count} 个文件`;
      picker.append(option);
    }
    const names = (value.libraries || []).map(l => l.name);
    picker.value = names.includes(chosen) ? chosen : (value.active || '');
    const state = $('exp-skills-state');
    if (state) state.textContent = value.installed
      ? `启用中 / Active · ${value.active} · ${value.file_count} 个文件` : '未启用 / None active';
    const host = $('exp-skills-libraries');
    if (host) {
      host.replaceChildren();
      if (!(value.libraries || []).length) {
        host.append(el('p', 'exp-trail-hint', '还没有保存过参考资料。在「开始实验」里选择 .md 文件或 ZIP。 / None saved yet — choose .md files or a ZIP in Start experiment.'));
      }
      for (const library of value.libraries || []) {
        const row = el('div', 'exp-profile');
        row.dataset.active = library.active ? 'yes' : 'no';
        const main = el('div', 'exp-profile-main');
        main.append(el('strong', '', library.name),
          el('small', '', `${library.file_count} 个文件 · ${Math.round((library.bytes || 0) / 1024)} KB · ${new Date((library.installed_s || 0) * 1000).toLocaleString()}`));
        row.append(main);
        const drop = el('button', 'danger', '删除 / Delete');
        drop.type = 'button';
        drop.onclick = async () => {
          if (!confirm(`删除参考资料「${library.name}」？\n\nDelete the reference material "${library.name}"?`)) return;
          try { renderSkills(await request('experiment/skills-remove', {confirmed: true, name: library.name})); }
          catch (error) { notice(error); }
        };
        row.append(drop);
        host.append(row);
      }
    }
    renderSkillChoice();
  }
  async function loadSkills() {
    try { renderSkills(await request('experiment/skills')); } catch (error) { notice(error); }
  }

  /* ------------------------------------------------------- recording toggles */
  let cameraNames = [], recordWanted = new Set();

  function renderRecordCameras() {
    const host = $('exp-record-cameras');
    host.replaceChildren();
    if (!cameraNames.length) {
      host.append(el('p', 'exp-trail-hint', '未检测到相机 / No cameras reported'));
      return;
    }
    for (const camera of cameraNames) for (const depth of [false, true]) {
      const name = depth ? camera + ':depth' : camera;
      const label = el('label', 'exp-check');
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = recordWanted.has(name);
      box.disabled = locked();
      box.onchange = () => {
        if (box.checked) recordWanted.add(name); else recordWanted.delete(name);
        renderPresets();
      };
      label.append(box, document.createTextNode(camera + (depth ? ' 深度 / Depth' : ' 彩色 / Color')));
      host.append(label);
    }
  }

  async function loadCameras() {
    try {
      const state = await request('state');
      const caps = state.capabilities || {};
      $('exp-unlock').hidden = caps.embodiment === 'arx_x5_2023_dual';
      cameraNames = caps.cameras || [];
      renderRecordCameras();
    } catch (error) { /* the control panel reports connection problems already */ }
  }

  /* ----------------------------------------------------------- record archive */
  function recordFacts(row) {
    const detail = row.record_summary;
    const facts = [];
    if (row.succeeded) {
      const versions = detail?.success_versions || [];
      const names = versions.map(version => {
        const match = /^v(\d+)$/.exec(version);
        return match ? `${version}（第 ${Number(match[1]) + 1} 版）` : version;
      });
      facts.push('成功版本 / Successful version: ' + (names.join('、') || (detail ? '未记录 / Not recorded' : '待加载新版后台 / Backend update pending')));
    }
    const reference = detail?.references;
    facts.push('参考资料 / References: ' + (reference?.status === 'present'
      ? '有 / Yes' + (reference.names?.length ? ' · ' + reference.names.join('、') : '')
      : reference?.status === 'absent' ? '无 / No' : detail ? '未记录 / Unknown' : '待加载新版后台 / Backend update pending'));
    if (!row.succeeded) {
      const reasons = {exhausted:`${row.attempts} 次尝试，额度耗尽 / Attempt budget exhausted`,
        stopped:'人工结束 / Ended by operator', interrupted:'实验中断 / Interrupted',
        error:'发生错误 / Error', completed:'AI 报告完成，但未记录成功版本 / AI reported complete; successful version not recorded', waiting_operator:'等待人工处理 / Waiting for operator',
        waiting_reset:'等待复位 / Waiting for reset', paused:'已暂停 / Paused'};
      const prefix = ['exhausted', 'stopped'].includes(row.status) ? '未完成原因 / Not completed: '
        : '当前状态 / Current status: ';
      facts.push(prefix + (reasons[row.status] || '实验进行中 / In progress'));
      const codes = {operator_ended_experiment:'', process_restarted_no_replay:'服务重启后保留记录，未自动续跑 / Preserved after restart; not resumed',
        operator_requested_device_recovery:'设备恢复导致中断 / Interrupted for device recovery',
        runtime_fault_or_unknown_outcome:'执行故障或动作结果未确认 / Execution fault or unverified outcome',
        initial_return_failed_or_unverified:'复位失败或结果未确认 / Reset failed or unverified',
        three_invalid_model_responses:'模型连续返回无效结果 / Repeated invalid model responses'};
      const reason = detail?.reason || '';
      if (reason) {
        const text = Object.prototype.hasOwnProperty.call(codes, reason) ? codes[reason] : reason;
        if (text) facts.push('具体原因 / Details: ' + text);
      }
    }
    return facts;
  }

  const RECORD_STATUS = {completed: 'AI 报告完成 / AI reported complete', exhausted: '额度用尽 / Budget exhausted',
    stopped: '人工结束 / Ended by operator', error: '出错 / Error', waiting_operator: '等待人工 / Waiting',
    waiting_reset: '等待复位 / Waiting for reset', interrupted: '重启中断 / Interrupted'};

  let recordRows = [], recordPicked = new Set();
  const recordLink = new URLSearchParams(window.location.search);
  const linkedRecord = /^[a-f0-9]{32}$/.test(recordLink.get('record') || '') ? recordLink.get('record') : null;
  const linkedVersion = /^v\d+$/.test(recordLink.get('version') || '') ? recordLink.get('version') : null;
  let linkedRecordScrolled = false;
  if (linkedRecord) {
    $('exp-records-search').value = linkedRecord;
    $('exp-records-card').open = true;
  }

  function filteredRecords() {
    const terms = $('exp-records-search').value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
    return recordRows.filter(row => {
      const text = [row.operator_summary, row.goal, row.criteria, row.session_id, ...recordFacts(row), ...(row.tags || [])].join(' ').toLocaleLowerCase();
      return terms.every(term => text.includes(term));
    });
  }

  function renderRecordBulk() {
    const count = recordPicked.size;
    $('exp-records-selected').textContent = count ? `已选 ${count} 条 / ${count} selected` : '未选择 / none selected';
    for (const id of ['exp-records-tag', 'exp-records-delete']) $(id).disabled = !count;
    const all = $('exp-records-all'), eligible = filteredRecords().filter(r => !r.locked);
    const picked = eligible.filter(r => recordPicked.has(r.session_id)).length;
    all.checked = eligible.length > 0 && picked === eligible.length;
    all.indeterminate = picked > 0 && picked < eligible.length;
  }

  function renderRecords() {
    const host = $('exp-records');
    host.replaceChildren();
    $('exp-records-path').textContent = recordRows.length
      ? '目录 / Directory: ' + recordRows[0].directory.replace(/\/[^/]+$/, '') : '';
    const visible = filteredRecords();
    if (!visible.length) {
      host.append(el('p', 'exp-trail-hint', recordRows.length ? '没有匹配的实验 / No matching experiments' : '尚无实验记录 / No records yet'));
      renderRecordBulk();
      return;
    }
    for (const row of visible) {
      const box = el('details', 'exp-record-row');
      box.dataset.success = row.succeeded ? 'yes' : 'no';
      const summary = el('summary');
      const pick = document.createElement('input');
      pick.type = 'checkbox';
      pick.className = 'exp-record-pick';
      pick.checked = recordPicked.has(row.session_id);
      pick.disabled = row.locked;
      if (row.locked) pick.title = '实验进行中，先结束才能删除 / Still running; end it before deleting';
      pick.onclick = event => {
        event.stopPropagation();
        if (pick.checked) recordPicked.add(row.session_id); else recordPicked.delete(row.session_id);
        renderRecordBulk();
      };
      summary.append(pick,
        el('span', 'exp-record-when', new Date((row.updated_s || 0) * 1000).toLocaleString()),
        el('span', `chat-tag ${row.succeeded ? '' : 'error'}`, row.succeeded ? '完成 / Complete' : '未完成 / Not complete'),
        el('span', 'exp-version-sum', row.goal || '(no goal)'));
      summary.append(el('span', 'exp-record-summary', row.operator_summary
        ? '实验者总结 / Operator summary: ' + row.operator_summary
        : '实验者总结：未填写 / No operator summary'));
      const facts = el('span', 'exp-record-facts');
      for (const fact of recordFacts(row)) facts.append(el('span', 'exp-record-fact', fact));
      summary.append(facts);
      for (const tag of row.tags || []) summary.append(el('span', 'exp-record-tag', tag));
      if ((row.videos || []).length) summary.append(el('span', 'exp-record-meta', '🎥 ' + row.videos.length));
      summary.append(el('span', 'exp-record-meta',
        `已用 ${row.attempts} 次 · ${row.versions} 版${row.record_summary?.programs != null ? ' · ' + row.record_summary.programs + ' 份代码' : ''} · ${RECORD_STATUS[row.status] || row.status}${row.synthetic ? ' · Mock' : ''}${row.active ? ' · 当前 / current' : ''}`));
      const body = el('div', 'exp-version-body');
      if (summaryTerminal(row)) body.append(summaryEditor(row));
      body.append(el('p', 'exp-records-path', '路径 / Path: ' + row.directory));
      const actions = el('div', 'actions');
      const open = el('button', '', '查看记录 / View record');
      open.type = 'button';
      open.onclick = async () => {
        open.disabled = true;
        try {
          const full = await request('experiment/record?id=' + encodeURIComponent(row.session_id));
          for (const version of full.versions || []) {
            const versionBox = el('details', 'exp-source');
            versionBox.dataset.recordVersion = version.version;
            if (row.session_id === linkedRecord) versionBox.open = true;
            versionBox.append(el('summary', '', version.version + ' · ' + (version.reason || '')),
              replayControls(version, full), replayReceipts(full, version.version));
            body.append(versionBox);
            if (version.programs) versionBox.append(programHistory(version));
            else appendProgramRecords(versionBox, version);
            for (const program of version.programs || [version]) {
            for (const [camera, video] of Object.entries(program.videos || {})) {
              const clip = el('div', 'exp-video');
              clip.append(el('strong', '', `${version.version}${program.program_id ? ' / ' + program.program_id : ''} · ${camera}`));
              if (video.written) {
                const player = document.createElement('video');
                player.controls = true;
                player.preload = 'none';
                player.src = `/api/hardware/experiment/video?session=${encodeURIComponent(row.session_id)}&file=${encodeURIComponent(video.file)}`;
                clip.append(player);
                clip.append(el('small', '', `${video.frames} 帧 · ${video.seconds}s · ${video.fps}fps`));
              } else {
                clip.append(el('small', 'chat-error', '未写入 / not written' + (video.error ? ' · ' + video.error : '')));
              }
              versionBox.append(clip);
            }
            }
          }
          fold(body, '完整记录 / Full record', full, true);
          renderReplayControls();
        } catch (error) { body.append(R.errorNode(error)); }
        finally { open.disabled = false; }
      };
      const download = el('a', 'exp-download', '导出 zip / Export zip');
      download.href = '/api/hardware/experiment/export?id=' + encodeURIComponent(row.session_id);
      download.download = row.session_id + '.zip';
      const drop = el('button', 'danger', '删除记录 / Delete record');
      drop.type = 'button';
      drop.onclick = async () => {
        if (!confirm(`删除这次实验的全部记录和图像？无法撤销。\n${row.goal}\n\nDelete this run's records and images? This cannot be undone.`)) return;
        drop.disabled = true;
        try { await request('experiment/records-delete', {id: row.session_id, confirmed: true}); await loadRecords(); }
        catch (error) { notice(error); drop.disabled = false; }
      };
      actions.append(open, download, drop);
      body.append(actions);
      box.append(summary, body);
      host.append(box);
      if (row.session_id === linkedRecord && $('exp-records-search').value === linkedRecord) {
        box.open = true;
        // This invokes only the archive GET above, never a replay/return action.
        open.onclick().then(() => {
          if (linkedRecordScrolled) return;
          document.querySelector('[data-panel="experiment-panel"]')?.click();
          const target = linkedVersion && body.querySelector(`[data-record-version="${linkedVersion}"]`);
          (target || box).scrollIntoView({block:'start'});
          linkedRecordScrolled = true;
        });
      }
    }
    renderRecordBulk();
  }

  async function loadRecords() {
    try {
      recordRows = (await request('experiment/records')).records || [];
      const live = new Set(recordRows.map(r => r.session_id));
      recordPicked = new Set([...recordPicked].filter(id => live.has(id)));
      renderRecords();
    } catch (error) { $('exp-records').replaceChildren(R.errorNode(error)); }
  }

  $('exp-records-all').onchange = () => {
    // Never select a run that is still in progress; it cannot be deleted.
    recordPicked = $('exp-records-all').checked
      ? new Set(filteredRecords().filter(r => !r.locked).map(r => r.session_id)) : new Set();
    renderRecords();
  };
  bind('exp-records-tag', async () => {
    const tags = $('exp-records-tags').value.split(',').map(t => t.trim()).filter(Boolean);
    recordRows = (await request('experiment/records-tag',
      {ids: [...recordPicked], tags, confirmed: true})).records || [];
    renderRecords();
    notice(tags.length ? '标签已更新 / Tags applied' : '标签已清除 / Tags cleared');
  });
  bind('exp-records-delete', async () => {
    const ids = [...recordPicked];
    if (!confirm(`删除所选 ${ids.length} 条实验记录及其图像和录像？无法撤销。\n\nDelete ${ids.length} selected runs with their images and videos? This cannot be undone.`)) return;
    recordRows = (await request('experiment/records-delete-many', {ids, confirmed: true})).records || [];
    recordPicked = new Set();
    renderRecords();
    notice(`已删除 ${ids.length} 条记录 / Deleted ${ids.length} records`);
  });
  $('exp-records-refresh').onclick = loadRecords;
  $('exp-records-search').oninput = () => { recordPicked.clear(); renderRecords(); };

  /* ---------------------------------------------------------------------- poll */
  async function refresh() {
    if (refreshing) return;
    refreshing = true;
    try {
      const next = await request('experiment/state');
      setExperimentGripperLock(next);
      replayStateReady = true;
      const changed = next.session_id !== experiment.session_id;
      if (changed) {
        $('exp-versions').replaceChildren();
        shown = 0;
        if (next.goal) $('exp-goal').value = next.goal;
        if (next.criteria) $('exp-criteria').value = next.criteria;
      }
      const settled = experiment.busy && !next.busy;
      const ended = summaryTerminal(next) && !summaryTerminal(experiment);
      experiment = next;
      render();
      // A finished run is a new archive entry; refresh the list once, not per poll.
      if (changed || settled || ended) loadRecords();
    } catch (error) {
      setExperimentGripperLock(null);
      replayStateReady = false; renderReplayControls(); renderResetOnlyControls(); renderInitializationRetry(); throw error;
    } finally { refreshing = false; }
  }

  for (const link of document.querySelectorAll('.exp-layout a[href^="#"]')) {
    link.addEventListener('click', event => {
      const target = document.getElementById(link.getAttribute('href').slice(1));
      if (!target) return;
      event.preventDefault();
      if (target.tagName === 'DETAILS') target.open = true;
      target.scrollIntoView({block:'start', behavior:'smooth'});
    });
  }

  buildFlow();
  window.addEventListener('resize', sizeWorkspace);
  render();
  loadSettings().catch(error => notice(error));
  loadPresets();
  loadSkills();
  loadCameras();
  loadRecords();
  refresh().catch(error => notice(error));
  setInterval(() => {
    if (!$('experiment-panel').hidden) refresh().catch(error => { R.renderError($('exp-now-detail'), error); });
  }, 1200);
})();
