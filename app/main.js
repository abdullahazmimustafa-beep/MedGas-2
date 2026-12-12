// MedGas Desktop: main process. Owns the agent key, the bundles, the projects and the engine child process.
// The renderer never sees the key and never touches the file system directly (see preload.js).
'use strict';
const { app, BrowserWindow, ipcMain, dialog, shell, safeStorage, net } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');

const APP_VERSION = require('./package.json').version;
const { currentDrawing } = require('./lib/drawing');
const { runDetails, copyName } = require('./lib/results');
const { nextStep, afterQuestions, drawStart, repairable } = require('./lib/chain');
const AN = require('./lib/answers');
const LS = require('./lib/learning');
const { buildHtml } = require('./lib/problemsPdf');
const DEC = require('./lib/decisions');
const TK = require('./lib/takeoff');
const { bedCount } = require('./renderer/inputs');
const TR = require('./lib/takeoffRun');
const MODELS = ['claude-fable-5-2', 'claude-opus-5-5', 'claude-sonnet-5-5'];
const UNITS = ['mm', 'cm', 'm'];
const REPAIR_MODEL = 'claude-opus-5-5';
const UPDATE_REPO = 'abdullahazmimustafa-beep/MedGas-2';   // private repository that holds the update feed

let win = null;
const savedCopies = new Set();   // copies saved through the save dialog in this session
const savedFrom = new Map();     // run file -> where its copy was saved (the edited file usually comes back from there)
let job = null;          // {child, projectId, runId, started, outDir, timer}
let memoryKey = null;    // only when the OS key store is unavailable: kept for this session, never written
let memoryToken = null;  // same, for the read-only token of the update repository

// ---------- locations ----------
const dataDir = () => (process.env.MEDGAS_DATA_DIR || app.getPath('userData'));
const dir = (...p) => { const d = path.join(dataDir(), ...p); fs.mkdirSync(d, { recursive: true }); return d; };
const bundlesDir = () => dir('bundles');
const projectsDir = () => dir('projects');
const runnerDir = () => path.join(app.getAppPath(), 'runner');
function pythonPath() {
  if (process.env.MEDGAS_PYTHON) return process.env.MEDGAS_PYTHON;
  const base = path.join(process.resourcesPath, 'python');
  return process.platform === 'win32' ? path.join(base, 'python.exe') : path.join(base, 'bin', 'python3');
}
function childEnv(extra) {
  const env = Object.assign({}, process.env, {
    PYTHONDONTWRITEBYTECODE: '1', PYTHONNOUSERSITE: '1', PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1',
    MPLCONFIGDIR: dir('cache', 'matplotlib'), MPLBACKEND: 'Agg',
  }, extra || {});
  if (!extra || !extra.ANTHROPIC_API_KEY) delete env.ANTHROPIC_API_KEY;   // only a job that uses the agent gets the key
  return env;
}

// ---------- small helpers ----------
const readJson = (f, fallback) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return fallback; } };
const writeJson = (f, o) => fs.writeFileSync(f, JSON.stringify(o, null, 1), 'utf8');
const safeId = (s) => /^[A-Za-z0-9_.\-]+$/.test(String(s || '')) && !String(s).includes('..');
function inside(root, p) { const r = path.resolve(root) + path.sep; return (path.resolve(p) + path.sep).startsWith(r); }

function runPython(script, args, env) {
  return new Promise((resolve) => {
    let out = '', err = '';
    let child;
    try { child = spawn(pythonPath(), ['-B', path.join(runnerDir(), script), ...args], { env: childEnv(env), windowsHide: true }); }
    catch (e) { return resolve({ ok: false, error: 'Python could not be started: ' + e.message }); }
    child.stdout.on('data', (d) => { out += d; });
    child.stderr.on('data', (d) => { err += d; });
    child.on('error', (e) => resolve({ ok: false, error: 'Python could not be started: ' + e.message }));
    child.on('close', () => {
      const line = out.trim().split('\n').pop() || '';
      try { resolve(JSON.parse(line)); }
      catch (e) { resolve({ ok: false, error: (err.trim().split('\n').pop() || 'no answer from Python') }); }
    });
  });
}

// ---------- settings and key ----------
const settingsFile = () => path.join(dataDir(), 'settings.json');
const keyFile = () => path.join(dataDir(), 'agent-key.bin');
function getSettings() {
  const s = readJson(settingsFile(), {});
  return { model: s.model || MODELS[0], defaultBundle: s.defaultBundle || null, rulesAcknowledged: s.rulesAcknowledged || {} };
}
function setSettings(patch) { const s = Object.assign(getSettings(), patch); writeJson(settingsFile(), s); return s; }
function canStoreKey() { try { return safeStorage.isEncryptionAvailable(); } catch (e) { return false; } }
function hasKey() { return !!memoryKey || fs.existsSync(keyFile()); }
function loadKey() {
  if (memoryKey) return memoryKey;
  try { return safeStorage.decryptString(fs.readFileSync(keyFile())); } catch (e) { return null; }
}
function saveKey(key) {
  key = String(key || '').trim();
  if (key.length < 20 || /\s/.test(key)) return { ok: false, error: 'bad-key' };
  if (canStoreKey()) { fs.writeFileSync(keyFile(), safeStorage.encryptString(key)); memoryKey = null; return { ok: true, stored: 'keychain' }; }
  memoryKey = key;
  return { ok: true, stored: 'session' };
}
function clearKey() { memoryKey = null; try { fs.unlinkSync(keyFile()); } catch (e) { /* none stored */ } return { ok: true }; }

