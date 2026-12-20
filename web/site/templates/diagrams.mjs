// Detail diagrams as small SVG files, drawn from the same rules the planner uses (docs/architecture.md §4):
// a density of dots stands for splat density, so "dense and bright" = fine detail (small GSD).
// Deterministic: a seeded generator, so the same build gives the same files. No text inside the
// pictures: every caption is HTML, translated with the page.

const mulberry32 = (a) => () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const smooth = (e0, e1, x) => { const t = Math.min(1, Math.max(0, (x - e0) / (e1 - e0))); return t * t * (3 - 2 * t); };
// fine detail within r0, smooth falloff to `floor` at r1
const radial = (d, r0, r1, floor) => (d <= r0 ? 1 : floor + (1 - floor) * (1 - smooth(r0, r1, d)));

const BG = '#0d1118';
const TIERS = [
    { min: 0.62, color: '#ffd27f', w: 3.1, o: 1 },
    { min: 0.3, color: '#f39a4c', w: 2.6, o: 0.9 },
    { min: 0.12, color: '#9a7a6a', w: 2.2, o: 0.8 },
    { min: 0, color: '#5b6f8c', w: 2, o: 0.75 },
];

function dots(w, h, spacing, density, seed) {
    const rnd = mulberry32(seed);
    const n = Math.round((w * h) / (spacing * spacing));
    const paths = TIERS.map(() => []);
    for (let i = 0; i < n; i++) {
        const x = rnd() * w, y = rnd() * h;
        const d = density(x, y);
        if (rnd() >= d) continue;
        const t = TIERS.findIndex((tt) => d >= tt.min);
        paths[t].push(`M${Math.round(x)} ${Math.round(y)}h0`);
    }
    return TIERS.map((t, i) => (paths[i].length ? `<path d="${paths[i].join('')}" stroke="${t.color}" stroke-width="${t.w}" stroke-opacity="${t.o}" stroke-linecap="round"/>` : '')).join('');
}

// a curve across the picture (the canal / river centre line), sampled for distance queries
function river(w, h, amp, phase, base) {
    const pts = [];
    for (let i = 0; i <= 240; i++) {
        const x = -20 + ((w + 40) * i) / 240;
        pts.push([x, base + amp * Math.sin((x / w) * Math.PI * 1.7 + phase)]);
    }
    const dist = (x, y) => {
        let m = Infinity;
        for (const [px, py] of pts) { const dx = x - px, dy = y - py; const q = dx * dx + dy * dy; if (q < m) m = q; }
        return Math.sqrt(m);
    };
    const d = 'M' + pts.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join('L');
    const at = (x) => pts.reduce((b, p) => (Math.abs(p[0] - x) < Math.abs(b[0] - x) ? p : b), pts[0]);
    return { dist, d, at };
}

const svg = (w, h, body) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}"><rect width="${w}" height="${h}" fill="${BG}"/>${body}</svg>\n`;
const boat = (x, y, s = 1) => `<g transform="translate(${x} ${y}) scale(${s})"><path d="M-16 -4 L14 -4 L20 0 L14 4 L-16 4 Z" fill="#0d1118" stroke="#ffe9b8" stroke-width="1.6"/></g>`;
const ring = (x, y, r, dash, op) => `<circle cx="${x}" cy="${y}" r="${r}" fill="none" stroke="#ffd27f" stroke-opacity="${op}" stroke-width="1.4"${dash ? ` stroke-dasharray="${dash}"` : ''}/>`;

