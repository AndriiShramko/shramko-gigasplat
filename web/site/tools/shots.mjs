// Screenshots of the built or live site: full page, first screen and the sections below, 1440 and 375 px, images eager.
// node tools/shots.mjs <base-url> <out-dir> [--articles] [lang ...]     --articles: only the section with the articles and the articles, whole pages
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import puppeteer from 'puppeteer-core';

const base = (process.argv[2] || 'http://127.0.0.1:8791').replace(/\/$/, '');
const out = process.argv[3] || 'shots';
const ARTICLES = process.argv.includes('--articles');
const named = process.argv.slice(4).filter((x) => !x.startsWith('--'));
const langs = named.length ? named : ['en'];
const mapped = ARTICLES ? await (await fetch(`${base}/sitemap.xml`)).text() : '';
const pagesOf = (lang) => (ARTICLES ? [...mapped.matchAll(new RegExp(`<loc>https?://[^/]+/${lang}/((?:articles|artykuly)/[^<]*)</loc>`, 'g'))].map((m) => m[1]) : ['', 'privacy/']);
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
mkdirSync(out, { recursive: true });
const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
const problems = [];
const SECTIONS = ['compare', 'how', 'connect', 'tools', 'status', 'build', 'different', 'ways', 'risks', 'story', 'learnt', 'detail'];
for (const lang of langs) {
    for (const [w, h, tag] of [[1440, 900, 'desktop'], [375, 812, 'mobile']]) {
        for (const path of pagesOf(lang)) {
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
            await tab.waitForFunction(() => { const f = document.querySelector('.hero [data-art]'); return !f || f.dataset.drawn; }, { timeout: 15000 });
            // the drawings start when they are scrolled to: visit each, then go back up
            await tab.evaluate(async () => { for (const f of document.querySelectorAll('[data-art]')) { f.scrollIntoView({ block: 'center', behavior: 'instant' }); while (!f.dataset.drawn) await new Promise((r) => setTimeout(r, 50)); } scrollTo({ top: 0, behavior: 'instant' }); });
            const sw = await tab.evaluate(() => document.documentElement.scrollWidth);
            if (sw > w) problems.push(`${lang}/${path} ${w}: horizontal scroll ${sw}`);
            if (errs.length) problems.push(`${lang}/${path} ${w}: ${errs.join(' | ')}`);
            const name = `${lang}-${path ? path.replace(/\/$/, '').replace(/\//g, '-') : 'home'}-${tag}`;
            await tab.screenshot({ path: join(out, `${name}-first.png`) });
            if (!path || ARTICLES) await tab.screenshot({ path: join(out, `${name}-full.png`), fullPage: true });
            if (!path) {
                await tab.evaluate(() => document.querySelectorAll('.top, .fb-open').forEach((e) => { e.style.visibility = 'hidden'; })); // they float over a section picture
                for (const id of [...(await tab.$('#city') ? ['city'] : []), ...SECTIONS]) await (await tab.$(`#${id}`)).screenshot({ path: join(out, `${name}-${id}.png`) });
            }
            await tab.close();
        }
    }
}
await browser.close();
console.log(problems.length ? 'PROBLEMS:\n' + problems.join('\n') : `ok: shots in ${out}`);
process.exitCode = problems.length ? 1 : 0;