// ---------- updates (private GitHub repository, read-only token) ----------
const tokenFile = () => path.join(dataDir(), 'updates-token.bin');
function hasToken() { return !!memoryToken || fs.existsSync(tokenFile()); }
function loadToken() {
  if (memoryToken) return memoryToken;
  try { return safeStorage.decryptString(fs.readFileSync(tokenFile())); } catch (e) { return null; }
}
function saveToken(token) {
  token = String(token || '').trim();
  if (token.length < 20 || /\s/.test(token)) return { ok: false, error: 'bad-token' };
  if (canStoreKey()) { fs.writeFileSync(tokenFile(), safeStorage.encryptString(token)); memoryToken = null; return { ok: true, stored: 'keychain' }; }
  memoryToken = token;
  return { ok: true, stored: 'session' };
}
function clearToken() { memoryToken = null; try { fs.unlinkSync(tokenFile()); } catch (e) { /* none stored */ } return { ok: true }; }
const feedBase = () => (process.env.MEDGAS_FEED_BASE || 'https://api.github.com');
class UpdateError extends Error { constructor(code, detail) { super(detail || code); this.code = code; } }
async function ghFetch(pathname, accept) {
  const token = loadToken();
  if (!token) throw new UpdateError('no-token');
  let r;
  try {
    r = await net.fetch(feedBase() + pathname, { headers: { Authorization: 'Bearer ' + token, Accept: accept || 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'MedGas-2/' + APP_VERSION } });
  } catch (e) { throw new UpdateError('offline', e.message); }
  if (r.status === 401) throw new UpdateError('token-rejected');
  if (r.status === 403 || r.status === 404) throw new UpdateError('no-access', 'HTTP ' + r.status + ' ' + pathname);
  if (!r.ok) throw new UpdateError('server', 'HTTP ' + r.status);
  return r;
}
// A repository file, byte-exact: the contents entry gives the blob id, the blob API gives the bytes (base64).
async function repoFile(file) {
  if (!/^[A-Za-z0-9_.\-]+(\/[A-Za-z0-9_.\-]+)*$/.test(file) || file.includes('..')) throw new UpdateError('feed', 'bad path ' + file);
  const meta = await (await ghFetch(`/repos/${UPDATE_REPO}/contents/${file}?ref=main`)).json();
  if (!meta || !meta.sha) throw new UpdateError('feed', 'no such file ' + file);
  const blob = await (await ghFetch(`/repos/${UPDATE_REPO}/git/blobs/${meta.sha}`)).json();
  return Buffer.from(String(blob.content || ''), 'base64');
}
const sha256 = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
const { newer } = require('./lib/version');                  // is version a newer than b (dotted, pre-releases below the release)
const ENG = require('./renderer/engines.js');               // experimental flags of the feed, default engine, a project's engine
// the feed's flags per engine (experimental) as of the last feed read: the engine lists and the default use them
const engineFlagsFile = () => path.join(dataDir(), 'engine-flags.json');
function saveEngineFlags(feed) { try { writeJson(engineFlagsFile(), ENG.flagsFromFeed(feed)); } catch (e) { /* the lists then show no flags */ } }
async function readFeed() {
  let feed;
  try { feed = JSON.parse((await repoFile('updates.json')).toString('utf8')); } catch (e) { if (e instanceof UpdateError) throw e; throw new UpdateError('feed', 'updates.json is not valid JSON'); }
  if (!feed || feed.format !== 'medgas-updates/1' || !Array.isArray(feed.bundles)) throw new UpdateError('feed', 'unknown feed format');
  saveEngineFlags(feed);                              // every feed read refreshes the engines' experimental flags
  return feed;
}
const platformKey = () => `${process.platform}-${process.arch}`;
function validInstaller(inst, latest) {
  return !!(inst && safeId(inst.tag) && safeId(inst.asset) && inst.version === latest &&
    newer(String(latest), APP_VERSION) && /^[a-f0-9]{64}$/.test(inst.sha256 || ''));
}
async function checkUpdates() {
  if (job) return { ok: false, error: 'busy' };
  try {
    const feed = await readFeed();
    const have = await listBundles();
    const results = [];
    const all = feed.bundles.concat(Array.isArray(feed.more_bundles) ? feed.more_bundles : []);
    for (const b of all) {
      if (b.min_app && newer(String(b.min_app), APP_VERSION)) { results.push({ name: String(b.name), version: String(b.version), status: 'needs-app', error: 'needs application ' + b.min_app }); continue; }
      if (!safeId(b.name) || !safeId(b.version) || !/^bundles\/[A-Za-z0-9_.\-]+\.zip$/.test(String(b.file))) { results.push({ name: String(b.name), version: String(b.version), status: 'failed', error: 'bad feed entry' }); continue; }
      if (findBundle(have, b.name, b.version)) continue;
      try {
        const buf = await repoFile(b.file);
        if (buf.length !== b.bytes || sha256(buf) !== b.sha256) throw new Error('the downloaded file does not match the published SHA-256');
        const tmp = path.join(dir('cache', 'downloads'), path.basename(b.file));
        fs.writeFileSync(tmp, buf);
        const r = await installBundle(tmp);
        results.push(r.ok ? { name: b.name, version: b.version, status: 'installed', notes: b.notes || '' } : { name: b.name, version: b.version, status: 'failed', error: r.error });
      } catch (e) { results.push({ name: b.name, version: b.version, status: 'failed', error: e.message }); }
    }
    const latest = feed.app && feed.app.latest;
    const inst = feed.app && feed.app.installers && feed.app.installers[platformKey()];
    return { ok: true, bundles: results, app: { current: APP_VERSION, latest: latest || APP_VERSION, newer: !!latest && newer(latest, APP_VERSION),
      installer: validInstaller(inst, latest), notes: (feed.app && feed.app.notes) || '' } };
  } catch (e) { return { ok: false, error: e.code || 'server', detail: e.message }; }
}
async function downloadAppUpdate() {
  try {
    const feed = await readFeed();
    const inst = feed.app && feed.app.installers && feed.app.installers[platformKey()];
    if (!validInstaller(inst, feed.app.latest)) return { ok: false, error: 'no-installer' };
    const rel = await (await ghFetch(`/repos/${UPDATE_REPO}/releases/tags/${encodeURIComponent(inst.tag)}`)).json();
    const asset = (rel.assets || []).find((a) => a.name === inst.asset);
    if (!asset) return { ok: false, error: 'no-installer' };
    const r = await ghFetch(`/repos/${UPDATE_REPO}/releases/assets/${asset.id}`, 'application/octet-stream');
    fs.mkdirSync(app.getPath('downloads'), { recursive: true });
    const folder = app.getPath('downloads');
    const part = fs.mkdtempSync(path.join(folder, '.medgas-update-'));
    const tmp = path.join(part, 'download');
    let dest = path.join(folder, inst.asset);
    try {
      const hash = crypto.createHash('sha256');
      const out = await fs.promises.open(tmp, 'wx');
      try {
        const reader = r.body.getReader();
        for (;;) {
          const {done, value} = await reader.read();
          if (done) break;
          hash.update(value);
          await out.writeFile(Buffer.from(value));
        }
        await out.sync();
      } finally { await out.close(); }
      if (hash.digest('hex') !== inst.sha256) return {ok: false, error: 'server', detail: 'the installer does not match the published SHA-256'};
      // Publish verified bytes atomically. Keep any file that already occupies the requested name.
      for (let i = 1; ; i++) {
        try { fs.linkSync(tmp, dest); break; }
        catch (e) {
          if (e.code !== 'EEXIST') throw e;
          const ext = path.extname(inst.asset);
          dest = path.join(folder, path.basename(inst.asset, ext) + '-' + i + ext);
        }
      }
    } finally { fs.rmSync(part, {recursive: true, force: true}); }
    const err = await shell.openPath(dest);
    return { ok: true, file: dest, opened: !err };
  } catch (e) { return { ok: false, error: e.code || 'server', detail: e.message }; }
}

// ---------- bundles ----------
async function listBundles() { const r = await runPython('bundle.py', ['list', bundlesDir()]); return r.ok ? r.bundles : []; }
async function installBundle(zip) { return runPython('bundle.py', ['install', zip, bundlesDir()]); }
async function firstRunBundles() {
  const shipped = path.join(process.resourcesPath || '', 'bundles');
  if (!fs.existsSync(shipped)) return;
  const have = await listBundles();
  // every package shipped with this application is installed once, beside whatever is already there
  const done = readJson(path.join(dataDir(), 'shipped-installed.json'), {});
  for (const f of fs.readdirSync(shipped).filter((n) => n.toLowerCase().endsWith('.zip')).sort()) {
    if (done[f] === APP_VERSION && have.length) continue;
    const r = await installBundle(path.join(shipped, f));
    if (r.ok) done[f] = APP_VERSION;
  }
  writeJson(path.join(dataDir(), 'shipped-installed.json'), done);
}
function findBundle(bundles, name, version) { return bundles.find((b) => b.name === name && b.version === version); }

// ---------- projects ----------
function projectDir(id) { if (!safeId(id)) throw new Error('bad project id'); return path.join(projectsDir(), id); }
function listProjects() {
  return fs.readdirSync(projectsDir()).map((id) => readJson(path.join(projectsDir(), id, 'project.json'), null))
    .filter(Boolean).sort((a, b) => String(b.created).localeCompare(String(a.created)));
}
function getProject(id) {
  const p = readJson(path.join(projectDir(id), 'project.json'), null);
  if (!p) return null;
  const runsDir = path.join(projectDir(id), 'runs');
  p.runs = fs.existsSync(runsDir) ? fs.readdirSync(runsDir).sort().reverse().map((rid) => {
    const d = path.join(runsDir, rid);
    return { id: rid, meta: readJson(path.join(d, 'run.json'), {}), result: readJson(path.join(d, 'out', 'job-result.json'), null) };
  }) : [];
  return p;
}
function createProject({ name, drawing, unit, beds, mode, bundle }) {
  if (!UNITS.includes(unit)) return { ok: false, error: 'unit' };
  beds = bedCount(beds);
  if (beds === undefined) return { ok: false, error: 'beds' };
  if (typeof drawing !== 'string' || !fs.existsSync(drawing) || !fs.statSync(drawing).isFile() || path.extname(drawing).toLowerCase() !== '.dxf') return { ok: false, error: 'dxf' };
  const stamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
  // Reserve the directory atomically, including concurrent creates with the same timestamp.
  let id, d;
  for (let i = 1; ; i++) {
    id = 'P' + stamp + (i > 1 ? '-' + i : '');
    d = projectDir(id);
    try { fs.mkdirSync(d); break; }
    catch (err) { if (err.code !== 'EEXIST') throw err; }
  }
  fs.mkdirSync(path.join(d, 'input'));
  const copy = path.join(d, 'input', path.basename(drawing));
  fs.copyFileSync(drawing, copy);                     // the engineer's own file is never opened for writing
  const p = { id, name: String(name || path.basename(drawing, '.dxf')).slice(0, 120), created: new Date().toISOString(),
    drawing: copy, original: drawing, unit, beds };
  if (bundle && safeId(bundle.name) && safeId(bundle.version)) p.bundle = { name: String(bundle.name), version: String(bundle.version) };   // the engine it was created with: kept for its runs
  if (mode === 'legend') p.mode = 'legend';           // engine 5.0: the drawing is run in legend mode (its draws ask the legend questions)
  writeJson(path.join(d, 'project.json'), p);
  return { ok: true, project: p };
}

