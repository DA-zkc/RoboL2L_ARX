const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../robol2l_deploy/web/experiment.js'), 'utf8');
const nodes = {};
const context = vm.createContext({
  $: id => nodes[id] ||= {},
  experiment: {status: 'idle'}, state: {capabilities: {busy: false}},
});
vm.runInContext(source.slice(source.indexOf('  let fixedReturnJob = null;'), source.indexOf('  function bind(id, fn)')), context);
const render = () => vm.runInContext('renderFixedInitial()', context);
render();
assert.equal(nodes['exp-fixed-return'].disabled, true);
assert.equal(nodes['exp-gripper-reset-loading'].hidden, false);
context.experiment.gripper_reset_supported = true;
context.experiment.fixed_initial_pose = {id: 'pose', saved_at: 1,
  robot_state: {joint_positions: {left: [0, .1], right: [.2, .3]}}};
render();
assert.equal(nodes['exp-fixed-return'].disabled, false);
assert.match(nodes['exp-fixed-initial-state'].textContent, /right: \[0.20000, 0.30000\]/);
context.experiment.status = 'waiting_reset'; render();
assert.equal(nodes['exp-fixed-save'].disabled, true);
assert.equal(nodes['exp-fixed-return'].disabled, true);
vm.runInContext("fixedReturnJob = 'job'", context);
context.state.jobs = {job: {status: 'completed', result: {result: {ok: false, error: {message: 'failure'}}}}};
render(); assert.match(nodes['exp-fixed-return-result'].textContent, /Return unsuccessful/);
context.state.jobs.job.result.result.ok = true;
render(); assert.match(nodes['exp-fixed-return-result'].textContent, /check the physical pose/);
console.log('Fixed-pose status, active-run controls and return receipts passed');

const html = fs.readFileSync(path.join(__dirname, '../robol2l_deploy/web/index.html'), 'utf8');
for (const side of ['left', 'right']) assert.ok(html.includes('data-release-arm="' + side + '" data-release-feedback="exp-reset-gripper-feedback"'));
assert.equal(nodes['exp-gripper-reset-loading'].hidden, true);
console.log('Both independent release buttons and old-backend warning preserved');
