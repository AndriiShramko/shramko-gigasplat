// The pictures of the page, drawn dot by dot in the browser. No renders and no generated images: the trees
// grow from a small program, the rings stand where the cameras of the test scene stood.
// Gold is near and checked, blue is far or not agreed, cyan is the person: their words, their path, their place.
//
// A picture is <figure class="art" data-art="teach"><canvas></canvas>...labels...</figure>. Each drawing
// returns tracks: n small strokes that appear one after another between two moments, in seconds.

const C = { bg: '#0b0e14', ink: '#ebe7dd', slate: '#5b6f8c', far: '#7288ad', gold: '#ffd27f', hot: '#f5a04f', cyan: '#6fd6ea' };
const TAU = Math.PI * 2, RAD = Math.PI / 180;

// ---------- small helpers ----------
const rng = (a) => () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const gauss = (r) => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(TAU * r());
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
const lerp = (a, b, t) => a + (b - a) * t;

function dot(g, x, y, r, color, alpha = 1) {
    g.globalAlpha = alpha; g.fillStyle = color;
    if (r < 1.6) g.fillRect(x - r, y - r, 2 * r, 2 * r);
    else { g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill(); }
    g.globalAlpha = 1;
}
function stroke(g, points, color, width, alpha = 1) {
    g.globalAlpha = alpha; g.strokeStyle = color; g.lineWidth = width; g.lineCap = g.lineJoin = 'round';
    g.beginPath(); points.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y))); g.stroke(); g.globalAlpha = 1;
}

/** One tree grown from a seed: wood is a list of strokes, leaf a list of points; up is negative. */
export function grow(seed, height, leaves = 6) {
    const r = rng(seed), wood = [], leaf = [];
    const branch = (x, y, a, len, w, depth) => {
        const n = 7, pts = [[x, y]]; let cx = x, cy = y, ca = a;
        for (let i = 0; i < n; i++) { ca += gauss(r) * .05 + (-Math.PI / 2 - ca) * .045; cx += Math.cos(ca) * len / n; cy += Math.sin(ca) * len / n; pts.push([cx, cy]); }
        wood.push({ pts, w });
        if (depth >= 5) for (let i = 0; i < leaves; i++) leaf.push([cx + gauss(r) * len * .4, cy + gauss(r) * len * .4]);
        if (depth === 7 || len < 8) return;
        const kids = depth === 0 ? 3 : 2 + (r() < .3 ? 1 : 0);
        for (let k = 0; k < kids; k++) branch(cx, cy, ca + (k / (kids - 1) * 2 - 1) * (depth === 0 ? .42 : .4) + gauss(r) * .13, len * (.72 + r() * .16), w * .66, depth + 1);
        if (depth === 0) for (let k = 0; k < 2; k++) { const q = pts[4 + k]; branch(q[0], q[1], -Math.PI / 2 + (k ? 1 : -1) * (.8 + r() * .2), len * .42, w * .36, 3); }
    };
    branch(0, 0, -Math.PI / 2, height * .24, height * .03, 0);
    const k = height / -leaf.reduce((m, l) => Math.min(m, l[1]), 0);   // every tree gets the height that was asked for
    for (const o of wood) o.pts = o.pts.map(([a, b]) => [a * k, b * k]);
    for (const l of leaf) { l[0] *= k; l[1] *= k; }
    return { wood, leaf };
}

/** A tree as n dots, from the foot to the crown: half of them on the wood, half on the leaves. */
function stipple(r, seed, height, n, thick) {
    const t = grow(seed, height, 9), edges = t.wood.flatMap(({ pts: p, w }) => p.slice(1).map((q, k) => [p[k], q, Math.max(1.6, w * thick)]));
    const sums = []; let sum = 0;
    for (const [a, b, w] of edges) { sum += Math.hypot(a[0] - b[0], a[1] - b[1]) * w; sums.push(sum); }
    const out = [];
    for (let i = 0; i < n; i++) {
        if (r() < .5) { const l = t.leaf[Math.floor(r() * t.leaf.length)]; out.push([l[0] + gauss(r) * 1.4, l[1] + gauss(r) * 1.4]); continue; }
        const q = r() * sum; let lo = 0, hi = sums.length - 1;
        while (lo < hi) { const m = (lo + hi) >> 1; if (sums[m] < q) lo = m + 1; else hi = m; }
        const [a, b, w] = edges[lo], f = r();
        out.push([lerp(a[0], b[0], f) + (r() - .5) * w, lerp(a[1], b[1], f)]);
    }
    return out.sort((a, b) => b[1] - a[1]);
}

