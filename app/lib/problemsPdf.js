// The pages of a step's problems, as HTML printed to PDF by the main process. One section per problem: a problem with
// a place on the drawing is its picture (the drawing cut by runner/preview.py, the marker and label drawn here, the
// floor with a square where the picture is), a problem without one is written out; never both. All text that comes
// from the drawing, the project or the page is escaped; the page holds no script.
'use strict';
const esc = (s) => String(s === null || s === undefined ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// marker over the picture, in the picture's own coordinates (the drawing group is y-flipped: y -> -y)
function marker(svg, res, label, ok) {
  const m = /viewBox="([-\d.e]+) ([-\d.e]+) ([-\d.e]+) ([-\d.e]+)"/.exec(svg);
  if (!m || !res.target) return svg;
  const vw = Number(m[3]);
  const [x0, y0, x1, y1] = res.target.bbox;
  const u = vw / 100, cx = (x0 + x1) / 2, cy = -(y0 + y1) / 2, fs = u * 3, pad = u * 0.6;
  const col = ok ? '#e5213b' : '#c27c00';
  const ty = -y1 - u * 10, w = fs * Math.max(4, String(label).length) * 0.55;
  const g = `<g class="mark"><circle cx="${cx}" cy="${cy}" r="${Math.max(x1 - x0, y1 - y0) / 2 + u * 3}" fill="${col}" fill-opacity="0.12" stroke="${col}" stroke-width="${u * 0.35}"${ok ? '' : ` stroke-dasharray="${u} ${u * 0.6}"`}/>`
    + `<rect x="${x0 - pad}" y="${-y1 - pad}" width="${x1 - x0 + 2 * pad}" height="${y1 - y0 + 2 * pad}" fill="none" stroke="${col}" stroke-width="${u * 0.35}"/>`
    + `<path d="M${cx} ${ty + fs * 0.5} L${cx} ${-y1 - pad - u * 0.4}" stroke="${col}" stroke-width="${u * 0.35}" fill="none"/>`
    + `<rect x="${cx - w / 2 - u}" y="${ty - fs}" width="${w + 2 * u}" height="${fs * 1.45}" rx="${u * 0.8}" fill="${col}"/>`
    + `<text x="${cx}" y="${ty}" font-size="${fs}" fill="#fff" font-weight="700" text-anchor="middle">${esc(label)}</text></g>`;
  return svg.replace(/<\/svg>\s*$/, g + '</svg>');
}

const CSS = `@page{size:A4 landscape;margin:10mm}
body{font-family:-apple-system,"SF Arabic","Geeza Pro","Segoe UI",Tahoma,sans-serif;color:#13222f;margin:0;font-size:11pt}
header.doc{border-bottom:2px solid #0b5f73;padding-bottom:6px;margin-bottom:8px}
header.doc h1{font-size:17pt;margin:0;color:#0b5f73}
header.doc p{margin:2px 0;color:#4a5b68;font-size:10pt}
section{page-break-after:always;break-after:page;display:flex;flex-direction:column;height:178mm}
section:last-child{page-break-after:auto;break-after:auto}
.hd{display:flex;align-items:baseline;gap:10px;margin-bottom:6px}
.n{font-weight:700;color:#0b5f73}.chip{font-size:9pt;border:1px solid #9bb;border-radius:8px;padding:0 8px;color:#355}
h2{font-size:13.5pt;margin:0}
.body{display:flex;gap:12px;flex:1;min-height:0}
.pic{flex:1;position:relative;border:1px solid #c3ccd3;border-radius:6px;overflow:hidden;background:#f7f9fa}
.pic>svg{width:100%;height:100%;display:block}
.inset{position:absolute;top:6px;left:6px;width:28%;background:#0d2236;border-radius:6px;padding:4px}
.inset svg{width:100%;height:auto;max-height:46mm;display:block}
.inset .cap{color:#e6f0f5;font-size:8pt;text-align:center}
.side{width:78mm;font-size:10pt}
.side h3{font-size:10.5pt;margin:6px 0 2px;color:#0b5f73}.side p{margin:0 0 4px}
dl{display:grid;grid-template-columns:auto 1fr;gap:2px 8px;margin:4px 0}dt{color:#5a6b78}dd{margin:0}
.mono{font-family:Menlo,Consolas,monospace;direction:ltr;unicode-bidi:isolate}
.warn{color:#9a5b00;font-weight:600;margin-bottom:4px}
.text{max-width:200mm}.text .detail{font-size:11pt;background:#f1f4f6;border-radius:6px;padding:8px}
svg path{fill:none;vector-effect:non-scaling-stroke;stroke-linecap:round}
.pic path.arch{stroke:#6c7680;stroke-width:.8}.pic path.inner{stroke:#aeb6bd;stroke-width:.6}
.pic path.zone{stroke:#e08a00;stroke-width:1.8;stroke-dasharray:6 3}.pic path.route{stroke:#c02ad0;stroke-width:2}
.pic path[class^="pipe"]{stroke-width:2.2}.pic path[class^="gas"]{stroke-width:1.3}
path.O2{stroke:#1f9e3a}path.N2O{stroke:#1f4fd1}path.MA4{stroke:#222}path.SA7{stroke:#7a3db8}path.VAC{stroke:#c9a400}path.AGSS{stroke:#d1157f}path.CO2{stroke:#7a7a7a}
.pic .labels text{fill:#3d4650;text-anchor:middle}
.inset path.arch{stroke:#8fb0c6;stroke-width:.6}.inset rect.here{fill:rgba(255,59,84,.35);stroke:#ff3b54;stroke-width:2;vector-effect:non-scaling-stroke}`;

function buildHtml(doc, previews) {
  const W = doc.words || {};
  const dir = doc.lang === 'en' ? 'ltr' : 'rtl';
  const unit = esc(doc.unit || '?');
  const sections = (doc.items || []).map((it, i) => {
    const res = previews[i];
    const head = `<div class="hd"><span class="n">${i + 1}</span>${it.chip ? `<span class="chip">${esc(it.chip)}</span>` : ''}<h2>${esc(it.title)}</h2></div>`;
    const why = `<h3>${esc(W.effect)}</h3><p>${esc(it.effect)}</p><h3>${esc(W.action)}</h3><p>${esc(it.action)}</p>`;
    if (!it.textOnly && res && res.ok && res.svg) {
      const pic = marker(res.svg, res, it.label, !!res.verified);
      const inset = res.floor_map ? `<div class="inset">${res.floor_map}<div class="cap">${esc(W.floorMap)} ${esc(res.floor && res.floor.id)}</div></div>` : '';
      const cad = res.cad || {};
      return `<section>${head}<div class="body"><div class="pic">${pic}${inset}</div><div class="side">`
        + (res.verified ? '' : `<p class="warn">${esc(W.unverified)}</p>`)
        + `<dl><dt>${esc(W.floor)}</dt><dd>${esc([res.floor && res.floor.id, res.floor && res.floor.name].filter(Boolean).join(' · '))}</dd>`
        + (it.id ? `<dt>${esc(W.id)}</dt><dd class="mono">${esc(it.id)}</dd>` : '')
        + (cad.centre ? `<dt>${esc(W.centre)}</dt><dd class="mono">${esc(cad.centre.join(', '))} (${unit})</dd><dt>${esc(W.command)}</dt><dd class="mono">${esc(cad.command)}</dd>` : '')
        + `</dl>${why}</div></div></section>`;
    }
    // no picture: words only
    const place = !it.textOnly ? `<p class="warn">${esc(W.noPlace)}</p>` + (it.xy ? `<p class="mono">${esc(it.xy.join(', '))} (${unit})</p>` : '') : '';
    return `<section>${head}<div class="text">${it.detail ? `<p class="detail">${esc(it.detail)}</p>` : ''}${place}${why}</div></section>`;
  }).join('');
  return `<!doctype html><html lang="${doc.lang === 'en' ? 'en' : 'ar'}" dir="${dir}"><head><meta charset="utf-8"><style>${CSS}</style></head><body>`
    + `<header class="doc"><h1>${esc(doc.title)}</h1><p>${esc(doc.project)} · ${esc(W.count)}</p><p>${esc(W.made)}</p></header>${sections}</body></html>`;
}

module.exports = { buildHtml, esc };
