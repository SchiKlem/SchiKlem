import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const mass = JSON.parse(readFileSync(path.join(here, 'fenster/masse.json'), 'utf8'));
const uri = (name) => `data:image/webp;base64,${readFileSync(path.join(here, `fenster/${name}.webp`)).toString('base64')}`;

// Aus GravityDesktop/Program.cs. Sleep(10) dauert unter Windows rund 15,6 ms.
const GRAVITY = 0.9, BOUNCE = -0.6, FRICTION = 0.97, FLOOR = 1400, WALL = 2560;
const TICK = 0.0156;

const VIEW = { x: 0, y: 390, w: 2560, h: 1050 };
const LOOP = 17;
const START = 4.6;

// Reihenfolge = von hinten nach vorn
const windows = [
  { id: 'gamehub', x: 690, drop: 0.1 },
  { id: 'gluecksrad', x: 60, drop: 0.55 },
  { id: 'gta', x: 1590, drop: 0.95 },
  { id: 'bordkarte', x: 1000, drop: 1.25 }, // liegt hinter der BadUI Gallery und taucht erst beim Wurf auf
  { id: 'overlay', x: 1650, drop: 1.5 },
  { id: 'konsole', x: 40, drop: 1.95 },
  { id: 'badui', x: 985, drop: 2.5 },
].map((w) => ({ ...w, w: mass[w.id][0], h: mass[w.id][1], y: FLOOR - mass[w.id][1] }));

function fall({ x, y, vx, vy, w, h }) {
  const points = [[x, y]];
  let still = 0;
  while (still < 12 && points.length < 1500) {
    vy += GRAVITY;
    vx *= FRICTION;
    x += vx;
    y += vy;
    if (y + h > FLOOR) {
      y = FLOOR - h;
      vy *= BOUNCE;
      vx *= 0.9;
      if (Math.abs(vy) < 1) vy = 0;
    }
    if (x < -WALL) { x = -WALL; vx *= BOUNCE; }
    if (x + w > WALL) { x = WALL - w; vx *= BOUNCE; }
    points.push([x, y]);
    const [px, py] = points.at(-2);
    still = Math.hypot(x - px, y - py) < 0.4 ? still + 1 : 0;
  }
  return points;
}

