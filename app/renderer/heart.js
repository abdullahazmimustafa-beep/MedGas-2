// Heart sound of the app: a lub-dub like a real heartbeat, made in the page (no sound file). It plays on the
// new-project page in step with the pulse line, and all the time a step runs; it stops when the work stops, as one more
// sign that the app is working. One setting (volume, mute) for the whole app.
'use strict';
(function () {
  const PREF = 'medgas.sound';                       // the same setting the new-project page always used
  const BPM = 72;
  const readPref = () => { try { return Object.assign({ muted: false, volume: 0.5 }, JSON.parse(localStorage.getItem(PREF) || '{}')); } catch (e) { return { muted: false, volume: 0.5 }; } };
  const savePref = (p) => { try { localStorage.setItem(PREF, JSON.stringify(p)); } catch (e) { /* this visit only */ } };
  const pref = readPref();
  const Ctx = window.AudioContext || window.webkitAudioContext;
  let ctx = null, master = null, noise = null, loop = 0;
  const listeners = new Set();
  const level = () => (pref.muted ? 0 : pref.volume * 1.4);

  function open() {
    if (ctx || !Ctx) return !!ctx;
    try {
      ctx = new Ctx();
      const lp = ctx.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 260; lp.Q.value = 0.6;   // heard through the chest
      master = ctx.createGain(); master.gain.value = level();
      master.connect(lp); lp.connect(ctx.destination);
      noise = ctx.createBuffer(1, ctx.sampleRate * 0.25, ctx.sampleRate);
      const d = noise.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    } catch (e) { ctx = null; }
    return !!ctx;
  }
  // one heart sound: a falling low tone with two harmonics (so laptop speakers carry it) and a soft noise body
  function sound(t, len, f0, f1, amp) {
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(amp, t + 0.008);
    g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    g.connect(master);
    [[1, 1], [2, 0.38], [3, 0.16]].forEach(([k, a]) => {
      const o = ctx.createOscillator(), og = ctx.createGain();
      o.type = 'sine'; o.frequency.setValueAtTime(f0 * k, t); o.frequency.exponentialRampToValueAtTime(f1 * k, t + len);
      og.gain.value = a; o.connect(og); og.connect(g); o.start(t); o.stop(t + len + 0.02);
    });
    const n = ctx.createBufferSource(); n.buffer = noise;
    const nf = ctx.createBiquadFilter(); nf.type = 'lowpass'; nf.frequency.value = 150;
    const ng = ctx.createGain(); ng.gain.value = 0.55;
    n.connect(nf); nf.connect(ng); ng.connect(g); n.start(t); n.stop(t + len);
  }
  // lub (first sound, longer and lower) then dub (shorter, a little higher), 0.3 s apart
  function beat() {
    if (!open() || level() <= 0) return;
    if (ctx.state === 'suspended') ctx.resume();
    const t = ctx.currentTime + 0.01 + (Math.random() - 0.5) * 0.01;
    sound(t, 0.15, 68, 42, 0.9);
    sound(t + 0.30, 0.11, 84, 56, 0.65);
  }
  // all the time a step runs
  function running(on) {
    if (on && !loop) { beat(); loop = setInterval(beat, 60000 / BPM); }
    if (!on && loop) { clearInterval(loop); loop = 0; }
    listeners.forEach((f) => f());
  }
  function set(patch) {
    Object.assign(pref, patch); savePref(pref);
    if (open() && master) { if (ctx.state === 'suspended') ctx.resume(); master.gain.setTargetAtTime(level(), ctx.currentTime, 0.05); }
    listeners.forEach((f) => f());
  }
  document.addEventListener('pointerdown', () => { if (ctx && ctx.state === 'suspended') ctx.resume(); });
  window.MGHeart = { beat, running, set, pref, BPM, isRunning: () => !!loop, onChange: (f) => { listeners.add(f); return () => listeners.delete(f); } };
})();
