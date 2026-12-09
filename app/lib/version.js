// Version order of the application and the bundles: dotted numbers, then the pre-release rule of semantic versioning
// (2.0.0-alpha.4 < 2.0.0; alpha.3 < alpha.4 < beta.1; numeric identifiers compare as numbers, below text ones).
'use strict';
function parts(v) {
  const s = String(v || '').trim().replace(/^v/i, '').replace(/\+.*$/, '');     // a leading v and build metadata do not order
  const i = s.indexOf('-');
  const core = (i < 0 ? s : s.slice(0, i)).split('.').map((x) => Number(x) || 0);
  const pre = i < 0 ? [] : s.slice(i + 1).split('.');
  return { core, pre };
}
function compare(a, b) {
  const x = parts(a), y = parts(b);
  for (let i = 0; i < Math.max(x.core.length, y.core.length); i++) {
    const p = x.core[i] || 0, q = y.core[i] || 0;
    if (p !== q) return p > q ? 1 : -1;
  }
  if (!x.pre.length || !y.pre.length) return x.pre.length === y.pre.length ? 0 : (x.pre.length ? -1 : 1);   // a release ranks above its pre-releases
  for (let i = 0; i < Math.max(x.pre.length, y.pre.length); i++) {
    if (i >= x.pre.length) return -1;
    if (i >= y.pre.length) return 1;
    const p = x.pre[i], q = y.pre[i], pn = /^\d+$/.test(p), qn = /^\d+$/.test(q);
    if (pn && qn) { if (Number(p) !== Number(q)) return Number(p) > Number(q) ? 1 : -1; continue; }
    if (pn !== qn) return pn ? -1 : 1;
    if (p !== q) return p > q ? 1 : -1;
  }
  return 0;
}
const newer = (a, b) => compare(a, b) > 0;      // is version a newer than b
module.exports = { compare, newer };