// Behält nur die Punkte, die man für eine glatte Bahn braucht (Ramer-Douglas-Peucker über die Zeit).
function simplify(track, tolerance) {
  const keep = new Set([0, track.length - 1]);
  const stack = [[0, track.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop();
    let worst = tolerance, index = -1;
    for (let i = a + 1; i < b; i++) {
      const f = (track[i][0] - track[a][0]) / (track[b][0] - track[a][0]);
      const d = Math.hypot(...[1, 2].map((k) => track[i][k] - track[a][k] - f * (track[b][k] - track[a][k])));
      if (d > worst) { worst = d; index = i; }
    }
    if (index > 0) { keep.add(index); stack.push([a, index], [index, b]); }
  }
  return [...keep].sort((a, b) => a - b).map((i) => track[i]);
}

const n = (v, d = 1) => String(+v.toFixed(d));
const frames = (name, list, total, css) => `@keyframes ${name}{${list.map(([t, ...v]) => `${n((t / total) * 100, 3)}%{${css(...v)}}`).join('')}}`;
const move = (x, y) => `transform:translate(${n(x)}px,${n(y)}px)`;

const styles = [];

// ---------- Auftakt: alles fällt einmal ----------
for (const win of windows) {
  const track = fall({ x: win.x, y: VIEW.y - win.h - 60, vx: 0, vy: 0, w: win.w, h: win.h }).map(([, y], i) => [i * TICK, 0, y - win.y]);
  const total = track.at(-1)[0];
  track.at(-1)[2] = 0;
  styles.push(frames(`fall-${win.id}`, simplify(track, 1.2), total, move), `.${win.id}{animation:fall-${win.id} ${n(total, 2)}s ${win.drop}s linear backwards}`);
}

// ---------- Schleife: pumpen, scheitern, werfen ----------
const bad = windows.find((w) => w.id === 'badui');
const { k, bar, btn } = mass.pump;
const inWindow = ([x, y, w, h]) => ({ x: x * k, y: 48 + y * k, w: w * k, h: h * k });
const barBox = inWindow(bar), btnBox = inWindow(btn);
const button = [bad.x + btnBox.x + btnBox.w * 0.6, bad.y + btnBox.y + btnBox.h * 0.55];

// +5 % pro Klick, alle 50 ms fließt 1 % zurück. Genau wie in der BadUI Gallery.
const clicks = [];
const progress = [[0, 5]];
let value = 0, time = 0, nextClick = 0;
while (value < 100) {
  if (time >= nextClick - 1e-9) {
    clicks.push(time);
    value += 5;
    nextClick += 0.105 + 0.02 * Math.sin(clicks.length * 2.1);
  } else if (Math.round(time * 1000) % 50 === 0 && value > 0) value -= 1;
  progress.push([time, Math.min(value, 100)]);
  time += 0.005;
}
const full = time;
const alertIn = full + 0.12, alertOut = alertIn + 2.3, grab = alertOut + 1.15, release = grab + 0.85;

const grip = [bad.w * 0.42, 24];
const wind = [bad.x + 150, bad.y - 40];
const let0 = [bad.x - 130, bad.y - 220];

// Wurf suchen, der nach dem Abpraller an der linken Wand wieder am alten Platz endet.
function findThrow() {
  let best = null;
  for (let vy = -30; vy >= -46; vy -= 1) {
    for (let vx = -150; vx >= -420; vx -= 1) {
      const path = fall({ x: let0[0], y: let0[1], vx, vy, w: bad.w, h: bad.h });
      const miss = Math.abs(path.at(-1)[0] - bad.x);
      if (Math.min(...path.map((p) => p[0])) <= -WALL && (!best || miss < best.miss)) best = { miss, vx, vy, path };
    }
  }
  return best;
}
const flight = findThrow();
const landed = release + flight.path.length * TICK;
console.log(`Balken voll nach ${n(full, 2)} s und ${clicks.length} Klicks. Wurf ${flight.vx}/${flight.vy}, landet nach ${n(landed - release, 2)} s, Abweichung ${n(flight.miss, 2)} px. Ende bei ${n(landed, 2)} von ${LOOP} s`);
if (landed + 2.4 > LOOP) throw new Error('Schleife zu kurz');

const ease = (t) => t * t * (3 - 2 * t);
const drag = [];
for (let i = 0; i <= 26; i++) {
  const t = i / 26;
  const [x, y] = t < 0.62
    ? [bad.x + (wind[0] - bad.x) * ease(t / 0.62), bad.y + (wind[1] - bad.y) * ease(t / 0.62)]
    : [wind[0] + (let0[0] - wind[0]) * ((t - 0.62) / 0.38) ** 2, wind[1] + (let0[1] - wind[1]) * ((t - 0.62) / 0.38) ** 2];
  drag.push([grab + t * (release - grab), x - bad.x, y - bad.y]);
}
const flying = flight.path.slice(1).map(([x, y], i) => [release + (i + 1) * TICK, x - bad.x, y - bad.y]);
flying.push([landed + 0.02, 0, 0]);
styles.push(
  frames('throw', [[0, 0, 0], ...simplify([...drag, ...flying], 1.5), [LOOP, 0, 0]], LOOP, move),
  `.throw{animation:throw ${LOOP}s ${START}s linear infinite}`,
);

const steps = simplify(progress.map(([t, v]) => [t, v, 0]), 0.6).map(([t, v]) => [t, v]);
styles.push(
  frames('pump', [...steps, [LOOP, 100]], LOOP, (v) => `transform:scaleX(${n(v / 100, 3)})`),
  `.pump{transform:scaleX(0);transform-origin:${n(barBox.x)}px 0;animation:pump ${LOOP}s ${START}s linear infinite}`,
  frames('alert', [[0, 0], [alertIn, 0], [alertIn + 0.01, 1], [alertOut, 1], [alertOut + 0.01, 0], [LOOP, 0]], LOOP, (v) => `opacity:${v}`),
  `.meldung{opacity:0;animation:alert ${LOOP}s ${START}s linear infinite}`,
);

// ---------- Mauszeiger ----------
const [aw, ah] = mass.meldung;
const alertPos = [bad.x + bad.w / 2 - aw / 2 + 40, bad.y + 150];
const ok = [alertPos[0] + aw - 95, alertPos[1] + ah - 36];
const hold = [bad.x + grip[0], bad.y + grip[1]];
const cursor = [];
for (const c of clicks) cursor.push([c, button[0], button[1] + 9], [c + 0.05, button[0], button[1]]);
const glide = (t0, t1, from, to) => { for (let i = 0; i <= 8; i++) cursor.push([t0 + ((t1 - t0) * i) / 8, from[0] + (to[0] - from[0]) * ease(i / 8), from[1] + (to[1] - from[1]) * ease(i / 8)]); };
glide(alertIn + 1.35, alertOut - 0.2, button, ok);
glide(alertOut + 0.55, grab - 0.12, ok, hold);
for (const [t, x, y] of simplify(drag, 1.5)) cursor.push([t, hold[0] + x, hold[1] + y]);
const letGo = cursor.at(-1).slice(1);
glide(landed + 0.7, landed + 1.7, letGo, button);
cursor.push([LOOP, button[0], button[1]]);
styles.push(
  frames('cursor', cursor, LOOP, move),
  frames('enter', [[0, 2720, 700], [1, 2720, 700], [1.35, 2300, 830], [1.7, 1800, 1010], [2, ...button]], 2, move),
  `.cursor{${move(...button)};animation:enter 2s ${START - 2}s linear backwards,cursor ${LOOP}s ${START}s linear infinite}`,
  frames('ctrl', [[0, 0], [grab - 0.25, 0], [grab - 0.24, 1], [landed + 0.2, 1], [landed + 0.21, 0], [LOOP, 0]], LOOP, (v) => `opacity:${v}`),
  `.ctrl{opacity:0;animation:ctrl ${LOOP}s ${START}s linear infinite}`,
);

// ---------- Szene ----------
const M = mass.margin;
const picture = (id, x, y) => `<image href="${uri(id)}" x="${n(x - M)}" y="${n(y - M)}" width="${mass[id][0] + 2 * M}" height="${mass[id][1] + 2 * M}"/>`;
const body = windows.map((win) => {
  if (win.id !== 'badui') return `<g class="${win.id}">${picture(win.id, win.x, win.y)}</g>`;
  const fill = `<g transform="translate(${n(win.x)} ${n(win.y)})"><g clip-path="url(#bar)"><rect class="pump" x="${n(barBox.x)}" y="${n(barBox.y)}" width="${n(barBox.w)}" height="${n(barBox.h)}" fill="#00ff99"/></g></g>`;
  return `<g class="${win.id}"><g class="throw">${picture(win.id, win.x, win.y)}${fill}</g></g>`;
}).join('\n');

const label = 'Ein Windows-Desktop. Projektfenster fallen von oben herein. Jemand pumpt einen Ladebalken auf 100 Prozent, bekommt die Meldung: Download fehlgeschlagen, Sie haben zu schnell gepumpt. Dann wirft er das Fenster weg.';
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${VIEW.x} ${VIEW.y} ${VIEW.w} ${VIEW.h}" width="${VIEW.w / 2}" height="${VIEW.h / 2}" role="img" aria-label="${label}">
<title>${label}</title>
<style>${styles.join('\n')}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>
<defs><clipPath id="view"><rect x="${VIEW.x}" y="${VIEW.y}" width="${VIEW.w}" height="${VIEW.h}" rx="24"/></clipPath>
<clipPath id="bar"><rect x="${n(barBox.x)}" y="${n(barBox.y)}" width="${n(barBox.w)}" height="${n(barBox.h)}" rx="${n(barBox.h / 2)}"/></clipPath></defs>
<g clip-path="url(#view)">
<rect x="${VIEW.x}" y="${VIEW.y}" width="${VIEW.w}" height="${VIEW.h}" fill="#6d5a62"/>
<rect x="${VIEW.x}" y="${FLOOR}" width="${VIEW.w}" height="${VIEW.y + VIEW.h - FLOOR}" fill="#1c1518"/>
${body}
<g class="meldung">${picture('meldung', ...alertPos)}</g>
<g class="cursor"><path d="M0 0V46L11 36L18 53L27 49L20 33H34Z" fill="#fff" stroke="#111" stroke-width="3" stroke-linejoin="round"/>
<g class="ctrl"><rect x="42" y="30" width="78" height="46" rx="8" fill="#f4f4f1" stroke="#1d2526" stroke-width="2.500"/><text x="81" y="62" font-family="Segoe UI,Helvetica,Arial,sans-serif" font-size="27" text-anchor="middle" fill="#1d2526">Strg</text></g></g>
</g></svg>
`;
const target = path.join(here, '../assets/desktop.svg');
writeFileSync(target, svg);
console.log(`desktop.svg ${Math.round(svg.length / 1024)} KB`);
