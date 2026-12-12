'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const os = require('node:os');
const fs = require('node:fs');
const crypto = require('node:crypto');
const path = require('node:path');
const file = path.resolve(__dirname, '../main.js');
const imports = require('node:module').createRequire(file);

function sandbox(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mg-installer-'));
  t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
  const context = vm.createContext({
    Buffer, console, process: {env: {}, platform: 'darwin', arch: 'arm64'},
    require: n => n === 'electron' ? {app: {getPath: () => dir}, shell: {openPath: async () => ''}} : imports(n)
  });
  const code = fs.readFileSync(file, 'utf8');
  vm.runInContext(code.slice(0, code.indexOf('app.commandLine.appendSwitch')), context);
  const body = Buffer.from('candidate');
  const current = require('../package.json').version;
  const match = /^(.*-alpha\.)(\d+)$/.exec(current);
  const version = match ? match[1] + String(Number(match[2]) + 1) : current.replace(/\d+$/, n => String(Number(n) + 1));
  const inst = {tag: 'v' + version, asset: 'MedGas2-mac.dmg', version,
    sha256: crypto.createHash('sha256').update(body).digest('hex')};
  context.readFeed = async () => ({app: {latest: version, installers: {'darwin-arm64': inst}}});
  context.ghFetch = async route => route.includes('/tags/') ?
    {json: async () => ({assets: [{name: inst.asset, id: 10}]})} : new Response(body);
  return {dir, inst, context};
}

test('reject missing, wrong or outdated installer metadata before downloading', async t => {
  for (const change of [{sha256: ''}, {version: '2.0.0-alpha.8'}, {asset: '../other.dmg'}]) {
    const {inst, context} = sandbox(t);
    Object.assign(inst, change);
    assert.equal((await context.downloadAppUpdate()).error, 'no-installer');
  }
});
test('a bad digest cannot destroy an existing copy or leave a partial file', async t => {
  const {dir, inst, context} = sandbox(t);
  const old = path.join(dir, inst.asset);
  fs.writeFileSync(old, 'original');
  inst.sha256 = '1'.repeat(64);
  assert.equal((await context.downloadAppUpdate()).ok, false);
  assert.equal(fs.readFileSync(old, 'utf8'), 'original');
  assert.deepEqual(fs.readdirSync(dir), [inst.asset]);
});
test('verified bytes are published only after a successful check', async t => {
  const {context} = sandbox(t);
  const r = await context.downloadAppUpdate();
  assert.ok(r.ok, r.detail);
  assert.equal(fs.readFileSync(r.file, 'utf8'), 'candidate');
});
