// Start-screen animation, from the owner's MedGas-Blueprint-Photo.html: pipe flow, monitor heartbeat, valve glow
// and logo pulse drawn on a canvas over the artwork (1672 x 941). Coordinates are those of that file.
'use strict';
window.startAnimation = function (canvas, artwork, lastProject) {
  const pipes = [[[1671, 149], [1398, 239], [1389, 244], [1381, 253], [1376, 263], [1375, 274], [1375, 645]],
    [[1671, 197], [1467, 254], [1457, 259], [1450, 267], [1446, 277], [1445, 287], [1445, 645]],
    [[1671, 234], [1533, 269], [1524, 274], [1517, 282], [1512, 292], [1512, 645]]];
  const colors = ['#75fff2', '#8cd7ff', '#ffbe40'];
  const ctx = canvas.getContext('2d');
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let elapsed = 0.6, previous = 0, frame = 0, stopped = false;

  function pathPoint(path, t) {
    const lens = path.slice(1).map((b, i) => Math.hypot(b[0] - path[i][0], b[1] - path[i][1]));
    let d = Math.max(0, Math.min(1, t)) * lens.reduce((a, b) => a + b, 0);
    for (let i = 0; i < lens.length; i++) {
      if (d <= lens[i]) { const a = path[i], b = path[i + 1]; return a.map((v, j) => v + (b[j] - v) * d / lens[i]); }
      d -= lens[i];
    }
    return path[path.length - 1];
  }
  function line(path, color, width, blur) {
    ctx.beginPath(); path.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.lineWidth = width; ctx.shadowColor = ctx.strokeStyle = color; ctx.shadowBlur = blur; ctx.stroke();
  }
  function trace(path, t, tail, color, width) {
    const lo = Math.max(0, t - tail);
    const pts = Array.from({ length: 36 }, (_, i) => pathPoint(path, lo + (t - lo) * i / 35));
    line(pts, color, width, 7);
  }
  function ring(x, y, r, color) {
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.strokeStyle = color; ctx.shadowColor = color; ctx.shadowBlur = 8; ctx.lineWidth = 1.8; ctx.stroke();
  }
  const beat = [[0, 0], [23, 0], [29, -4], [35, 0], [45, 0], [49, 5], [54, -25], [60, 14], [65, -4], [69, 0], [80, 0], [87, -6], [94, 0], [108, 0]];
  const rhythm = Array.from({ length: 4 }, (_, cycle) => beat.map(([x, y]) => [620 + cycle * 108 + x, 506 + y])).flat();
  function heartbeat(seconds) {
    if (!artwork.complete || artwork.naturalWidth === 0) return;
    ctx.drawImage(artwork, 545, 543, 590, 22, 545, 463, 590, 80);     // local blueprint texture under the trace
    line(rhythm, '#216064', 1.5, 0);
    const head = 620 + (seconds % 3.6) / 3.6 * 432;
    ctx.save();
    ctx.beginPath(); ctx.rect(head - 64, 470, 64, 65); ctx.clip();
    const fade = ctx.createLinearGradient(head - 64, 0, head, 0);
    fade.addColorStop(0, 'rgba(77,239,215,0)'); fade.addColorStop(0.66, '#40ddc5'); fade.addColorStop(1, '#bcfff0');
    ctx.shadowBlur = 5; ctx.shadowColor = '#39e3c9'; ctx.strokeStyle = fade; ctx.lineWidth = 3.2;
    ctx.beginPath(); rhythm.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.stroke();
    ctx.restore();
  }
  // English interface: the artwork's printed Arabic labels are covered with their own background colour and drawn again in
  // English, and the language switch shows EN as the chosen side. Positions are artwork pixels, measured on the file.
  const english = !!(window.MGLang && window.MGLang.get() === 'en');
  const FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif';
  function label(box, bg, text, color, font, align) {
    const [x, y, w, h] = box;
    ctx.fillStyle = bg; ctx.fillRect(x, y, w, h);
    ctx.fillStyle = color; ctx.font = font; ctx.textBaseline = 'middle'; ctx.direction = 'ltr';
    ctx.textAlign = align || 'center';
    ctx.fillText(text, align === 'left' ? x : align === 'right' ? x + w : x + w / 2, y + h / 2 + 1);
  }
  function englishLabels() {
    ctx.globalAlpha = 1; ctx.shadowBlur = 0;
    label([1238, 30, 86, 34], '#001733', 'Home', '#fbfbfa', `600 21px ${FONT}`, 'right');
    label([1062, 30, 82, 34], '#001633', 'Projects', '#c9d3dc', `500 21px ${FONT}`, 'right');
    label([878, 30, 88, 34], '#001633', 'Settings', '#c9d3dc', `500 21px ${FONT}`, 'right');
    label([590, 360, 505, 42], '#001735', 'Medical gas network design for hospitals', '#e9eef2', `500 26px ${FONT}`);
    label([660, 610, 370, 52], '#00bea7', '+   Start a new project', '#ffffff', `700 30px ${FONT}`);
    label([790, 722, 128, 30], '#001735', 'Last project', '#c9d3dc', `500 19px ${FONT}`, 'right');
    // language switch: EN chosen
    ctx.fillStyle = '#001531'; ctx.fillRect(50, 28, 118, 38);
    ctx.beginPath(); ctx.roundRect(53, 30, 111, 33, 16.5); ctx.strokeStyle = '#3a4d63'; ctx.lineWidth = 1.5; ctx.stroke();
    ctx.beginPath(); ctx.roundRect(54, 31, 55, 31, 15.5); ctx.fillStyle = '#00dbc3'; ctx.fill();
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.font = `700 17px ${FONT}`;
    ctx.fillStyle = '#04222a'; ctx.fillText('EN', 81, 47); ctx.fillStyle = '#9ea7b1'; ctx.fillText('AR', 136, 47);
  }
  function paint(s) {
    ctx.clearRect(0, 0, 1672, 941); ctx.save(); heartbeat(s);
    pipes.forEach((pipe, i) => {                                         // gas flowing in the three service pipes
      const t = (s / 3.92 + i * 0.28) % 1;
      const p = i < 2 ? [...pipe].reverse() : pipe;
      ctx.globalAlpha = 1;
      for (const q of [t, (t + 0.5) % 1]) { trace(p, q, 0.047, '#173846', 9); trace(p, q, 0.047, '#ffffff', 5); }
    });
    [1375, 1445, 1512].forEach((x, i) => {                               // valves
      const t = (s / 4 + i / 3) % 1; ctx.globalAlpha = 0.8 * Math.sin(t * Math.PI) ** 2; ring(x, 590, 7 + 19 * t, colors[i]);
    });
    [[809, 218], [842, 199], [873, 179]].forEach(([x, y], i) => {        // logo
      const t = (s / 3.8 + i * 0.18) % 1; ctx.globalAlpha = 0.7 * Math.sin(t * Math.PI) ** 3; ring(x, y, 12 + 9 * t, colors[0]);
    });
    [[1353, 460, 45, 33], [1421, 455, 44, 34], [1488, 450, 45, 35]].forEach((r) => ctx.clearRect(...r));   // keep the printed labels readable
    if (lastProject && artwork.complete && artwork.naturalWidth) {      // the artwork prints a sample project name: show the real one
      ctx.globalAlpha = 1; ctx.shadowBlur = 0;
      ctx.drawImage(artwork, 726, 806, 240, 48, 726, 751, 240, 48);
      ctx.fillStyle = '#4fe6d6'; ctx.font = '600 21px system-ui, "SF Arabic", "Geeza Pro", Tahoma, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.direction = english ? 'ltr' : 'rtl';
      const name = lastProject.length > 22 ? lastProject.slice(0, 21) + '…' : lastProject;
      ctx.fillText(name, 846, 774);
    }
    if (english) englishLabels();
    ctx.restore();
  }
  function tick(now) {
    if (stopped) return;
    if (previous) elapsed += Math.min((now - previous) / 1000, 0.1);
    previous = now; paint(elapsed); frame = requestAnimationFrame(tick);
  }
  function start() { cancelAnimationFrame(frame); previous = 0; paint(elapsed); if (!still && !document.hidden && !stopped) frame = requestAnimationFrame(tick); }
  const onVis = () => start();
  document.addEventListener('visibilitychange', onVis);
  artwork.addEventListener('load', start);
  start();
  return function stop() { stopped = true; cancelAnimationFrame(frame); document.removeEventListener('visibilitychange', onVis); };
};