// ---------- jobs ----------
// Runs made before 0.3.2 did not record their drawing: they were all made from the copy taken when the project was created.
function firstCopy(projectId, p) { const f = path.join(projectDir(projectId), 'input', path.basename(p.drawing)); return fs.existsSync(f) ? f : p.drawing; }
function stageOf(outDir) {
  const has = (n) => fs.existsSync(path.join(outDir, n));
  let files = [];
  try { files = fs.readdirSync(outDir); } catch (e) { /* not created yet */ }
  if (files.some((n) => n.endsWith('.xlsx'))) return 'verify';
  if (files.some((n) => n.toLowerCase().endsWith('.dxf'))) return 'export';
  if (has('calculation.json')) return 'export';
  if (has('plan.json')) return 'route';
  if (has('equipment.json')) return 'plan';
  return 'read';
}
const HELPER = { repair: 'medgas-repair', edit: 'medgas-recalc', recalc: 'medgas-recalc', takeoff: 'medgas-takeoff' };
function runOut(projectId, runId) { if (!safeId(runId)) throw new Error('bad run id'); return path.join(projectDir(projectId), 'runs', runId, 'out'); }
const runMeta = (projectId, runId) => (safeId(runId) ? readJson(path.join(projectDir(projectId), 'runs', runId, 'run.json'), null) : null);
// Engines from 4.0 ask the engineer picture questions (reading before the draw, crossing after it).
const QUESTION_STAGES = ['reading', 'crossing'];
const asksQuestions = (b) => !!(b && b.dir && fs.existsSync(path.join(b.dir, 'medgas_architect', 'questions.py')));
// engine 5.0 on: the legend mode (standard blocks, corridors, picture questions, learning store)
const hasLegend = (b) => !!(b && b.dir && fs.existsSync(path.join(b.dir, 'medgas_architect', 'legend_mode.py')));
const legendRun = (p, b) => !!(p && p.mode === 'legend' && hasLegend(b));
// the learning store of the legend mode: one file under the app's data folder (engine docs/LEARNING_STORE.md)
const learningFile = () => path.join(dir('learning'), 'learning-store.json');
// the standard blocks of an engine's legend (legend.json of the installed bundle): name, role, gases, description
function legendBlocks(b) {
  const doc = b && b.dir ? readJson(path.join(b.dir, 'medgas_architect', 'legend', 'legend.json'), null) : null;
  return doc && Array.isArray(doc.blocks) ? doc.blocks.map((x) => ({ name: x.name, role: x.role, unit_type: x.unit_type || null, gases: x.gases || [], description: x.description || '' })) : [];
}
// Content hash of a drawing copy, kept while the file is unchanged (a draw reuses reading questions of the same content).
const shaCache = new Map();
function fileSha(f) {
  try {
    const st = fs.statSync(f), k = `${f}|${st.size}|${st.mtimeMs}|${st.ctimeMs}`;
    if (!shaCache.has(k)) shaCache.set(k, sha256(fs.readFileSync(f)));
    return shaCache.get(k);
  } catch (e) { return null; }
}
// Never reuse structural decisions or the round marker across drawing, unit, size or engine revisions.
function answerScope(p, meta) {
  const digest = fileSha(meta.drawing);
  if (!digest || !meta.bundle) return null;
  return sha256(JSON.stringify([digest, p.unit, p.beds ?? null, meta.bundle.name, meta.bundle.version]));
}
function currentScope(projectId, meta) {
  const p = readJson(path.join(projectDir(projectId), 'project.json'), null);
  if (!p || !meta) return null;
  const scope = answerScope(p, meta);
  if (!scope || (meta.answer_scope && scope !== meta.answer_scope)) return null;
  const live = p.original && fs.existsSync(p.original) ? p.original : p.drawing;
  if (fileSha(meta.drawing) !== fileSha(live) || fileSha(meta.drawing) !== fileSha(p.drawing)) return null;
  return scope;
}
function answersFile(projectId, scope) {
  if (!/^[a-f0-9]{64}$/.test(scope)) throw new Error('stale-questions');
  return path.join(projectDir(projectId), 'answers-' + scope + '.json');
}
function readAnswers(projectId, scope) {
  const saved = readJson(answersFile(projectId, scope), null);
  if (saved) return saved;
  // Old projects had one unscoped file. Reuse explicit choices only on an unmodified first input
  // with the same engine. An old completion marker cannot attest to a successful handoff.
  const legacy = readJson(path.join(projectDir(projectId), 'answers.json'), null);
  if (!legacy) return AN.emptyAnswers();
  const p = getProject(projectId);
  if (p.drawing !== firstCopy(projectId, p) || !p.bundle || answerScope(p, p) !== scope ||
      p.runs.some((r) => r.meta.bundle && (r.meta.bundle.name !== p.bundle.name || r.meta.bundle.version !== p.bundle.version))) return AN.emptyAnswers();
  if (legacy.legend) { delete legacy.legend._round_done; delete legacy.legend._round_cards; }
  return legacy;
}
function writeAnswers(projectId, scope, a) {
  const f = answersFile(projectId, scope), tmp = f + '.tmp';
  writeJson(tmp, a);
  fs.renameSync(tmp, f);
}
// kind: check (read the drawing and list what to fix; nothing is routed) | questions (the picture cards: stage "reading"
// before the draw, "crossing" from a draw run) | draw (stage 1) | repair (stage 2) | edit (stage 3: write the file the
// engineer edits) | recalc (stage 3).
// The helper stages start from a finished run of the same project (fromRunId): nothing is saved or uploaded between stages.
// A draw may replay the agent replies of an earlier questions run (decisionsFrom); afterCrossing marks the draw that
// follows the crossing questions (the chain then goes on to complete connections or the edit file).
async function startJob({ projectId, kind, stage, fromRunId, editRunId, editedPath, bundleName, bundleVersion, useAgent, chain, chainAgent, decisionsFrom, afterCrossing,
  drawingPath, unit, beds, answersPath, legendFrom }) {
  if (job) return { ok: false, error: 'busy' };
  kind = kind || 'draw';
  if (kind === 'takeoff') return startTakeoff({ drawingPath, unit, beds, answersPath, bundleName, bundleVersion });
  if (!['check', 'questions', 'draw', 'repair', 'edit', 'recalc'].includes(kind)) return { ok: false, error: 'kind' };
  if (kind === 'questions' && !QUESTION_STAGES.includes(stage)) return { ok: false, error: 'kind' };
  const bundles = await listBundles();
  // A second request may have won the race while Python was listing installed bundles.
  if (job) return { ok: false, error: 'busy' };
  const p = getProject(projectId);
  if (!p) return { ok: false, error: 'project' };
  p.beds = bedCount(p.beds);
  if (p.beds === undefined) return { ok: false, error: 'beds' };
  let b, helper = null, fromOut = null, edited = null, fromMeta = null, decisionsOut = null;
  if (kind === 'questions' && stage === 'crossing') {         // from a finished draw run of this project, with its engine
    if (!safeId(fromRunId)) return { ok: false, error: 'run' };
    fromMeta = runMeta(projectId, fromRunId);
    fromOut = runOut(projectId, fromRunId);
    if (!fromMeta || fromMeta.kind !== 'draw' || !fs.existsSync(path.join(fromOut, 'network.json')) || !fs.existsSync(path.join(fromOut, 'state.pkl'))) return { ok: false, error: 'run' };
    b = fromMeta.bundle && findBundle(bundles, fromMeta.bundle.name, fromMeta.bundle.version);
  } else if (kind === 'draw' || kind === 'check' || kind === 'questions') {   // check: the engine's reading stage only, never with the agent
    b = findBundle(bundles, bundleName, bundleVersion);
    if (kind === 'check') useAgent = false;
    if (kind === 'draw' && b) {                                // an engine that asks: the reading questions come first (lib/chain.js)
      const readingRuns = p.runs.filter((r) => r.meta && r.meta.kind === 'questions')
        .map((r) => ({ id: r.id, stage: r.meta.stage, bundle: r.meta.bundle, drawingSha: fileSha(r.meta.drawing), status: r.result && r.result.status }));
      const drawingSha = fileSha(p.original && fs.existsSync(p.original) ? p.original : p.drawing);
      const step = drawStart({ chain, decisionsFrom, afterCrossing }, { asks: asksQuestions(b), legend: legendRun(p, b), bundle: b, drawingSha, readingRuns });
      if (step.kind === 'questions') return startJob({ projectId, kind: 'questions', stage: 'reading', bundleName, bundleVersion, useAgent, chain: true, chainAgent });
      decisionsFrom = step.decisionsFrom;
    }
    if (kind === 'draw' && decisionsFrom) {                   // the questions run whose agent replies this draw replays
      const dm = runMeta(projectId, decisionsFrom);
      if (!dm || dm.kind !== 'questions') return { ok: false, error: 'run' };
      decisionsOut = runOut(projectId, decisionsFrom);
    }
  } else {
    if (kind === 'recalc' && editRunId) {                      // the edit file written by an earlier 'edit' job of this project
      if (!safeId(editRunId)) return { ok: false, error: 'run' };
      const em = readJson(path.join(projectDir(projectId), 'runs', editRunId, 'run.json'), null);
      const er = readJson(path.join(runOut(projectId, editRunId), 'job-result.json'), null);
      if (!em || !er || !er.files || !er.files.edit) return { ok: false, error: 'run' };
      fromRunId = em.from;
      edited = editedPath || er.files.edit;
    } else if (kind === 'recalc') edited = editedPath;
    if (!safeId(fromRunId)) return { ok: false, error: 'run' };
    fromMeta = readJson(path.join(projectDir(projectId), 'runs', fromRunId, 'run.json'), null);
    fromOut = runOut(projectId, fromRunId);
    if (!fromMeta || !fs.existsSync(path.join(fromOut, 'network.json')) || !fs.existsSync(path.join(fromOut, 'state.pkl'))) return { ok: false, error: 'run' };
    // final review C1: complete connections repairs runs of a marked drawing only (medgas-repair refuses the others)
    if (kind === 'repair' && !repairable(readJson(path.join(fromOut, 'job-result.json'), null))) return { ok: false, error: 'repair-not-for-auto' };
    b = fromMeta.bundle && findBundle(bundles, fromMeta.bundle.name, fromMeta.bundle.version);   // the engine that made the run
    helper = bundles.filter((x) => x.name === HELPER[kind]).sort((a, b) => String(a.version).localeCompare(String(b.version), 'en', { numeric: true })).pop() || null;
    if (!helper) return { ok: false, error: 'no-helper' };
    if (kind === 'recalc' && (!edited || !fs.existsSync(edited) || path.extname(edited).toLowerCase() !== '.dxf')) return { ok: false, error: 'dxf' };
    if (kind === 'repair') useAgent = true;
    else useAgent = false;
  }
  if (!b) return { ok: false, error: 'bundle' };
  const sourceRun = kind === 'draw' && (legendFrom || decisionsFrom);
  let questionScope = null, roundCards = null;
  if (sourceRun) {
    const source = runMeta(projectId, sourceRun);
    questionScope = currentScope(projectId, source);
    if (!questionScope || source.bundle.name !== b.name || source.bundle.version !== b.version) return { ok: false, error: 'stale-questions' };
    if (legendFrom) {
      const qdoc = readJson(path.join(runOut(projectId, sourceRun), 'questions.json'), null);
      if (!source.legend || !qdoc || qdoc.stage !== 'legend' || !Array.isArray(qdoc.cards)) return { ok: false, error: 'run' };
      if (qdoc.one_round) roundCards = qdoc.cards.map((c) => c.id);
    }
  }
  if (kind === 'questions' && !asksQuestions(b)) return { ok: false, error: 'bundle' };
  const s = getSettings();
  const key = useAgent ? loadKey() : null;
  if (useAgent && !key) return { ok: false, error: 'no-key' };
  // run ids sort by start; a step the chain starts within the same second as the one before gets a suffix
  const stamp = 'R' + new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
  let runId = stamp;
  for (let i = 2; fs.existsSync(path.join(projectDir(projectId), 'runs', runId)); i++) runId = stamp + '-' + i;
  const runDir = path.join(projectDir(projectId), 'runs', runId);
  const outDir = path.join(runDir, 'out');
  fs.mkdirSync(outDir, { recursive: true });
  // A new check or draw reads the engineer's file again if he changed it; a helper stage reads the copy its run was made from.
  const reads = kind === 'draw' || kind === 'check' || (kind === 'questions' && stage === 'reading');
  const src = reads ? currentDrawing(p, path.join(projectDir(projectId), 'input'), runId)
    : { drawing: (fromMeta && fromMeta.drawing) || firstCopy(projectId, p), refreshed: false };
  if (src.refreshed) { const pj = readJson(path.join(projectDir(projectId), 'project.json'), null); if (pj) { pj.drawing = src.drawing; writeJson(path.join(projectDir(projectId), 'project.json'), pj); } }
  const meta = { id: runId, kind, from: fromRunId || null, drawing: src.drawing, drawing_refreshed: src.refreshed, started: new Date().toISOString(), bundle: { name: b.name, version: b.version },
    helper: helper ? { name: helper.name, version: helper.version } : null, agent: !!useAgent,
    model: useAgent ? (kind === 'repair' ? REPAIR_MODEL : s.model) : null, app: APP_VERSION, chain: !!chain, chain_agent: chainAgent === undefined ? hasKey() : !!chainAgent,   // stage 2 was tested with one model only
    stage: kind === 'questions' ? stage : null, decisions_from: decisionsOut ? decisionsFrom : null, after_crossing: kind === 'draw' && !!afterCrossing };
  const legend = kind === 'draw' && legendRun(p, b);
  if (legend) { meta.legend = true; meta.legend_from = safeId(legendFrom) ? legendFrom : null; }
  meta.answer_scope = answerScope(p, meta);
  if (!meta.answer_scope || (questionScope && questionScope !== meta.answer_scope)) return { ok: false, error: 'stale-questions' };
  writeJson(path.join(runDir, 'run.json'), meta);
  // The answers as they are now, kept with the run (without the notes): the run reads this copy, so it records what it used.
  let answersCopy = null, completedRound = null;
  if (kind === 'draw' || kind === 'questions') {
    const saved = readAnswers(projectId, meta.answer_scope);
    if (roundCards) completedRound = AN.roundDone(saved, roundCards);
    if (completedRound || saved.legend || saved.regions?.length || saved.crossing?.length ||
        Object.keys(saved.symbols || {}).length || Object.keys(saved.labels || {}).length || saved.notes?.length) {
      answersCopy = path.join(runDir, 'answers.json');
      writeJson(answersCopy, AN.forEngine(completedRound || saved));
    }
  }
  const spec = { kind, bundle_dir: b.dir, helper_dir: helper ? helper.dir : null, drawing: src.drawing, out: outDir, unit: p.unit, beds: p.beds,
    agent: useAgent ? 'anthropic' : 'none', from_out: fromOut, edited, edit_name: path.basename(src.drawing, path.extname(src.drawing)) + '-EDIT.dxf',
    cache_dir: dir('projects', projectId, 'cache'), geom_dir: dir('projects', projectId, 'geom'), app_version: APP_VERSION, run_id: runId,
    stage: meta.stage, from_run: kind === 'questions' ? fromOut : null, answers: answersCopy, decisions_from: decisionsOut,
    ...DEC.specExtras(p, kind) };      // task Z: the 4.1 rules the engineer declined (exclude all) for this project
  if (legend) { spec.mode = 'legend'; spec.learning_store = learningFile(); spec.learning_key = projectId; }   // the store counts a project once
  // a legend project is checked in legend terms (standard blocks, questions to come), never as a marked drawing
  if (kind === 'check' && legendRun(p, b)) spec.mode = 'legend';
  const specFile = path.join(runDir, 'spec.json');
  writeJson(specFile, spec);
  const log = fs.createWriteStream(path.join(runDir, 'engine.log'));
  const env = useAgent ? { ANTHROPIC_API_KEY: key, MEDGAS_AGENT_MODEL: meta.model } : {};
  const child = spawn(pythonPath(), ['-B', path.join(runnerDir(), 'job.py'), specFile], { env: childEnv(env), windowsHide: true });
  let tail = '';
  job = { child, projectId, runId, kind, started: Date.now(), outDir, cancelled: false };
  const send = (ch, payload) => { if (win && !win.isDestroyed()) win.webContents.send(ch, payload); };
  job.timer = setInterval(() => send('job:progress', { projectId, runId, kind, seconds: Math.round((Date.now() - job.started) / 1000), stage: stageOf(outDir) }), 1000);
  child.stdout.on('data', (d) => { log.write(d); tail = (tail + d).slice(-4000000); });
  child.stderr.on('data', (d) => { log.write(d); });
  const finish = async (result) => {
    if (!job || job.child !== child) return;
    clearInterval(job.timer);
    const cancelled = job.cancelled;
    job = null;
    log.end();
    meta.finished = new Date().toISOString();
    meta.cancelled = cancelled;
    writeJson(path.join(runDir, 'run.json'), meta);
    // Busy, cancelled, failed and unstarted attempts never finish the project's round.
    if (completedRound && !cancelled && result.status === 'done') writeAnswers(projectId, meta.answer_scope, completedRound);
    // the automatic run of a project: start the next step, or say why it stops (lib/chain.js)
    let chainStep = null, next = null;
    if (meta.chain) {
      const fromResult = kind === 'questions' && meta.from ? readJson(path.join(runOut(projectId, meta.from), 'job-result.json'), null) : null;
      chainStep = nextStep(kind, result, { runId, from: meta.from, hasKey: hasKey(), cancelled, asks: asksQuestions(b), stage: meta.stage, afterCrossing: meta.after_crossing, fromResult,
        legend: kind === 'draw' ? !!meta.legend : kind === 'check' && legendRun(p, b) });
      if (chainStep.kind) {
        const r = await startJob({ projectId, kind: chainStep.kind, stage: chainStep.stage, fromRunId: chainStep.fromRunId, bundleName: meta.bundle && meta.bundle.name,
          bundleVersion: meta.bundle && meta.bundle.version, useAgent: chainStep.kind === 'draw' || chainStep.kind === 'questions' ? (meta.chain_agent && hasKey()) : undefined,
          chain: true, chainAgent: meta.chain_agent, decisionsFrom: chainStep.decisionsFrom, afterCrossing: chainStep.afterCrossing });
        if (r.ok) next = { runId: r.runId, kind: chainStep.kind };
        else chainStep = { stop: 'start_failed', error: r.error };
      }
    }
    send('job:done', { projectId, runId, kind, cancelled, result, chain: chainStep, next });
  };
  child.on('error', (e) => finish({ status: 'error', message: 'Python could not be started: ' + e.message }));
  child.on('close', (code) => {
    const i = tail.lastIndexOf('MEDGAS-RESULT ');
    let result = null;
    if (i >= 0) { try { result = JSON.parse(tail.slice(i + 14).split('\n')[0]); } catch (e) { result = null; } }
    if (!result) result = readJson(path.join(outDir, 'job-result.json'), null) || { status: 'error', message: 'the engine stopped without a result (exit code ' + code + '); see engine.log in the problem report' };
    finish(result);
  });
  return { ok: true, runId, kind };
}
// Calculation only (kind "takeoff", outside the five steps): a DXF whose pipes are drawn and its unit; no project. The run
// folder is under <data>/takeoff/<run id>; nothing is written beside the drawing. Answers file optional.
async function startTakeoff({ drawingPath, unit, beds, answersPath, bundleName, bundleVersion, expectedSha }) {
  if (job) return { ok: false, error: 'busy' };
  const req = TK.checkRequest({ drawing: drawingPath, unit, beds, answers: answersPath }, (f) => fs.existsSync(f) && fs.statSync(f).isFile());
  if (!req.ok) return req;
  const bundles = await listBundles();
  if (job) return { ok: false, error: 'busy' };
  beds = bedCount(beds);
  const digest = fileSha(drawingPath);
  if (!digest || (expectedSha && digest !== expectedSha)) return { ok: false, error: 'stale-takeoff' };
  const b = TK.pickEngine(bundles, bundleName, bundleVersion);
  if (!b) return { ok: false, error: 'bundle' };
  const helper = TK.pickHelper(bundles);
  if (!helper) return { ok: false, error: 'no-helper' };
  if (beds !== null && !TK.supportsBeds(helper)) return { ok: false, error: 'takeoff-beds' };
  const stamp = 'T' + new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
  let runId = stamp;
  for (let i = 2; fs.existsSync(path.join(dir('takeoff'), runId)); i++) runId = stamp + '-' + i;
  const runDir = dir('takeoff', runId);
  const outDir = path.join(runDir, 'out');
  fs.mkdirSync(outDir, { recursive: true });
  // the answers this run reads are its own copy (answers.json in the run folder); the engineer's next answers go there too
  const ownAnswers = path.join(runDir, 'answers.json');
  if (answersPath) fs.copyFileSync(answersPath, ownAnswers);
  answersPath = answersPath ? ownAnswers : null;
  const meta = { id: runId, kind: 'takeoff', drawing: drawingPath, sha256: digest, unit, beds, answers: answersPath || null, started: new Date().toISOString(),
    bundle: { name: b.name, version: b.version }, helper: { name: helper.name, version: helper.version }, app: APP_VERSION };
  writeJson(path.join(runDir, 'run.json'), meta);
  const specFile = path.join(runDir, 'spec.json');
  writeJson(specFile, TK.spec({ drawing: drawingPath, unit, beds, answers: answersPath, engine: b, helper, out: outDir, runId, appVersion: APP_VERSION }));
  const log = fs.createWriteStream(path.join(runDir, 'engine.log'));
  const child = spawn(pythonPath(), ['-B', path.join(runnerDir(), 'job.py'), specFile], { env: childEnv({}), windowsHide: true });
  let tail = '';
  job = { child, projectId: null, runId, kind: 'takeoff', started: Date.now(), outDir, cancelled: false };
  const send = (ch, payload) => { if (win && !win.isDestroyed()) win.webContents.send(ch, payload); };
  job.timer = setInterval(() => send('job:progress', { projectId: null, runId, kind: 'takeoff', seconds: Math.round((Date.now() - job.started) / 1000) }), 1000);
  child.stdout.on('data', (d) => { log.write(d); tail = (tail + d).slice(-4000000); });
  child.stderr.on('data', (d) => { log.write(d); });
  const finish = (result) => {
    if (!job || job.child !== child) return;
    clearInterval(job.timer);
    const cancelled = job.cancelled;
    job = null;
    log.end();
    meta.finished = new Date().toISOString();
    meta.cancelled = cancelled;
    writeJson(path.join(runDir, 'run.json'), meta);
    send('job:done', { projectId: null, runId, kind: 'takeoff', cancelled, result, chain: null, next: null });
  };
  child.on('error', (e) => finish({ status: 'error', message: 'Python could not be started: ' + e.message }));
  child.on('close', (code) => {
    const i = tail.lastIndexOf('MEDGAS-RESULT ');
    let result = null;
    if (i >= 0) { try { result = JSON.parse(tail.slice(i + 14).split('\n')[0]); } catch (e) { result = null; } }
    if (!result) result = readJson(path.join(outDir, 'job-result.json'), null) || { status: 'error', message: 'the takeoff stopped without a result (exit code ' + code + '); see engine.log' };
    finish(result);
  });
  return { ok: true, runId, kind: 'takeoff' };
}
// a takeoff run folder (<data>/takeoff/<run id>) and the layer answers kept per layer name for the next drawing
function takeoffRunDir(runId) { if (!safeId(runId)) throw new Error('bad run id'); const d = path.join(dataDir(), 'takeoff', runId); if (!fs.existsSync(path.join(d, 'run.json'))) throw new Error('no such run'); return d; }
const layerMemoryFile = () => path.join(dir('takeoff'), 'layer-answers.json');
function takeoffState(runId) {
  const runDir = takeoffRunDir(runId);
  const out = path.join(runDir, 'out');
  const meta = readJson(path.join(runDir, 'run.json'), {});
  const tk = readJson(path.join(out, 'takeoff.json'), null);
  const questions = readJson(path.join(out, 'questions.json'), { questions: [], items_to_check_questions: [] });
  const answers = readJson(path.join(runDir, 'answers.json'), null) || TR.emptyAnswers();
  const memory = readJson(layerMemoryFile(), null) || TR.emptyMemory();
  const result = readJson(path.join(out, 'job-result.json'), null);
  return { ok: true, meta, questions, answers, memory, view: TR.resultView(tk, questions), result: result && { status: result.status, message: result.message }, runDir, out };
}
function cancelJob() { if (!job) return { ok: false }; job.cancelled = true; try { job.child.kill(); } catch (e) { /* already gone */ } return { ok: true }; }

