/* Cut To Edit - Copyright (c) 2026 Prasheek Kamble. All rights reserved.
   Source-available under the Cut To Edit Source-Available License (see LICENSE). You may use it; you may not
   copy, redistribute, sell or publish modified versions of this code without written permission. */
/* Cut To Edit "Style Mixer" text styles - usable by EVERY template (plan.caption_style, or style on one caption).
   Fonts: the real Helvetica Neue / Arial / Times New Roman when they are installed on this computer (Mac and
   Windows have them), otherwise the free look-alikes that ship with Cut To Edit. No font files are bundled.
   - CAP.digicam       Digicam Recap: huge red bold title, small white chapter labels, small sign-off (c.kind).
   - CAP.thin_caps     STRIDE: thin, widely spaced capitals on the centre line, word by word as spoken.
   - CAP.serif_header  Director's Cut: a two-line serif heading above the picture band.
   - CAP.oneday        One Day: six small words at fixed places whose heights jump at every cut, plus a footer line.
   - CAP.clock         One Day: a small mint clock time above a one-line note.
   - CAP.matched       Type Matcher: text drawn the way a cloned reel draws it - colour, outline, weight, plate,
                       capitals, condensed or serif, and how it appears (word by word, pop, or hard cut). */
(function(){
const V = (k, d) => (window.__THEME && window.__THEME[k]) || d;
const cl = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const mk = h => { const d = document.createElement('div'); d.innerHTML = h.trim(); return d.firstChild; };
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;');
const HELV = () => V('mixSans', "'Helvetica Neue', Helvetica, Arial, 'Inter Tight', 'Inter', sans-serif");
const ARIAL = () => V('mixBold', "Arial, 'Helvetica Neue', Helvetica, 'Inter Tight', sans-serif");
const TIMES = () => V('mixSerif', "'Times New Roman', Times, 'Garamond', 'Caslon Cond', serif");
const textOf = c => c.text != null ? String(c.text) : (c.words || []).map(o => o.w).join(' ');
const rnd = seed => () => { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; };
const cuts = c => (c.cuts || (window.PLAN && window.PLAN.cut_times) || []).slice().sort((a, b) => a - b);

/* Digicam Recap: kind 'title' (red, 156 px), 'chapter' (white, 62 px), 'end' (white, 54 px). Hard on / off. */
window.CAP.digicam = (t, c) => {
  const kind = c.kind || 'chapter', tx = esc(textOf(c)); if (!tx) return null;
  const fs = c.size ?? (kind === 'title' ? 156 : kind === 'end' ? 54 : 62);
  const col = kind === 'title' ? V('digicamRed', '#DF0419') : V('digicamInk', '#FFFFFF');
  const y = c.y ?? 960, track = kind === 'title' ? -0.045 : -0.02;
  let s = `<div class="abs" style="left:540px;top:${y}px;transform:translate(-50%,-50%);white-space:nowrap;max-width:1010px;
    font:700 ${fs}px/1 ${ARIAL()};letter-spacing:${track}em;color:${col}">${tx}</div>`;
  (c.corners || []).slice(0, 4).forEach((w, i) => {
    const pos = [['left:44px', 'top:64px'], ['right:44px', 'top:64px'], ['left:44px', 'bottom:70px'], ['right:44px', 'bottom:70px']][i];
    s += `<div class="abs" style="${pos[0]};${pos[1]};font:700 26px/1 ${ARIAL()};color:${col};letter-spacing:.02em">${esc(w)}</div>`; });
  return mk(`<div class="abs" style="inset:0">${s}</div>`);
};

/* STRIDE: thin spaced capitals along the centre line; each word appears when it is spoken. */
window.CAP.thin_caps = (t, c) => {
  const ws = c.words && c.words.length ? c.words : textOf(c).split(/\s+/).filter(Boolean).map((w, i, a) => ({ w, t: c.t0 + i * (c.t1 - c.t0) * .5 / a.length }));
  if (!ws.length) return null;
  const chars = ws.reduce((a, o) => a + String(o.w).length, 0), est = sz => chars * sz * 1.0 + ws.length * sz * 2.2;
  let fs = c.size ?? 38; if (est(fs) > 1000) fs = Math.max(16, fs * 1000 / est(fs));             // always fits the width
  const y = c.y ?? 960, out = cl((c.t1 - t) / .12);
  let s = '';
  ws.forEach((o, i) => { const p = cl((t - o.t + .02) / .08), key = o.k === 'b' || (c.bold_last !== false && ws.length > 1 && i === ws.length - 1);
    s += `<span style="display:inline-block;margin:0 ${fs * .9}px;opacity:${p};font-weight:${key ? 500 : 300}">${esc(String(o.w).toUpperCase())}</span>`; });
  const band = c.band === false ? '' : `<div class="abs" style="left:0;right:0;top:${y - 360}px;height:720px;background:radial-gradient(ellipse 80% 50% at 50% 50%,rgba(0,0,0,.38),rgba(0,0,0,0) 70%)"></div>`;
  return mk(`<div class="abs" style="inset:0;opacity:${out}">${band}<div class="abs" style="left:540px;top:${y}px;transform:translate(-50%,-50%);white-space:nowrap;
    font:300 ${fs}px/1 ${HELV()};letter-spacing:.32em;color:${V('thinInk', '#F4F1EA')}">${s}</div></div>`);
};

/* Director's Cut: two short serif lines above the picture band, steady, no animation. */
window.CAP.serif_header = (t, c) => {
  let lines = c.lines || textOf(c).split('\n'); if (lines.length === 1 && lines[0].length > 26) {
    const w = lines[0].split(' '), half = Math.ceil(w.length / 2); lines = [w.slice(0, half).join(' '), w.slice(half).join(' ')]; }
  const fr = (window.PLAN && window.PLAN.frame) || {}, fs = c.size ?? 42;
  const bandTop = fr.aspect ? 1920 * (fr.y ?? .5) - 1080 / fr.aspect / 2 : 585;          // sits just above the picture band
  const y = c.y ?? (bandTop - fs * 2.6);
  const s = lines.slice(0, 2).map(l => `<div>${esc(l)}</div>`).join('');
  return mk(`<div class="abs" style="left:540px;top:${y}px;transform:translateX(-50%);text-align:center;white-space:nowrap;
    font:400 ${fs}px/1.12 ${TIMES()};letter-spacing:-.01em;color:${V('headerInk', '#FFFFFF')}">${s}</div>`);
};

/* One Day: six words at fixed x; every cut moves each word to a new height. Optional footer line. */
window.CAP.oneday = (t, c) => {
  const ws = (c.words && c.words.length ? c.words.map(o => o.w) : textOf(c).split(/\s+/)).filter(Boolean).slice(0, 6);
  if (!ws.length) return null;
  const n = ws.length, fs = c.size ?? 33, cs = cuts(c);
  const xs = ws.map((w, i) => n === 1 ? 540 : 150 + i * 780 / (n - 1));
  let k = 0; cs.forEach(b => { if (t >= b) k++; }); if (!cs.length) k = Math.floor((t - c.t0) / (c.every ?? .45));
  const r = rnd(1000 + k * 37); let s = '';
  ws.forEach((w, i) => { const y = (c.y ?? 850) + (r() - .5) * (c.spread ?? 220);
    s += `<div class="abs" style="left:${xs[i] ?? 540}px;top:${y}px;transform:translate(-50%,-50%);white-space:nowrap;font:400 ${fs}px/1 ${HELV()};color:#fff;text-shadow:0 1px 8px rgba(0,0,0,.35)">${esc(w)}</div>`; });
  if (c.footer) s += `<div class="abs" style="left:414px;top:1375px;transform:translate(-50%,-50%);white-space:nowrap;font:400 ${c.footer_size ?? 30}px/1 ${HELV()};color:#fff">${esc(c.footer)}</div>`;
  return mk(`<div class="abs" style="inset:0">${s}</div>`);
};

/* One Day: mint clock time (bold) above a short note, centred. */
window.CAP.clock = (t, c) => {
  const time = c.time || (textOf(c).match(/\b\d{1,2}:\d{2}\b/) || [''])[0], note = c.note ?? textOf(c).replace(time, '').trim();
  const y = c.y ?? 942, fs = c.size ?? 29, sh = 'text-shadow:0 0 10px rgba(0,0,0,.55),0 1px 3px rgba(0,0,0,.6)';
  return mk(`<div class="abs" style="left:540px;top:${y}px;transform:translateX(-50%);text-align:center;white-space:nowrap">
    <div style="font:700 ${fs}px/1 ${HELV()};color:${V('clockMint', '#32FFAA')};${sh}">${esc(time)}</div>
    <div style="margin-top:${fs * .55}px;font:400 ${c.note_size ?? 30}px/1 ${HELV()};color:#fff;${sh}">${esc(note)}</div></div>`);
};
/* Type Matcher: c.look (or PLAN.text_look) = {color, outline, box, weight, caps, condensed, serif, anim} measured
   from the reel. The family is chosen from what the reel's letters look like; fonts already ship with Cut To Edit. */
window.CAP.matched = (t, c) => {
  const L = Object.assign({}, (window.PLAN && window.PLAN.text_look) || {}, c.look || {});
  const tx = textOf(c); if (!tx) return null;
  const w = L.weight || 700;
  const fam = L.serif ? TIMES() : L.condensed ? (w >= 600 ? "'Bebas', 'Oswald', 'Anton', sans-serif" : "'Oswald', 'Bebas', sans-serif")
    : w >= 800 ? "'Montserrat', 'Archivo Black', 'Inter Tight', sans-serif" : w <= 300 ? HELV() : "'Inter', " + HELV();
  let fs = c.size ?? (c.kind === 'title' ? 96 : 54); const y = c.y ?? 1440, out = cl((c.t1 - t) / .1);
  const nl = Math.max(1, Math.min(3, c.lines ?? L.lines ?? 1)), allW = tx.split(/\s+/).filter(Boolean);
  const per = (L.condensed ? .46 : L.serif ? .5 : .62) * (L.caps ? 1.1 : 1), est = tx.length / nl * fs * per + (L.box ? fs * .64 : 0);
  if (est > 1000) fs = Math.max(18, fs * 1000 / est);          // one line, like the reel: shrink to fit the width
  const anim = L.anim || 'cut', col = L.color || '#ffffff';
  const stroke = L.outline ? `-webkit-text-stroke:${Math.max(2, fs * .06)}px ${L.outline};paint-order:stroke fill;` :
    (L.box ? '' : 'text-shadow:0 2px 10px rgba(0,0,0,.55);');
  const plate = L.box ? `background:${L.box};padding:${fs * .18}px ${fs * .32}px;border-radius:${fs * .12}px;` : '';
  const ws = c.words && c.words.length ? c.words : tx.split(/\s+/).filter(Boolean).map((x, i, a) => ({ w: x, t: c.t0 + i * Math.min(.18, (c.t1 - c.t0) * .5 / a.length) }));
  let body = '';
  if (anim === 'word') ws.forEach(o => { const p = cl((t - o.t + .02) / .07);
    body += `<span style="display:inline-block;margin:0 ${fs * .14}px;opacity:${p}">${esc(L.caps ? String(o.w).toUpperCase() : o.w)}</span>`; });
  else if (nl > 1 && allW.length > 1) {                       // the reel's block of 2-3 lines, balanced
    const per_ = Math.ceil(allW.length / nl), rows = [];
    for (let i = 0; i < allW.length; i += per_) rows.push(allW.slice(i, i + per_).join(' '));
    body = rows.map(r => `<div>${esc(L.caps ? r.toUpperCase() : r)}</div>`).join('');
  } else body = esc(L.caps ? tx.toUpperCase() : tx);
  const p0 = cl((t - c.t0) / .14), sc = anim === 'pop' ? .8 + .2 * (1 - Math.pow(1 - p0, 3)) + .06 * Math.sin(p0 * Math.PI) : 1;
  if (t < c.t0 - .02) return null;
  return mk(`<div class="abs" style="left:540px;top:${y}px;transform:translate(-50%,-50%) scale(${sc});opacity:${out * (anim === 'pop' ? p0 : 1)};
    white-space:nowrap;text-align:center;${plate}font:${w} ${fs}px/1.08 ${fam};letter-spacing:${L.condensed ? '.01em' : L.caps ? '.04em' : '-.01em'};
    color:${col};${stroke}">${body}</div>`);
};
})();
