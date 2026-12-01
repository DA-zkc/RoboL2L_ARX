// Execute the actual independent stop widget without a browser or hardware.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('robol2l_deploy/web/emergency-stop.js', 'utf8');
const nodes = {};
const node = id => nodes[id] ||= {disabled: id === 'software-stop', hidden: false, dataset: {},
  listeners: {}, setAttribute() {}, addEventListener(type, fn) { this.listeners[type] = fn; }};
let keyboard, timer, requests = [], confirmed = 0, fail = false;
let state = {supported: true, latched: false, session_id: 's'};
const ctx = vm.createContext({
  AbortController, setTimeout, clearTimeout,
  document: {createElement: () => node('bar'), body: {append() {}}, getElementById: node,
    addEventListener(type, fn) { if (type === 'keydown') keyboard = fn; }},
  window: {confirm() { confirmed++; return true; }},
  setInterval(fn) { timer = fn; },
  fetch: async (url, options) => {
    requests.push([url, options]);
    if (fail) throw Error('network lost');
    if (options?.method === 'POST' && !url.endsWith('/release')) state = {supported: true, latched: true,
      receipt: {request_id: 'stop1', targets_accepted: true}};
    if (url.endsWith('/release')) state = {supported: true, latched: false};
    return {ok: true, json: async () => state};
  }
});
const tick = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  vm.runInContext(source, ctx); await tick();
  assert.equal(node('software-stop').disabled, false);
  assert.equal(node('software-stop-indicator').textContent, '就绪');
  assert.notEqual(node('software-stop-details').open, true);
  await node('software-stop').listeners.click();
  assert.equal(confirmed, 0, 'stop must never open a confirmation dialog');
  assert.equal(node('software-stop-details').open, true);
  assert.equal(requests.at(-1)[1].headers['X-Session-Id'], 's');
  assert.match(node('software-stop-status').textContent, /请确认实物已停/);
  assert.equal(node('software-stop-release').hidden, false);
  await node('software-stop-release').listeners.click();
  assert.equal(confirmed, 1);
  assert.deepEqual(JSON.parse(requests.at(-1)[1].body), {confirmed:true, expected_stop_id:'stop1'});
  assert.match(node('software-stop-status').textContent, /仍暂停且运动关闭/);
  let prevented = false;
  keyboard({key:'Escape', repeat:false, preventDefault() { prevented = true; }});
  await tick(); assert.equal(prevented, true);
  fail = true;
  await node('software-stop').listeners.click();
  assert.match(node('software-stop-status').textContent, /停止未确认/);
  assert.equal(node('software-stop-indicator').textContent, '未确认');
  assert.equal(node('software-stop').disabled, false, 'allow an explicit retry after lost connection');
  fail = false; state = {supported:false, latched:false}; await timer();
  assert.equal(node('software-stop').disabled, true);
  console.log('Software stop UI: click, Esc, no confirmation, explicit release, stale owner, network loss passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