// ---------- previews ----------
const previewsInFlight = new Map();
function cleanItem(x) {
  if (!x || typeof x !== 'object') return null;
  const str = (v, n) => (typeof v === 'string' && v.length <= n ? v : null);
  const xy = Array.isArray(x.xy) && x.xy.length === 2 && x.xy.every((v) => typeof v === 'number' && Number.isFinite(v)) ? x.xy : null;
  const it = { kind: str(x.kind, 40) || 'point', id: str(x.id, 64), floor: str(x.floor, 64), xy, gases: Array.isArray(x.gases) ? x.gases.filter((g) => typeof g === 'string' && g.length < 10).slice(0, 10) : [] };
  return it.xy || it.id ? it : null;
}
async function previewFor(projectId, runId, out, meta, it) {
  let ref = readJson(path.join(out, 'geom-ref.json'), null);
  if (!ref || !fs.existsSync(path.join(ref.dir || '', 'index.json'))) {
    // runs made before 0.3.5: index now from the engine state the run left, if it is still there
    if (!fs.existsSync(path.join(out, 'state.pkl'))) return { ok: false, reason: 'no_index' };
    const b = (await listBundles()).find((x) => meta.bundle && x.name === meta.bundle.name && x.version === meta.bundle.version);
    if (!b) return { ok: false, reason: 'no_index' };
    const p = readJson(path.join(projectDir(projectId), 'project.json'), {});
    const drawing = meta.drawing || firstCopy(projectId, p);
    ref = await runPython('geomindex.py', [out, drawing, dir('projects', projectId, 'geom'), b.dir]);
    if (!ref || !ref.dir) return { ok: false, reason: 'no_index' };
  }
  const p = readJson(path.join(projectDir(projectId), 'project.json'), {});
  const source = meta.kind === 'check' ? 'input' : meta.kind === 'recalc' ? 'recalc' : 'draw';
  const spec = { index_dir: ref.dir, ref, run_id: runId, item: it, unit: p.unit, source, run_out: meta.kind === 'check' ? null : out,
    cache_dir: dir('projects', projectId, 'previews') };
  const specFile = path.join(dir('projects', projectId, 'previews'), '_spec-' + crypto.randomBytes(6).toString('hex') + '.json');
  writeJson(specFile, spec);
  try { return await runPython('preview.py', [specFile]); } finally { try { fs.unlinkSync(specFile); } catch (e) { /* already gone */ } }
}

