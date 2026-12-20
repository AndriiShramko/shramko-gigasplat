// Every language of the running site at phone and desktop width: no errors, no sideways scroll,
// nothing cut off in buttons. Usage: node tools/check-live.mjs [base] [shotsDir]
import puppeteer from 'puppeteer-core';
import { mkdirSync } from 'node:fs';
const BASE = process.argv[2] || 'https://gigasplat.flyreelstudio.eu';
const SHOTS = process.argv[3] || '../work/shots/live';
mkdirSync(SHOTS, { recursive: true });
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const b = await puppeteer.launch({ executablePath: CHROME, headless: true });
let bad = 0;
for (const lang of ['en', 'es', 'pl', 'ru']) for (const [w, h] of [[360, 780], [768, 1024], [1440, 900]]) for (const page of ['', 'theory/', 'privacy/']) {
  const p = await b.newPage(); const errs = [];
  await p.setViewport({ width: w, height: h, isMobile: w < 500, hasTouch: w < 500 });
  p.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
  p.on('pageerror', (e) => errs.push(e.message));
  p.on('response', (r) => { if (r.status() >= 400) errs.push(`${r.status()} ${r.url()}`); });
  await p.setRequestInterception(true); // do not count our own visits
  p.on('request', (r) => (r.url().endsWith('/api/e') ? r.respond({ status: 204 }) : r.continue()));
  await p.goto(`${BASE}/${lang}/${page}`, { waitUntil: 'networkidle0' });
  const r = await p.evaluate(() => ({
    lang: document.documentElement.lang, noindex: !!document.querySelector('meta[name=robots][content*=noindex]'),
    wide: document.documentElement.scrollWidth - innerWidth, canonical: document.querySelector('link[rel=canonical]')?.href,
    cut: [...document.querySelectorAll('button,a.btn,.btn')].filter((e) => e.offsetParent && e.scrollWidth > e.clientWidth + 2).map((e) => e.textContent.trim().slice(0, 40)),
    out: [...document.querySelectorAll('h1,h2,h3,p,li,button')].filter((e) => { const q = e.getBoundingClientRect(); return q.width && e.offsetParent && (q.right > innerWidth + 1 || q.left < -1); }).slice(0, 3).map((e) => e.textContent.trim().slice(0, 40)),
  }));
  const problems = [...errs, ...(r.lang !== lang ? [`lang=${r.lang}`] : []), ...(r.noindex ? ['noindex'] : []), ...(r.wide > 0 ? [`wider by ${r.wide}px`] : []), ...r.cut.map((x) => `cut: ${x}`), ...r.out.map((x) => `outside: ${x}`)];
  if (problems.length) { bad++; console.log(`FAIL ${lang}/${page} @${w}: ${problems.join(' | ')}`); }
  if (!page && w !== 768) { await new Promise((r2) => setTimeout(r2, 5000)); await p.screenshot({ path: `${SHOTS}/${lang}-${w}.png` }); }
  await p.close();
}
await b.close();
console.log(bad ? `${bad} pages with problems` : 'all 36 pages OK');
process.exit(bad ? 1 : 0);