// ---------- the first screen: a sentence goes into the agent, a forest comes out ----------
function teach(narrow) {
    const L = narrow ? { W: 760, H: 512, a: [380, 410], R: 256, n: 36, tall: [96, 128], many: 5200 } : { W: 1200, H: 738, a: [600, 636], R: 392, n: 58, tall: [160, 214], many: 9000 };
    const r = rng(31), [ax, ay] = L.a, from = -170, to = -10, at = (rr, deg) => [ax + rr * Math.cos(deg * RAD), ay + rr * Math.sin(deg * RAD)];
    const tracks = [];
    // the words walk in as a path
    tracks.push({ from: 0, to: .45, n: 20, draw: (g, i) => stroke(g, [[ax, lerp(ay + 98, ay + 52, i / 20)], [ax, lerp(ay + 98, ay + 52, (i + 1) / 20)]], C.cyan, narrow ? 3.5 : 4) });
    // three bundles of threads, one through each tool, open towards the ground
    const threads = [-148, -90, -32].flatMap((deg, k) => Array.from({ length: L.n }, (_, i) => {
        const end = from + (to - from) / 3 * (k + (i + .5) / L.n), side = (i + .5) / L.n * 2 - 1;
        return Array.from({ length: 41 }, (_, s) => { const t = s / 40; return at(40 + t * (L.R - 44), lerp(deg + side * 5 * smooth(0, .4, t), end, smooth(.5, 1, t))); });
    }));
    tracks.push({ from: .4, to: 1.15, n: 40 * threads.length, draw: (g, i) => { const p = threads[i % threads.length], s = Math.floor(i / threads.length); g.globalAlpha = .5; g.strokeStyle = C.gold; g.lineWidth = 1; g.lineCap = 'butt'; g.beginPath(); g.moveTo(...p[s]); g.lineTo(...p[s + 1]); g.stroke(); g.globalAlpha = 1; } });
    // the ground, from the middle outwards
    const ground = Array.from({ length: L.many }, () => [r(), Math.pow(r(), 1.7) * 15]).filter(([u]) => r() < smooth(0, .07, Math.min(u, 1 - u))).sort((a, b) => Math.abs(a[0] - .5) - Math.abs(b[0] - .5));
    tracks.push({ from: .95, to: 1.7, n: ground.length, draw: (g, i) => { const [u, d] = ground[i], [x, y] = at(L.R + 3 - d, lerp(from - 6, to + 6, u)); dot(g, x, y, .95, C.hot, .85); } });
    // the trees point away from the agent: the far ones blue, the near ones gold
    const row = (n, near, seed, k) => {
        for (let i = 0; i < n; i++) {
            const deg = from - 2 + (to - from + 4) * (i + .5 + (r() - .5) * .45) / n, h = lerp(...L.tall, r()) * k, c = Math.cos(deg * RAD + Math.PI / 2), s = Math.sin(deg * RAD + Math.PI / 2), [bx, by] = at(L.R, deg);
            const pts = stipple(r, seed + i * 13, h, Math.round(h * h * (narrow ? .085 : .07)), 1.5), tint = pts.map(() => (near ? (r() < .82 ? C.gold : C.hot) : C.far)), start = 1.05 + Math.abs(deg + 90) / 80 * .35 + (near ? .25 : 0);
            tracks.push({ from: start, to: start + 1.25, n: pts.length, draw: (g, j) => { const [x, y] = pts[j]; dot(g, bx + x * c - y * s, by + x * s + y * c, near ? 1.25 : .95, tint[j], near ? .95 : .8); } });
        }
    };
    row(10, 0, 500, 1.04); row(9, 1, 900, 1);
    // the agent: a core and the ring of what it has learnt
    tracks.push({ from: 0, to: .4, n: 15, draw: (g, i) => { if (!i) { dot(g, ax, ay, 44, C.bg); dot(g, ax, ay, 25, C.gold); return; } const [x, y] = at(40, i / 14 * 360 - 90); dot(g, x, y, 3.4, C.gold); } });
    return { ...L, tracks };
}