// ---------- questions ----------
// The cards of one questions run and, for each card, what the project's answers file says about it. "continued": a draw
// already started from this run (Continue was pressed).
// Engine 5.0: a legend draw run holds its own questions (questions.json, stage "legend"); its page is the same.
function questionsOf(projectId, runId) {
  const meta = runMeta(projectId, runId);
  if (!meta || !(meta.kind === 'questions' || (meta.kind === 'draw' && meta.legend))) return { ok: false, error: 'run' };
  const doc = readJson(path.join(runOut(projectId, runId), 'questions.json'), null);
  if (!doc || !Array.isArray(doc.cards)) return { ok: false, error: 'run' };
  if (meta.kind === 'draw' && doc.stage !== 'legend') return { ok: false, error: 'run' };
  const scope = currentScope(projectId, meta);
  if (!scope) return { ok: false, error: 'stale-questions' };
  const answers = readAnswers(projectId, scope);
  const choices = {};
  for (const c of doc.cards) choices[c.id] = AN.choiceOf(answers, c);
  const runsDir = path.join(projectDir(projectId), 'runs');
  const continued = fs.readdirSync(runsDir).some((rid) => { const m = readJson(path.join(runsDir, rid, 'run.json'), {}) || {}; return rid > runId && (m.decisions_from === runId || m.legend_from === runId); });
  return { ok: true, stage: meta.kind === 'draw' ? 'legend' : meta.stage, questions: doc, choices, continued, started: meta.started, bundle: meta.bundle || null };
}

