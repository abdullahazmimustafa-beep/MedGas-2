// Which engine a page offers and runs. Pure functions: no DOM, so they run in the page (window.MGEngines), in the main
// process and under `node --test`.
//  - The update feed may mark an engine entry "experimental" (updates.json). The app keeps those flags from the last feed
//    it read (flagsFromFeed) and adds them to the installed engines it lists (withFlags).
//  - The default engine is the one the engineer saved in the settings; with none saved it is the newest installed engine
//    whose feed entry is not experimental (an experimental engine is used only when chosen explicitly).
//  - An existing project keeps the engine it was created with: project.bundle, or for a project made before the app
//    recorded it, the engine of its first run. Only a project with neither falls back to the default.
'use strict';
(function (root) {
  const key = (name, version) => `${name}@${version}`;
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
      return Object.assign({}, b, { experimental: !!(f && f.experimental) || b.experimental === true });
    });
  }
  // list: the installed engines of one name, oldest first (bundle.py list order)
  function pickDefault(list, saved) {
    list = list || [];
    const s = saved && list.find((b) => b.name === saved.name && b.version === saved.version);
    if (s) return s;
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
    const newer = (b) => list.some((x) => x.name === b.name && x.experimental && cmp(x.version, b.version) > 0);
    return list.filter((b) => !b.experimental || !newer(b) || (saved && saved.name === b.name && saved.version === b.version));
  }
  const cmp = (a, b) => {
    const pa = String(a).split('.').map(Number), pb = String(b).split('.').map(Number);
    for (let i = 0; i < Math.max(pa.length, pb.length); i++) { const d = (pa[i] || 0) - (pb[i] || 0); if (d) return d; }
    return 0;
  };
  const api = { flagsFromFeed, withFlags, pickDefault, projectEngine, engineFor, forNewProject };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.MGEngines = api;
})(typeof window !== 'undefined' ? window : globalThis);