// ---------- how the test scene was made: photo, walk, rings of cameras, splats ----------
// where the 25 rings stand: units along the walk, units to its side, then the numbers of the views that were not agreed
const RINGS = [[.9, 0, 27], [5, 0], [9.1, 0], [13.3, 0], [17.4, 0], [20.7, 0], [24.5, -.4], [28.7, -.1], [32.9, 0], [37, 0], [41, 0], [45.7, .3, 11, 20], [2.7, 5.5, 25, 27], [8.2, -5.1], [11.9, 5], [17.4, -5], [27.4, -4.5], [38.9, -5, 27], [41.1, 5], [10.1, -9.5], [19.2, -10], [7.3, 9.5], [41.1, 9.5, 20], [34.7, 10.7], [36.6, -10.5, 11]];
const WALK = [0, .8, 2.6, 7.1, 11.7, 16.6, 21.7, 26.5, 32, 38.4, 45.7];
function scene(narrow, data) {
    // u runs along the growth of the picture, v across it: to the right on a wide screen, down on a phone
    const L = narrow
        ? { W: 720, H: 1330, P: (u, v) => [v, u], photo: [70, 500], walk: 290, v: [84, 636], ring: 620, k: 12.1, ground: 1300, x: [0, 720], trees: [[70, 170, .1], [330, 190, .15], [560, 210, .2], [660, 260, .1], [165, 230, .75], [410, 280, .9], [580, 330, 1]] }
        : { W: 1240, H: 540, P: (u, v) => [u, v], photo: [44, 270], walk: 222, v: [46, 494], ring: 500, k: 9.8, ground: 512, x: [676, 1240], trees: [[745, 220, .1], [905, 285, .15], [1040, 270, .2], [1185, 300, .1], [810, 330, .8], [975, 400, 1], [1130, 365, .75]] };
    const r = rng(12), { P } = L, tracks = [], vOf = (d) => lerp(...L.v, d / 45.7), apex = { u: L.photo[0], v: L.photo[1] };
    const curve = (a, b) => Array.from({ length: 25 }, (_, i) => { const t = i / 24, m = (a.u + b.u) / 2, q = 1 - t; return P(q * q * q * a.u + 3 * q * q * t * m + 3 * q * t * t * m + t * t * t * b.u, (q * q * q + 3 * q * q * t) * a.v + (3 * q * t * t + t * t * t) * b.v); });
    const flow = (list, t0, t1, alpha, w) => tracks.push({ from: t0, to: t1, n: 24 * list.length, draw: (g, i) => { const p = list[i % list.length], s = Math.floor(i / list.length); g.globalAlpha = alpha; g.strokeStyle = C.gold; g.lineWidth = w; g.lineCap = 'butt'; g.beginPath(); g.moveTo(...p[s]); g.lineTo(...p[s + 1]); g.stroke(); g.globalAlpha = 1; } });
    const walk = WALK.map((d, i) => ({ u: L.walk + Math.sin(i * .55 + .4) * 12, v: vOf(d) })), rad = narrow ? 17 : 14;
    const rings = RINGS.map(([d, side, ...out]) => ({ u: L.ring + side * L.k, v: vOf(d), out }));
    flow(walk.map((f) => curve(apex, f)), 0, .5, .8, 1.6);
    // every ring grows out of the frames nearest to it
    flow(rings.flatMap((q) => [...walk].sort((a, b) => Math.abs(a.v - q.v) - Math.abs(b.v - q.v)).slice(0, 2).flatMap((f) => [-.6, 0, .6].map((o) => curve(f, { u: q.u + (narrow ? 0 : -Math.sqrt(1 - o * o) * rad), v: q.v + o * rad })))), .5, 1.2, .3, 1);
    tracks.push({ from: .1, to: .8, n: 10, draw: (g, i) => stroke(g, [P(walk[i].u, walk[i].v), P(walk[i + 1].u, walk[i + 1].v)], C.cyan, 3) });
    tracks.push({ from: .15, to: .85, n: 11, draw: (g, i) => { const [x, y] = P(walk[i].u, walk[i].v); dot(g, x, y, 9.5, C.bg); dot(g, x, y, 7, C.gold); } });
    tracks.push({ from: 0, to: .01, n: 1, draw: (g) => { const [x, y] = P(apex.u, apex.v); dot(g, x, y, 24, C.bg); dot(g, x, y, 19, C.gold); } });
    // 32 looks around one place, gold when the other views agree
    tracks.push({ from: 1, to: 2.25, n: rings.length * 32, draw: (g, i) => {
        const q = rings[Math.floor(i / 32)], j = i % 32, [x, y] = P(q.u, q.v), a = j / 32 * TAU - Math.PI / 2, s = narrow ? 1.35 : 1.15, bad = q.out.includes(j), px = x + Math.cos(a) * rad, py = y + Math.sin(a) * rad;
        if (!j) dot(g, x, y, rad + 3, C.bg);
        stroke(g, [[x + Math.cos(a) * (rad - (bad ? 1 : 5)), y + Math.sin(a) * (rad - (bad ? 1 : 5))], [px, py]], bad ? C.far : C.gold, bad ? 1.2 : 1.6, bad ? .9 : .95); if (bad) dot(g, px + Math.cos(a) * 4, py + Math.sin(a) * 4, s * 1.5, C.far);
    } });
    // the scene as a wood of dots, one for every data.dot splats
    const total = Math.round(data.splats / data.dot), land = Math.round(total * .13), mass = L.trees.reduce((a, t) => a + t[1] * t[1] * (.6 + .4 * t[2]), 0);
    let left = total - land;
    L.trees.forEach(([tx, h, near], i) => {
        const n = i === L.trees.length - 1 ? left : Math.round((total - land) * h * h * (.6 + .4 * near) / mass), pts = stipple(r, 41 + i * 17, h, n, 1.15), gold = near > .6;
        const cx = clamp(tx, L.x[0] + 3 - pts.reduce((m, p) => Math.min(m, p[0]), 0), L.x[1] - 3 - pts.reduce((m, p) => Math.max(m, p[0]), 0));   // the crown stays inside the picture
        left -= n;
        tracks.push({ from: 1.7 + i * .09, to: 3.2 + i * .09, n, draw: (g, j) => dot(g, cx + pts[j][0], L.ground + pts[j][1], gold ? 1.25 : .95, gold ? C.gold : C.far, gold ? .95 : .8) });
    });
    const soil = Array.from({ length: land }, () => [lerp(L.x[0], L.x[1], r()), Math.pow(r(), 1.7) * 16]);
    tracks.push({ from: 1.6, to: 2.4, n: land, draw: (g, i) => dot(g, soil[i][0], L.ground + soil[i][1], .95, C.hot, .8) });
    return { ...L, tracks };
}

