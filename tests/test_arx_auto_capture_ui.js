const fs = require('node:fs'), assert = require('node:assert/strict');
const html = fs.readFileSync('robol2l_deploy/web/calibration.html','utf8');
const js = fs.readFileSync('robol2l_deploy/web/calibration.js','utf8');
assert.match(html, /id="capture"/);
assert.doesNotMatch(html + js, /auto-start|auto-capture-start|release-and-capture/);
console.log('Legacy calibration exposes only explicit sample capture.');