// the canal: water, banks dense, the boat's spot densest (hero picture)
function hero() {
    const W = 800, H = 520;
    const r = river(W, H, 70, 0.5, 270);
    const [bx, by] = r.at(300);
    const f = (x, y) => {
        const d = r.dist(x, y);
        const banks = d < 24 ? 0.05 : 0.5 * radial(d - 24, 22, 130, 0.12);
        const spot = radial(Math.hypot(x - bx, y - by), 44, 175, 0);
        return Math.max(banks, spot);
    };
    return svg(W, H, `<path d="${r.d}" fill="none" stroke="#12324d" stroke-width="44" stroke-linecap="round"/>`
        + dots(W, H, 5.2, f, 7)
        + `<path d="${r.d}" fill="none" stroke="#6fd6ea" stroke-opacity=".7" stroke-width="1.6" stroke-dasharray="7 7"/>`
        + ring(bx, by, 34, '', 0.8) + ring(bx, by, 150, '5 7', 0.45) + boat(bx, by, 1.2));
}

// what one generation does: the same few splats everywhere
function even() {
    const W = 600, H = 400;
    const r = river(W, H, 55, 0.5, 205);
    const [bx, by] = r.at(225);
    return svg(W, H, `<path d="${r.d}" fill="none" stroke="#12324d" stroke-width="34" stroke-linecap="round"/>`
        + dots(W, H, 6, () => 0.1, 11) + boat(bx, by));
}

// the same scene as even(), with the detail aimed: banks dense, the boat's spot densest
function aimed() {
    const W = 600, H = 400;
    const r = river(W, H, 55, 0.5, 205);
    const [bx, by] = r.at(225);
    const f = (x, y) => {
        const d = r.dist(x, y);
        const banks = d < 18 ? 0.05 : 0.5 * radial(d - 18, 18, 95, 0.14);
        return Math.max(banks, radial(Math.hypot(x - bx, y - by), 28, 115, 0));
    };
    return svg(W, H, `<path d="${r.d}" fill="none" stroke="#12324d" stroke-width="34" stroke-linecap="round"/>`
        + dots(W, H, 5.2, f, 11) + ring(bx, by, 28, '', 0.8) + boat(bx, by));
}

function focus() {
    const W = 600, H = 400, cx = 300, cy = 200;
    return svg(W, H, dots(W, H, 5.4, (x, y) => radial(Math.hypot(x - cx, y - cy), 42, 175, 0.05), 3)
        + ring(cx, cy, 42, '', 0.85) + ring(cx, cy, 175, '5 7', 0.45) + boat(cx, cy, 1.1));
}

function path() {
    const W = 600, H = 400;
    const r = river(W, H, 60, 0.4, 200);
    const [bx, by] = r.at(170);
    const f = (x, y) => { const d = r.dist(x, y); return d < 22 ? 0.04 : radial(d - 22, 40, 150, 0.05); };
    return svg(W, H, `<path d="${r.d}" fill="none" stroke="#12324d" stroke-width="40" stroke-linecap="round"/>`
        + dots(W, H, 5.4, f, 5)
        + `<path d="${r.d}" fill="none" stroke="#6fd6ea" stroke-opacity=".75" stroke-width="1.6" stroke-dasharray="7 7"/>` + boat(bx, by));
}

function drone() {
    const W = 600, H = 400;
    const rnd = mulberry32(19);
    const f = () => 0.42 + (rnd() - 0.5) * 0.04;
    const route = 'M60 330 C 140 120, 250 90, 300 200 S 470 330, 540 80';
    const icon = (x, y) => `<g transform="translate(${x} ${y})" stroke="#e8f6ff" stroke-width="1.8" fill="#0d1118"><path d="M-9 -9 L9 9 M9 -9 L-9 9"/><circle cx="-9" cy="-9" r="5"/><circle cx="9" cy="-9" r="5"/><circle cx="-9" cy="9" r="5"/><circle cx="9" cy="9" r="5"/></g>`;
    return svg(W, H, dots(W, H, 5.4, f, 13)
        + `<path d="${route}" fill="none" stroke="#6fd6ea" stroke-opacity=".8" stroke-width="1.8" stroke-dasharray="7 7"/>` + icon(300, 200) + icon(540, 80));
}

export const DIAGRAMS = { hero, even, aimed, focus, path, drone };