// ---------- one forest above the line, ten versions of it below ----------
function apart(narrow) {
    const L = narrow ? { W: 720, H: 700, x: 360, y: 350, h: 332, down: 322 } : { W: 1240, H: 640, x: 900, y: 330, h: 306, down: 290 };
    const r = rng(9), tracks = [];
    const tree = (t, x, up, color, alpha, t0, t1, leaf) => {
        const strokes = t.wood.flatMap(({ pts, w }) => pts.slice(1).map((q, i) => [pts[i], q, Math.max(.9, w)])).sort((a, b) => b[0][1] - a[0][1]), leaves = t.leaf.map((l) => [x + l[0], L.y + l[1] * up]).filter(([, y]) => Math.abs(y - L.y) > 6 && y < L.H - 8);
        tracks.push({ from: t0, to: t1, n: strokes.length, draw: (g, i) => { const [a, b, w] = strokes[i]; g.globalAlpha = alpha; g.strokeStyle = color; g.lineWidth = w; g.lineCap = 'round'; g.beginPath(); g.moveTo(x + a[0], L.y + a[1] * up); g.lineTo(x + b[0], L.y + b[1] * up); g.stroke(); g.globalAlpha = 1; } });
        const mix = leaves.map(() => [r(), r()]);
        tracks.push({ from: lerp(t0, t1, .5), to: t1 + .3, n: leaves.length, draw: (g, i) => leaf(g, leaves[i][0], leaves[i][1], ...mix[i]) });
    };
    for (let i = 0; i < 10; i++) tree(grow(100 + i * 7, L.down * (.8 + r() * .24), 3), L.x + (i - 4.5) * L.h * .05 + gauss(r) * 6, -1, '#93a9cf', .26, .8 + i * .1, 1.6 + i * .1, (g, x, y, a) => dot(g, x, y, 1 + a * .7, '#93a9cf', .32));
    tree(grow(5, L.h), L.x, 1, C.hot, 1, .2, 1.2, (g, x, y, a, b) => dot(g, x, y, 1 + a * 1.2, b < .78 ? C.gold : C.hot, .95));
    tracks.push({ from: 0, to: .4, n: 40, draw: (g, i) => stroke(g, [[L.W * i / 40, L.y], [L.W * (i + 1) / 40, L.y]], C.ink, 2) });
    return { ...L, tracks };
}

