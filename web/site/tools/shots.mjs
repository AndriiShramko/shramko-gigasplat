// Screenshots of the built or live site: full page, first screen and the sections below, 1440 and 375 px, images eager.
// node tools/shots.mjs <base-url> <out-dir> [lang ...]
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import puppeteer from 'puppeteer-core';

const base = (process.argv[2] || 'http://127.0.0.1:8791').replace(/\/$/, '');
const out = process.argv[3] || 'shots';
const langs = process.argv.slice(4).length ? process.argv.slice(4) : ['en'];
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
mkdirSync(out, { recursive: true });
const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
const problems = [];
const SECTIONS = ['how', 'different', 'ways', 'risks', 'story', 'detail', 'status'];
for (const lang of langs) {
    for (const [w, h, tag] of [[1440, 900, 'desktop'], [375, 812, 'mobile']]) {
        for (const path of ['', 'privacy/']) {
            const tab = await browser.newPage();
            await tab.setViewport({ width: w, height: h, deviceScaleFactor: 1, isMobile: w < 500, hasTouch: w < 500 });
            const errs = [];
            await tab.setRequestInterception(true); // our own visits are not counted
            tab.on('request', (r) => (r.url().endsWith('/api/e') ? r.respond({ status: 204 }) : r.continue()));
            tab.on('pageerror', (e) => errs.push(e.message));
            tab.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
            await tab.goto(`${base}/${lang}/${path}`, { waitUntil: 'networkidle0' });
            await tab.evaluate(() => document.querySelectorAll('img[loading=lazy]').forEach((i) => { i.loading = 'eager'; }));
            await tab.evaluate(async () => { await Promise.all([...document.images].map((i) => (i.complete ? 0 : new Promise((r) => { i.onload = i.onerror = r; })))); await document.fonts.ready; });
            const sw = await tab.evaluate(() => document.documentElement.scrollWidth);
            if (sw > w) problems.push(`${lang}/${path} ${w}: horizontal scroll ${sw}`);
            if (errs.length) problems.push(`${lang}/${path} ${w}: ${errs.join(' | ')}`);
            const name = `${lang}-${path ? 'privacy' : 'home'}-${tag}`;
            await tab.screenshot({ path: join(out, `${name}-first.png`) });
            if (!path) await tab.screenshot({ path: join(out, `${name}-full.png`), fullPage: true });
            if (!path) {
                await tab.evaluate(() => document.querySelectorAll('.top, .fb-open').forEach((e) => { e.style.visibility = 'hidden'; })); // they float over a section picture
                for (const id of SECTIONS) await (await tab.$(`#${id}`)).screenshot({ path: join(out, `${name}-${id}.png`) });
            }
            await tab.close();
        }
    }
}
await browser.close();
console.log(problems.length ? 'PROBLEMS:\n' + problems.join('\n') : `ok: shots in ${out}`);
process.exitCode = problems.length ? 1 : 0;
