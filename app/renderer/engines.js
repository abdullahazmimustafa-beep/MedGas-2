// Which engine a page offers and runs. Pure functions: no DOM, so they run in the page (window.MGEngines), in the main
// process and under `node --test`.
//  - The update feed may mark an engine entry "experimental" (updates.json). The app keeps those flags from the last feed
//    it read (flagsFromFeed) and adds them to the installed engines it lists (withFlags).
//  - The default engine is defined by the app itself (APP_DEFAULT: engine 5.4, which replaces 5.2 and 5.3, the owner's decision of 2026-12-12), never by
//    the update feed. A default the engineer saved is kept, unless it is an experimental engine a newer engine of the same
//    name replaces (5.0, 5.1 -> 5.2). With the app's default not installed: the newest installed engine that is not
//    experimental, by the feed's flag or by the app's own list (APP_EXPERIMENTAL).
//  - An existing project keeps the engine it was created with: project.bundle, or for a project made before the app
//    recorded it, the engine of its first run. Only a project with neither falls back to the default.
'use strict';
(function (root) {
  const key = (name, version) => `${name}@${version}`;
  const APP_DEFAULT = { name: 'medgas-architect', version: '5.4' };
  // engines the app's default replaces: a default saved on one of them gives way to it (5.3 is 5.2 with a better question page)
  const APP_SUPERSEDED = { 'medgas-architect': ['5.2', '5.2.1', '5.3'] };
  const APP_EXPERIMENTAL = { 'medgas-architect': ['5.0', '5.1'] };       // known to the app, whatever the feed says
  function flagsFromFeed(feed) {
    const out = {};
    const all = feed && Array.isArray(feed.bundles) ? feed.bundles.concat(Array.isArray(feed.more_bundles) ? feed.more_bundles : []) : [];
    for (const b of all) {
      if (!b || !b.name || !b.version) continue;
      out[key(b.name, b.version)] = { experimental: b.experimental === true, experimental_note: b.experimental === true ? String(b.experimental_note || '') : '' };
    }
    return out;
  }
  function withFlags(bundles, flags) {
    return (bundles || []).map((b) => {
      const f = flags && flags[key(b.name, b.version)];
      const known = (APP_EXPERIMENTAL[b.name] || []).includes(String(b.version));
      return Object.assign({}, b, { experimental: !!(f && f.experimental) || b.experimental === true || known });
    });
  }
  // list: the installed engines of one name, oldest first (bundle.py list order)
  function pickDefault(list, saved) {
    list = list || [];
    const s = saved && list.find((b) => b.name === saved.name && b.version === saved.version);
    const replaced = (b) => (b.experimental && list.some((x) => x.name === b.name && cmp(x.version, b.version) > 0))
      || ((APP_SUPERSEDED[b.name] || []).includes(String(b.version)) && list.some((x) => x.name === APP_DEFAULT.name && x.version === APP_DEFAULT.version));
    if (s && !replaced(s)) return s;
    const app = list.find((b) => b.name === APP_DEFAULT.name && b.version === APP_DEFAULT.version);
    if (app) return app;
    const stable = list.filter((b) => !b.experimental);
    return stable[stable.length - 1] || list[list.length - 1] || null;
  }
  // the engine a project was created with (null when it cannot be told)
  function projectEngine(p, list) {
    list = list || [];
    const find = (b) => (b && list.find((x) => x.name === b.name && x.version === b.version)) || null;
    if (p && p.bundle) return find(p.bundle) || { name: p.bundle.name, version: p.bundle.version, missing: true };
    const runs = ((p && p.runs) || []).filter((r) => r && r.meta && r.meta.bundle && r.meta.bundle.name === 'medgas-architect')
      .sort((a, b) => String(a.id).localeCompare(String(b.id)));
    if (runs.length) return find(runs[0].meta.bundle) || { name: runs[0].meta.bundle.name, version: runs[0].meta.bundle.version, missing: true };
    return null;
  }
  // the engine the next run of a project uses: its own engine when installed, else the default
  function engineFor(p, list, saved) {
    const own = projectEngine(p, list);
    return own && !own.missing ? own : pickDefault(list, saved);
  }
  // The engines a NEW project may choose: an experimental engine is left out when a newer experimental engine of the
  // same name is installed (5.1 replaces 5.0 as the experimental choice), unless it is the engineer's saved default.
  // Existing projects keep their engine whatever this list says (engineFor).
  function forNewProject(list, saved) {
    list = list || [];
    // 5.2: an experimental engine is also left out when any newer engine of its name is installed (5.2 replaces 5.0, 5.1)
    const newer = (b) => list.some((x) => x.name === b.name && cmp(x.version, b.version) > 0);
    return list.filter((b) => !b.experimental || !newer(b) || (saved && saved.name === b.name && saved.version === b.version));
  }
  const cmp = (a, b) => {
    const pa = String(a).split('.').map(Number), pb = String(b).split('.').map(Number);
    for (let i = 0; i < Math.max(pa.length, pb.length); i++) { const d = (pa[i] || 0) - (pb[i] || 0); if (d) return d; }
    return 0;
  };
  const api = { APP_DEFAULT, APP_EXPERIMENTAL, flagsFromFeed, withFlags, pickDefault, projectEngine, engineFor, forNewProject };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MGEngines = api;
})(typeof window !== 'undefined' ? window : globalThis);