// ---------- the same visitor in a room and in a forest, seen from above ----------
function woods(narrow) {
    const L = narrow ? { W: 720, H: 760, v: [420, 440], R: 520, room: [16, 16, 210, 160], trunks: 170, dots: 60000 } : { W: 1000, H: 620, v: [600, 330], R: 640, room: [16, 16, 220, 168], trunks: 210, dots: 90000 };
    const r = rng(23), [vx, vy] = L.v, [x0, y0, w, h] = L.room, tracks = [], trees = [];
    const inRoom = (x, y, m) => x < x0 + w + m && y < y0 + h + m;
    for (let i = 0; i < 9000 && trees.length < L.trunks; i++) {
        const x = -20 + r() * (L.W + 40), y = -20 + r() * (L.H + 40), rad = 4 + 9 * r() * r() + 2 * r();
        if (inRoom(x, y, 34) || Math.hypot(x - vx, y - vy) < 62 || trees.some((t) => Math.hypot(t.x - x, t.y - y) < t.rad + rad + 22)) continue;
        trees.push({ x, y, rad });
    }
    // how far the visitor sees in every direction: a look ends at the first trunk
    const N = 3600, far = new Float32Array(N).fill(1e4);
    for (let i = 0; i < N; i++) {
        const dx = Math.cos(i / N * TAU), dy = Math.sin(i / N * TAU); let hit = -1;
        trees.forEach((t, k) => { const px = t.x - vx, py = t.y - vy, b = px * dx + py * dy, d2 = px * px + py * py - b * b; if (b <= 0 || d2 >= t.rad * t.rad) return; const d = b - Math.sqrt(t.rad * t.rad - d2); if (d < far[i]) { far[i] = d; hit = k; } });
        if (hit >= 0) trees[hit].lit = true;
    }
    const light = [];
    for (let i = 0; i < L.dots; i++) {
        const x = r() * L.W, y = r() * L.H, p = r(); if (inRoom(x, y, 22)) continue;
        const d = Math.hypot(x - vx, y - vy), a = (Math.atan2(y - vy, x - vx) + TAU) % TAU, f = Math.pow(1 - clamp(d / L.R, 0, 1), 1.25), edge = smooth(0, 60, Math.min(x, y, L.W - x, L.H - y));
        if (d < far[Math.floor(a / TAU * N) % N]) { if (p < (.05 + .8 * f) * edge) light.push([d, x, y, .75 + .75 * f, f > .42 ? C.gold : C.hot, .35 + .65 * f]); } else if (p < .03 * edge) light.push([d, x, y, .9, C.slate, .8]);
    }
    light.sort((a, b) => a[0] - b[0]);
    tracks.push({ from: .1, to: 1.6, n: light.length, draw: (g, i) => { const [, x, y, s, c, a] = light[i]; dot(g, x, y, s, c, a); } });
    trees.sort((a, b) => a.y - b.y);
    tracks.push({ from: 0, to: 1.61, n: trees.length, draw: (g, i) => {
        const t = trees[i], a = Math.atan2(vy - t.y, vx - t.x), f = Math.pow(1 - clamp(Math.hypot(t.x - vx, t.y - vy) / (L.R * 1.15), 0, 1), .8), edge = smooth(-20, 60, Math.min(t.x, t.y, L.W - t.x, L.H - t.y));
        g.globalAlpha = edge; g.fillStyle = '#05070b'; g.beginPath(); g.arc(t.x, t.y, t.rad, 0, TAU); g.fill(); g.strokeStyle = '#4a5a76'; g.lineWidth = 1.4; g.stroke();
        if (t.lit) { g.globalAlpha = edge * (.25 + .75 * f); g.strokeStyle = C.gold; g.lineWidth = 2.6; g.beginPath(); g.arc(t.x, t.y, t.rad, a - 1.25, a + 1.25); g.stroke(); }
        g.globalAlpha = 1;
    } });
    const rx = x0 + w * .58, ry = y0 + h * .54, room = Array.from({ length: Math.round(w * h / 7) }, () => [x0 + 7 + r() * (w - 14), y0 + 7 + r() * (h - 14), r()]);
    tracks.push({ from: 0, to: .5, n: room.length, draw: (g, i) => { const [x, y, p] = room[i], f = Math.pow(1 - clamp(Math.hypot(x - rx, y - ry) / L.R, 0, 1), 1.25); if (p < .05 + .8 * f) dot(g, x, y, .75 + .75 * f, C.gold, .35 + .65 * f); } });
    tracks.push({ from: .5, to: .51, n: 1, draw: (g) => {
        g.strokeStyle = C.ink; g.lineWidth = 7; g.lineJoin = 'miter'; g.strokeRect(x0 + 3.5, y0 + 3.5, w - 7, h - 7);
        for (const [x, y] of [[vx, vy], [rx, ry]]) { dot(g, x, y, 19, C.bg); g.strokeStyle = C.cyan; g.lineWidth = 3; g.beginPath(); g.arc(x, y, 17, 0, TAU); g.stroke(); dot(g, x, y, 8, C.cyan); }
    } });
    return { ...L, tracks };
}

