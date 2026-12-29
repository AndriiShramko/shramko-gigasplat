// Makes a still picture of one of the drawings in src/js/art.js, for the cover of an article.
// node tools/drawing.mjs <teach|scene|apart|woods> <out.webp>     writes out.webp (1600 px wide) and out-960.webp
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import puppeteer from 'puppeteer-core';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const [name, out] = process.argv.slice(2);
if (!/^(teach|scene|apart|woods)$/.test(name ?? '') || !out?.endsWith('.webp')) throw new Error('node tools/drawing.mjs <teach|scene|apart|woods> <out.webp>');
const read = (p) => readFileSync(join(ROOT, p), 'utf8');
const { made } = JSON.parse(read('content/scene.json'));   // the numbers of our own scene, as on the first screen

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
for (const [wide, file] of [[1600, out], [960, out.replace(/\.webp$/, '-960.webp')]]) {
    const tab = await browser.newPage();
    await tab.setViewport({ width: wide, height: 1000, deviceScaleFactor: 1 });
    await tab.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }]);   // drawn at once, not grown
    await tab.setContent(`<style>${read('src/css/site.css')}
html, body { margin: 0; padding: 0; } .art { max-width: none; }</style><figure class="art art-${name}" data-art="${name}" data-splats="${made.splats}" data-dot="${made.dot}"><canvas></canvas></figure>`);
    await tab.addScriptTag({ type: 'module', content: read('src/js/art.js') });
    await tab.waitForFunction(() => document.querySelector('[data-art]').dataset.drawn, { timeout: 20000 });
    await (await tab.$('canvas')).screenshot({ path: file, type: 'webp', quality: 84 });
    await tab.close();
}
await browser.close();