// ---------- IPC ----------
function handlers() {
  // language switch: a reload started here is not a page navigation, so the will-navigate guard does not cancel it
  // engine 5.1: "recalculate everything": the project's stage cache (<project>/cache/stages) is removed; the drawing's
  // extraction and the agent's replies stay (they hold no answer)
  ipcMain.handle('cache:clearStages', async (e, projectId) => {
    if (!safeId(projectId)) return { ok: false, error: 'project' };
    try { fs.rmSync(path.join(dataDir(), 'projects', projectId, 'cache', 'stages'), { recursive: true, force: true }); return { ok: true }; } catch (ex) { return { ok: false, error: String(ex.message || ex) }; }
  });
  ipcMain.handle('window:reload', async () => { if (win && !win.isDestroyed()) win.webContents.reload(); return true; });
  // "show the problem on the drawing": a cropped picture of the drawing this run used, around one element (runner/preview.py)
  ipcMain.handle('preview:show', async (e, projectId, runId, item) => {
    try {
      const out = runOut(projectId, runId);
      const meta = readJson(path.join(path.dirname(out), 'run.json'), {});
      const it = cleanItem(item);
      if (!it) return { ok: false, reason: 'no_location' };
      const key = JSON.stringify([projectId, runId, it]);
      if (previewsInFlight.has(key)) return previewsInFlight.get(key);      // a second click waits for the first
      const p = previewFor(projectId, runId, out, meta, it).finally(() => previewsInFlight.delete(key));
      previewsInFlight.set(key, p);
      return p;
    } catch (err) { return { ok: false, reason: 'error', message: String(err.message || err) }; }
  });
  // the problems of a step as a PDF: a picture for each problem with a place, words for the others
  ipcMain.handle('problems:pdf', async (e, projectId, runId, doc) => {
    try {
      if (!doc || !Array.isArray(doc.items)) return { ok: false };
      const out = runOut(projectId, runId);
      const meta = readJson(path.join(path.dirname(out), 'run.json'), {});
      const items = doc.items.slice(0, 400);
      const previews = [];
      for (const it of items) {
        const ci = it.textOnly ? null : cleanItem(it);
        previews.push(ci ? await previewFor(projectId, runId, out, meta, ci).catch(() => null) : null);
      }
      const html = buildHtml(Object.assign({}, doc, { items }), previews);
      const file = path.join(dir('projects', projectId, 'reports'), `problems-${runId}.html`);
      fs.writeFileSync(file, html, 'utf8');
      const w = new BrowserWindow({ show: false, webPreferences: { javascript: false, sandbox: true, contextIsolation: true } });
      let pdf;
      try { await w.loadFile(file); pdf = await w.webContents.printToPDF({ landscape: true, pageSize: 'A4', printBackground: true }); } finally { w.destroy(); }
      const p = readJson(path.join(projectDir(projectId), 'project.json'), {});
      const r = await dialog.showSaveDialog(win, { defaultPath: path.join(app.getPath('desktop'), copyName(p.name, 'problems ' + (meta.kind || ''), meta.started, runId, '.pdf')), filters: [{ name: 'PDF', extensions: ['pdf'] }] });
      if (r.canceled || !r.filePath) return { ok: false, cancelled: true };
      fs.writeFileSync(r.filePath, pdf);
      savedCopies.add(r.filePath);
      return { ok: true, path: r.filePath };
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // what a finished run computed (coverage of the units, calculation tables), read from its own output folder
  ipcMain.handle('run:details', async (e, projectId, runId) => {
    try { return { ok: true, details: runDetails(runOut(projectId, runId)) }; } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // the questions page: the cards of one questions run, with what the project's answers file says about each
  ipcMain.handle('questions:get', async (e, projectId, runId) => {
    try { return questionsOf(projectId, runId); } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // one card's picture (questions/<card id>.png of that run), as a data URL: the page never reads a path itself
  ipcMain.handle('questions:image', async (e, projectId, runId, cardId) => {
    try {
      if (!/^[0-9a-f]{8,64}$/.test(String(cardId || ''))) return { ok: false };
      const dirQ = path.join(runOut(projectId, runId), 'questions');
      const f = path.join(dirQ, cardId + '.png');
      if (!inside(dirQ, f) || !fs.existsSync(f) || fs.statSync(f).size > 30 * 1048576) return { ok: false };
      // engine 5.0: the picture's own world-to-pixel transform beside it (a click on the picture -> drawing coordinates)
      const tf = path.join(dirQ, cardId + '.json');
      let transform = null;
      if (fs.existsSync(tf) && fs.statSync(tf).size < 65536) {
        const t = readJson(tf, null);
        if (t && t.format === 'medgas-picture-transform/1.0' && Array.isArray(t.origin) && Array.isArray(t.scale)) transform = t;
      }
      return { ok: true, src: 'data:image/png;base64,' + fs.readFileSync(f).toString('base64'), transform };
    } catch (err) { return { ok: false }; }
  });
  // one choice on one card, written at once into the project's answers file
  ipcMain.handle('answers:save', async (e, projectId, runId, cardId, choice) => {
    try {
      const q = questionsOf(projectId, runId);
      if (!q.ok) return q;
      const card = q.questions.cards.find((c) => c.id === cardId);
      if (!card) return { ok: false, error: 'card' };
      let opts = null;
      if (card.writes === 'room_blocks') {          // engine 5.0: "another standard block" may be any terminal unit of the run's legend
        const meta = runMeta(projectId, runId);
        const b = meta && meta.bundle && findBundle(await listBundles(), meta.bundle.name, meta.bundle.version);
        opts = { legendBlocks: legendBlocks(b).filter((x) => x.role === 'terminal_unit').map((x) => x.name) };
      }
      if (job) return { ok: false, error: 'busy' };
      const scope = currentScope(projectId, runMeta(projectId, runId));
      if (!scope) return { ok: false, error: 'stale-questions' };
      const a = AN.mergeAnswers(readAnswers(projectId, scope), card, choice, opts);
      // Editing a prior question invalidates the completed round until the next successful draw.
      if (a.legend) { delete a.legend._round_done; delete a.legend._round_cards; }
      const bad = AN.validateShape(a);
      if (bad.length) return { ok: false, error: bad[0] };
      writeAnswers(projectId, scope, a);
      return { ok: true, choice: AN.choiceOf(a, card) };
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // Continue: the draw that follows the questions, with the answers and the agent replies so far (lib/chain.js)
  ipcMain.handle('questions:continue', async (e, projectId, runId) => {
    try {
      const meta = runMeta(projectId, runId);
      if (!meta || !(meta.kind === 'questions' || (meta.kind === 'draw' && meta.legend))) return { ok: false, error: 'run' };
      const step = afterQuestions(meta.kind === 'draw' ? 'legend' : meta.stage, { runId });
      if (!step.kind) return { ok: false, error: 'kind' };
      return await startJob({ projectId, kind: step.kind, bundleName: meta.bundle && meta.bundle.name, bundleVersion: meta.bundle && meta.bundle.version,
        useAgent: !!meta.chain_agent && hasKey(), chain: true, chainAgent: meta.chain_agent, decisionsFrom: step.decisionsFrom, afterCrossing: step.afterCrossing, legendFrom: step.legendFrom });
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // engine 5.0: the standard blocks of a run's engine (for "another standard block") and a block's own picture
  ipcMain.handle('legend:blocks', async (e, projectId, runId) => {
    try {
      const meta = runMeta(projectId, runId);
      const b = meta && meta.bundle && findBundle(await listBundles(), meta.bundle.name, meta.bundle.version);
      return { ok: true, blocks: legendBlocks(b) };
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  ipcMain.handle('legend:picture', async (e, projectId, runId, name) => {
    try {
      const meta = runMeta(projectId, runId);
      const b = meta && meta.bundle && findBundle(await listBundles(), meta.bundle.name, meta.bundle.version);
      if (!b || !legendBlocks(b).some((x) => x.name === name)) return { ok: false };
      const cache = dir('legend-pictures', `${b.name}-${b.version}`);
      const f = path.join(cache, crypto.createHash('sha256').update(String(name)).digest('hex').slice(0, 24) + '.png');
      if (!fs.existsSync(f)) {
        const r = await runPython('legendpic.py', [b.dir, String(name), f]);
        if (!r || !r.ok || !fs.existsSync(f)) return { ok: false };
      }
      return { ok: true, src: 'data:image/png;base64,' + fs.readFileSync(f).toString('base64') };
    } catch (err) { return { ok: false }; }
  });
  // engine 5.0: the page "What the app learned" (the learning store the legend runs write; lib/learning.js)
  ipcMain.handle('learning:list', async () => {
    try { return { ok: true, rows: LS.listing(readJson(learningFile(), null)), file: learningFile() }; } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  ipcMain.handle('learning:settle', async (e, id, answer) => {
    if (job && job.kind === 'draw') return { ok: false, error: 'busy' };     // a legend run may be writing the store
    try { writeJson(learningFile(), LS.settle(readJson(learningFile(), null), String(id), answer, new Date().toISOString().slice(0, 10))); return { ok: true, rows: LS.listing(readJson(learningFile(), null)) }; }
    catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  ipcMain.handle('learning:delete', async (e, id) => {
    if (job && job.kind === 'draw') return { ok: false, error: 'busy' };
    try { writeJson(learningFile(), LS.remove(readJson(learningFile(), null), String(id))); return { ok: true, rows: LS.listing(readJson(learningFile(), null)) }; }
    catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // calculation only (outside the five steps): the run's questions, answers, earlier layer answers and result view
  ipcMain.handle('takeoff:get', async (e, runId) => {
    try { const st = takeoffState(runId); delete st.runDir; delete st.out; return st; } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // the finished calculation-only runs, to reopen them (newest first, at most 30)
  ipcMain.handle('takeoff:list', async () => {
    try {
      const root = dir('takeoff');
      const ids = fs.readdirSync(root).filter((n) => safeId(n) && fs.existsSync(path.join(root, n, 'run.json'))).sort().reverse().slice(0, 60);
      const entries = ids.map((id) => ({ meta: readJson(path.join(root, id, 'run.json'), null), tk: readJson(path.join(root, id, 'out', 'takeoff.json'), null) }))
        .map((e) => (e.tk ? { meta: e.meta, tk: { status: e.tk.status, reason: e.tk.reason, calc: e.tk.calc ? { status: e.tk.calc.status } : null } } : e));
      return { ok: true, runs: TR.runList(entries).slice(0, 30) };
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // one picture of a question (pictures/<name>.png of that run) as a data URL: the page names the file, never a path
  ipcMain.handle('takeoff:image', async (e, runId, rel) => {
    try {
      if (!/^pictures\/[A-Za-z0-9._-]+\.png$/.test(String(rel || '')) || String(rel).includes('..')) return { ok: false };
      const out = path.join(takeoffRunDir(runId), 'out');
      const f = path.join(out, rel);
      if (!inside(out, f) || !fs.existsSync(f) || fs.statSync(f).size > 30 * 1048576) return { ok: false };
      return { ok: true, src: 'data:image/png;base64,' + fs.readFileSync(f).toString('base64') };
    } catch (err) { return { ok: false }; }
  });
  // answers on the run's own questions: written at once to the run's answers.json; layer answers also kept by layer name
  ipcMain.handle('takeoff:answer', async (e, runId, items) => {
    try {
      const st = takeoffState(runId);
      const qs = (st.questions.questions || []).concat(st.questions.items_to_check_questions || []);
      const hash = st.questions.sha256 || st.meta.sha256;
      if (hash && fileSha(st.meta.drawing) !== hash) return { ok: false, error: 'stale-takeoff' };
      const r = TR.applyAnswers(st.answers, qs, Array.isArray(items) ? items : [], hash);
      if (!r.ok) return r;
      writeJson(path.join(st.runDir, 'answers.json'), r.doc);
      writeJson(layerMemoryFile(), TR.remember(st.memory, qs, items, new Date().toISOString()));
      return { ok: true, doc: r.doc };
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // run again on the same drawing, unit and engine with this run's answers (a new run folder with its own copy)
  ipcMain.handle('takeoff:rerun', async (e, runId, opt) => {
    try {
      const st = takeoffState(runId);
      const a = path.join(st.runDir, 'answers.json');
      const unit = opt && opt.unit !== undefined ? opt.unit : st.meta.unit;        // a unit stop: the same drawing at another unit
      return await startTakeoff({ drawingPath: st.meta.drawing, unit, beds: st.meta.beds, expectedSha: st.questions.sha256 || st.meta.sha256, answersPath: fs.existsSync(a) ? a : null,
        bundleName: st.meta.bundle && st.meta.bundle.name, bundleVersion: st.meta.bundle && st.meta.bundle.version });
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  // open the run's workbook, or show its folder
  ipcMain.handle('takeoff:open', async (e, runId, what) => {
    try {
      const st = takeoffState(runId);
      if (what === 'folder') { shell.showItemInFolder(path.join(st.out, 'takeoff.json')); return { ok: true }; }
      const x = fs.readdirSync(st.out).filter((f) => f.endsWith(' - calculation.xlsx')).sort()[0];
      if (what !== 'xlsx' || !x) return { ok: false, error: 'no workbook' };
      const err = await shell.openPath(path.join(st.out, x));
      return { ok: !err, error: err || undefined };
    } catch (err) { return { ok: false, error: String(err.message || err) }; }
  });
  ipcMain.handle('app:info', async () => ({ version: APP_VERSION, models: MODELS, units: UNITS, platform: process.platform,
    memoryGb: Math.round(os.totalmem() / 1073741824), busy: !!job, job: job ? { projectId: job.projectId, runId: job.runId, kind: job.kind } : null }));
  ipcMain.handle('settings:get', async () => Object.assign(getSettings(), { hasKey: hasKey(), canStoreKey: canStoreKey(), hasToken: hasToken(), updateRepo: UPDATE_REPO }));
  ipcMain.handle('settings:set', async (e, patch) => {
    const clean = {};
    if (patch && typeof patch.model === 'string' && /^[A-Za-z0-9_.\-]{3,80}$/.test(patch.model)) clean.model = patch.model;
    if (patch && patch.defaultBundle && safeId(patch.defaultBundle.name) && safeId(patch.defaultBundle.version)) clean.defaultBundle = { name: patch.defaultBundle.name, version: patch.defaultBundle.version };
    if (patch && patch.rulesAcknowledged && typeof patch.rulesAcknowledged === 'object') clean.rulesAcknowledged = patch.rulesAcknowledged;
    return setSettings(clean);
  });
  ipcMain.handle('key:set', async (e, key) => saveKey(key));
  ipcMain.handle('key:clear', async () => clearKey());
  ipcMain.handle('token:set', async (e, token) => saveToken(token));
  ipcMain.handle('token:clear', async () => clearToken());
  ipcMain.handle('updates:check', async () => checkUpdates());
  ipcMain.handle('updates:downloadApp', async () => downloadAppUpdate());
  ipcMain.handle('bundles:list', async () => ENG.withFlags((await listBundles()).map((b) => Object.assign({}, b, { asks: asksQuestions(b), legend: hasLegend(b) })), readJson(engineFlagsFile(), {})));   // asks: the engine has the questions (4.0 on)
  ipcMain.handle('bundles:install', async () => {
    const r = await dialog.showOpenDialog(win, { properties: ['openFile'], filters: [{ name: 'ZIP', extensions: ['zip'] }] });
    if (r.canceled || !r.filePaths[0]) return { ok: false, cancelled: true };
    return installBundle(r.filePaths[0]);
  });
  ipcMain.handle('bundles:export', async (e, name, version) => {
    if (!safeId(name) || !safeId(version)) return { ok: false, error: 'bad bundle' };
    const r = await dialog.showSaveDialog(win, { defaultPath: `${name}-v${version}.zip`, filters: [{ name: 'ZIP', extensions: ['zip'] }] });
    if (r.canceled || !r.filePath) return { ok: false, cancelled: true };
    return runPython('bundle.py', ['export', bundlesDir(), name, version, r.filePath]);
  });
  ipcMain.handle('bundles:remove', async (e, name, version) => {
    if (!safeId(name) || !safeId(version)) return { ok: false, error: 'bad bundle' };
    if (job) return { ok: false, error: 'busy' };
    const d = path.join(bundlesDir(), name, version);
    if (!inside(bundlesDir(), d) || !fs.existsSync(path.join(d, 'bundle.json'))) return { ok: false, error: 'not installed' };
    fs.rmSync(d, { recursive: true, force: true });
    return { ok: true };
  });
  ipcMain.handle('bundles:doc', async (e, name, version, doc) => {
    const allowed = { conventions: path.join('docs', 'INPUT_CONVENTIONS.md'), rules_ar: path.join('docs', 'RULES_AR.md'), changelog: 'CHANGELOG.md',
      stage3_rules_ar: path.join('medgas_recalc', 'ENGINEER_RULES_AR.md') };
    if (!safeId(name) || !safeId(version) || !allowed[doc]) return null;
    try { return fs.readFileSync(path.join(bundlesDir(), name, version, allowed[doc]), 'utf8'); } catch (err) { return null; }
  });
  ipcMain.handle('dialog:pickDxf', async (e, from) => {
    // bringing an edited file back: open where the engineer saved his copy of the edit file, with it selected
    let defaultPath;
    if (typeof from === 'string' && inside(projectsDir(), from)) defaultPath = savedFrom.get(from) || from;
    const r = await dialog.showOpenDialog(win, Object.assign({ properties: ['openFile'], filters: [{ name: 'DXF', extensions: ['dxf'] }] }, defaultPath ? { defaultPath } : {}));
    return r.canceled ? null : r.filePaths[0];
  });
  ipcMain.handle('projects:list', async () => listProjects());
  ipcMain.handle('projects:get', async (e, id) => (safeId(id) ? getProject(id) : null));
  ipcMain.handle('projects:create', async (e, spec) => createProject(spec || {}));
  // task Z: one decision for a whole group of check findings (accept all / exclude all / look)
  ipcMain.handle('check:decide', async (e, id, code, choice) => {
    if (!safeId(id)) return { ok: false, error: 'project' };
    const f = path.join(projectDir(id), 'project.json');
    const p = readJson(f, null);
    if (!p) return { ok: false, error: 'project' };
    try { const q = DEC.decide(p, String(code), String(choice)); writeJson(f, q); return { ok: true, state: DEC.stateOf(q, String(code)), project: q }; }
    catch (ex) { return { ok: false, error: String(ex.message || ex) }; }
  });
  ipcMain.handle('job:start', async (e, spec) => startJob(spec || {}));
  ipcMain.handle('job:cancel', async () => cancelJob());
  ipcMain.handle('file:open', async (e, p) => {
    if (typeof p !== 'string' || !inside(projectsDir(), p) || !fs.existsSync(p)) return { ok: false };
    const err = await shell.openPath(p);
    return { ok: !err, error: err };
  });
  ipcMain.handle('file:reveal', async (e, p) => {
    if (typeof p !== 'string' || !inside(projectsDir(), p) || !fs.existsSync(p)) return { ok: false };
    shell.showItemInFolder(p);
    return { ok: true };
  });
  // "Save": a copy of a result file wherever the engineer wants it. The run folder keeps its own file.
  ipcMain.handle('file:saveCopy', async (e, p, hint) => {
    if (typeof p !== 'string' || !inside(projectsDir(), p) || !fs.existsSync(p)) return { ok: false };
    const ext = path.extname(p).slice(1).toLowerCase();
    const h = hint && typeof hint === 'object' ? hint : null;
    const name = h ? copyName(h.project, h.kind, h.started, h.runId, path.extname(p)) : path.basename(p);
    const r = await dialog.showSaveDialog(win, { defaultPath: path.join(app.getPath('desktop'), name), filters: [{ name: ext.toUpperCase(), extensions: [ext] }] });
    if (r.canceled || !r.filePath) return { ok: false, cancelled: true };
    try { fs.copyFileSync(p, r.filePath); savedCopies.add(r.filePath); savedFrom.set(p, r.filePath); return { ok: true, path: r.filePath }; } catch (err) { return { ok: false, error: err.message }; }
  });
  // show a copy the engineer saved in this session (only those: the page cannot reveal any other path)
  ipcMain.handle('file:revealSaved', async (e, p) => {
    if (typeof p !== 'string' || !savedCopies.has(p) || !fs.existsSync(p)) return { ok: false };
    shell.showItemInFolder(p);
    return { ok: true };
  });
  ipcMain.handle('template:save', async () => {                // the ready block template shipped with the application
    const src = path.join(__dirname, 'templates', 'MedGas-Block-Template.dxf');
    if (!fs.existsSync(src)) return { ok: false, error: 'no-template' };
    const r = await dialog.showSaveDialog(win, { defaultPath: path.join(app.getPath('desktop'), 'MedGas2-Block-Template.dxf'), filters: [{ name: 'DXF', extensions: ['dxf'] }] });
    if (r.canceled || !r.filePath) return { ok: false, cancelled: true };
    try { fs.copyFileSync(src, r.filePath); return { ok: true, path: r.filePath }; } catch (err) { return { ok: false, error: err.message }; }
  });
  ipcMain.handle('report:create', async (e, projectId, runId) => {
    if (!safeId(projectId) || (runId && !safeId(runId))) return { ok: false, error: 'bad id' };
    const p = getProject(projectId);
    if (!p) return { ok: false, error: 'project' };
    const r = await dialog.showSaveDialog(win, { defaultPath: `MedGas2-problem-report-${projectId}${runId ? '-' + runId : ''}.zip`, filters: [{ name: 'ZIP', extensions: ['zip'] }] });
    if (r.canceled || !r.filePath) return { ok: false, cancelled: true };
    const runDir = runId ? path.join(projectDir(projectId), 'runs', runId) : null;
    const info = { run_dir: runDir, drawing: p.drawing, details: { application: APP_VERSION, project: { id: p.id, name: p.name, unit: p.unit, beds: p.beds },
      run: runId || null, bundles: await listBundles(), memory_gb: Math.round(os.totalmem() / 1073741824), platform: process.platform + ' ' + os.release() + ' ' + process.arch } };
    const infoFile = path.join(dir('cache'), 'report-info.json');
    writeJson(infoFile, info);
    return runPython('report.py', [infoFile, r.filePath]);
  });
}

function createWindow() {
  win = new BrowserWindow({ width: 1360, height: 860, minWidth: 980, minHeight: 640, backgroundColor: '#031326', title: 'MedGas 2',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true } });
  win.setMenuBarVisibility(false);
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e) => e.preventDefault());
}

// Build check (MEDGAS_SMOKE_OUT=<file>): the installed application starts, installs its packages, shows its page and
// draws one small drawing with the engine, then writes what it found and quits. Used by the Windows build only.
async function smoke(outFile) {
  const rec = { version: APP_VERSION, platform: platformKey(), steps: {} };
  try {
    if (win.webContents.isLoading()) await new Promise((res) => win.webContents.once('did-finish-load', res));
    rec.steps.page = await win.webContents.executeJavaScript("!!(window.MGHeart && window.MGStages && window.medgas && document.getElementById('top'))");
    const bundles = await listBundles();
    rec.steps.bundles = bundles.map((b) => b.name + ' ' + b.version);
    const eng = bundles.filter((b) => b.name === 'medgas-architect').pop();
    const sample = process.env.MEDGAS_SMOKE_DXF;
    if (eng && sample) {
      const pr = createProject({ name: 'smoke', drawing: sample, unit: process.env.MEDGAS_SMOKE_UNIT || 'm', beds: null });
      const j = await startJob({ projectId: pr.project.id, kind: 'draw', bundleName: eng.name, bundleVersion: eng.version, useAgent: false, chain: false });
      rec.steps.started = !!j.ok;
      const t0 = Date.now();
      while (job && Date.now() - t0 < 600000) await new Promise((res) => setTimeout(res, 1000));
      const run = getProject(pr.project.id).runs[0];
      rec.steps.draw = run && run.result ? { status: run.result.status, outlets: run.result.outlets || null, files: Object.keys(run.result.files || {}) } : null;
    }
    rec.ok = !!(rec.steps.page && rec.steps.bundles.length && rec.steps.draw && rec.steps.draw.status === 'done');
  } catch (e) { rec.ok = false; rec.error = String(e && e.stack || e); }
  fs.writeFileSync(outFile, JSON.stringify(rec, null, 1), 'utf8');
  app.quit();
}

app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');   // the heartbeat on the new-project page starts without a click
app.whenReady().then(async () => {
  handlers();
  createWindow();
  try { await firstRunBundles(); } catch (e) { /* shown as "no bundle installed" in the UI */ }
  if (win && !win.isDestroyed()) win.webContents.send('bundles:changed');
  if (process.env.MEDGAS_SMOKE_OUT) smoke(process.env.MEDGAS_SMOKE_OUT);
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});
app.on('window-all-closed', () => { if (job) cancelJob(); app.quit(); });