const PICTURES = { teach, scene, apart, woods };
const NARROW = 560;   // the same width as in site.css, where the labels change their places

/** Draws a picture into its canvas; `play` lets it grow, otherwise it is there at once. */
export function draw(figure, play) {
    const canvas = figure.querySelector('canvas'), width = canvas.clientWidth, g = canvas.getContext('2d');
    if (!width || !g) return;
    const pic = PICTURES[figure.dataset.art](figure.clientWidth <= NARROW, { splats: +figure.dataset.splats, dot: +figure.dataset.dot });
    const k = width * Math.min(devicePixelRatio || 1, 3) / pic.W;
    canvas.width = Math.round(pic.W * k); canvas.height = Math.round(pic.H * k);
    g.setTransform(k, 0, 0, k, 0, 0);
    const run = {}; figure.artRun = run;                       // a newer drawing stops the older one
    const end = pic.tracks.reduce((m, t) => Math.max(m, t.to), 0), done = pic.tracks.map(() => 0);
    const upTo = (time) => pic.tracks.forEach((t, i) => { const x = clamp((time - t.from) / (t.to - t.from), 0, 1), n = Math.floor(t.n * (1 - (1 - x) * (1 - x)) + 1e-6); for (; done[i] < n; done[i]++) t.draw(g, done[i]); });
    if (!play) { upTo(end); figure.dataset.drawn = 'yes'; return; }
    let start = 0;
    const frame = (now) => {
        if (figure.artRun !== run) return;
        start ||= now; upTo((now - start) / 1000);
        if ((now - start) / 1000 < end) requestAnimationFrame(frame); else figure.dataset.drawn = 'yes';
    };
    requestAnimationFrame(frame);
}

// All pictures of the page: each is drawn when it comes near the screen and again when its width changes.
{
    const calm = matchMedia('(prefers-reduced-motion: reduce)'), widths = new WeakMap();
    const seen = new IntersectionObserver((list) => list.forEach((e) => { if (!e.isIntersecting) return; seen.unobserve(e.target); widths.set(e.target, e.target.clientWidth); draw(e.target, !calm.matches); }), { rootMargin: '0px 0px -12% 0px' });
    let timer = 0;
    const size = new ResizeObserver(() => { clearTimeout(timer); timer = setTimeout(() => figures.forEach((f) => { const w = f.clientWidth; if (w && widths.has(f) && widths.get(f) !== w) { widths.set(f, w); draw(f, false); } }), 150); });
    const figures = [...document.querySelectorAll('[data-art]')];
    figures.forEach((f) => { seen.observe(f); size.observe(f); });
}
