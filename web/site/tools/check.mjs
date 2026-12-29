// Headless check of the built site, served by tools/serve.py (real CSP, API stub) or of the live site.
// node tools/check.mjs [base] [--live] [--part=layout,articles,home,letter,first,files] [--links]   (parts can run side by side)
// --links: also ask every outside address of the articles whether it answers
// --live: every POST carries the header X-Gigasplat-Test: 1 (stored as a test, never sent to Telegram),
// and /api/e is answered in the browser so our own visits are not counted.
import puppeteer from 'puppeteer-core';

const args = process.argv.slice(2);
const LIVE = args.includes('--live');
const ONLY = args.find((x) => x.startsWith('--part='))?.slice(7).split(',');   // layout, articles, home, letter, first, files; without it: all
const part = (name) => !ONLY || ONLY.includes(name);
const BASE = (args.find((a) => !a.startsWith('--')) || 'http://127.0.0.1:8791').replace(/\/$/, '');
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const LANGS = ['en', 'es', 'pl', 'ru'];
const WIDTHS = [375, 768, 1000, 1220, 1221, 1280, 1401, 1440]; // 1221: the first width that shows the navigation, 1401: the first with its full size
const results = [];
const ok = (name, cond, info = '') => { results.push({ name, pass: !!cond, info }); if (!cond) console.log(`FAIL ${name} ${info}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const tap = async (pg, sel) => { await pg.$eval(sel, (e) => e.scrollIntoView({ block: 'center', behavior: 'instant' })); await sleep(60); await pg.click(sel); };

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ['--no-first-run'] });
await browser.defaultBrowserContext().overridePermissions(BASE, ['clipboard-read', 'clipboard-write', 'clipboard-sanitized-write']);
const problems = [];
async function open(path, width, opts = {}) {
    const p = await browser.newPage();
    await p.setViewport({ width, height: width < 500 ? 812 : 900, isMobile: width < 500, hasTouch: width < 500 });
    if (opts.reduce) await p.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }]);
    if (opts.before) await opts.before(p);
    await p.setRequestInterception(true);
    p.on('request', (r) => {
        if (r.url().endsWith('/api/e')) return r.respond({ status: 204 });
        if (opts.boom && r.url().endsWith('/assets/js/boom.js')) return r.respond({ status: 200, contentType: 'application/javascript', body: 'throw new Error("boom from our script")' });
        if (LIVE && r.method() === 'POST') return r.continue({ headers: { ...r.headers(), 'x-gigasplat-test': '1' } });
        return r.continue();
    });
    p.on('console', (m) => { if (opts.allow404 && /status of 404/.test(m.text())) return; if (opts.quiet) return; if (m.type() === 'error' || /Content.Security.Policy|Refused to/i.test(m.text())) problems.push(`${path}@${width}: ${m.text()}`); });
    p.on('pageerror', (e) => { if (!opts.quiet) problems.push(`${path}@${width}: pageerror ${e.message}`); });
    p.on('requestfailed', (r) => { if (!r.url().includes('/api/')) problems.push(`${path}@${width}: failed ${r.url()}`); });
    p.on('response', (r) => { if (r.status() >= 400 && !r.url().includes('/api/') && !opts.allow404) problems.push(`${path}@${width}: ${r.status()} ${r.url()}`); });
    await p.goto(BASE + path, { waitUntil: 'networkidle0' });
    return p;
}

// the pages of the articles, from the sitemap: the next article is checked without a change here
const articlePages = [...(await (await fetch(`${BASE}/sitemap.xml`)).text()).matchAll(/<loc>https?:\/\/[^/]+(\/(\w\w)\/(?:articles|artykuly)\/([^<]*))<\/loc>/g)].map((m) => ({ path: m[1], lang: m[2], list: !m[3] }));

/** No sideways scroll, nothing cut, the right language, at one width. */
async function layout(lang, page, w) {
    const p = await open(`/${lang}/${page}`, w);
    const r = await p.evaluate(() => ({
        lang: document.documentElement.lang, noindex: !!document.querySelector('meta[name=robots][content*=noindex]'),
        head: Math.round(document.querySelector('.top').getBoundingClientRect().height), headEnd: Math.max(...[...document.querySelectorAll('.top a')].map((e) => e.getBoundingClientRect().right)),
        wide: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        cut: [...document.querySelectorAll('button,a.btn,.btn')].filter((e) => e.offsetParent && e.scrollWidth > e.clientWidth + 2).map((e) => e.textContent.trim().slice(0, 30)),
        out: [...document.querySelectorAll('h1,h2,h3,p,li,button,a.btn,table')].filter((e) => { const q = e.getBoundingClientRect(); const sc = e.closest('.table-wrap,.scroll-x'); return q.width && e.offsetParent && !sc && (q.right > innerWidth + 1 || q.left < -1); }).slice(0, 3).map((e) => e.textContent.trim().slice(0, 30)),
    }));
    const bad = [...(r.lang !== lang ? [`lang=${r.lang}`] : []), ...(r.noindex !== (page === 'access/') ? [`noindex=${r.noindex}`] : []), ...(r.head > 66 ? [`header ${r.head}px high`] : []), ...(r.headEnd > w ? ['header wider than the screen'] : []), ...(r.wide > 0 ? [`wider by ${r.wide}px`] : []), ...r.cut.map((x) => `cut: ${x}`), ...r.out.map((x) => `outside: ${x}`)];
    ok(`layout /${lang}/${page} @${w}`, bad.length === 0, bad.join(' | '));
    await p.close();
}

if (part('layout')) {
// ---------- every language, every width ----------
for (const lang of LANGS) for (const page of ['', 'privacy/', 'access/']) for (const w of WIDTHS) await layout(lang, page, w);
{
    const p = await open('/nothing-here', 375, { allow404: true });
    ok('404 page has no sideways scroll', await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
    ok('404 page is noindex', await p.$('meta[name=robots][content*=noindex]') !== null);
    await p.close();
}
}

if (part('articles')) {
// ---------- the articles: layout, markup, pictures, links ----------
for (const lang of LANGS) ok(`${lang}: the section and an article are in the sitemap`, articlePages.some((x) => x.lang === lang && x.list) && articlePages.some((x) => x.lang === lang && !x.list));
const outside = new Set();
for (const { path, lang, list } of articlePages) {
    for (const w of [...WIDTHS, 390]) await layout(lang, path.slice(4), w);
    const p = await open(path, 375);
    const r = await p.evaluate(() => {
        const graph = JSON.parse(document.querySelector('script[type="application/ld+json"]').textContent)['@graph'], q = (s) => document.querySelector(s);
        const of = (t) => graph.find((x) => x['@type'] === t), flat = (s) => s.replace(/\s+/g, ' ').trim();
        return {
            types: graph.map((x) => x['@type']), author: (of('BlogPosting') ?? of('Blog')).author['@id'], person: of('Person')['@id'], dates: [...document.querySelectorAll('time')].map((t) => t.dateTime),
            modified: of('BlogPosting')?.dateModified, asked: of('FAQPage')?.mainEntity.map((x) => [flat(x.name), flat(x.acceptedAnswer.text)]), seen: [...document.querySelectorAll('.faq details')].map((d) => [flat(d.querySelector('summary').textContent), flat(d.querySelector('p').textContent)]),
            canonical: q('link[rel=canonical]').href, langs: [...document.querySelectorAll('link[rel=alternate][hreflang]')].map((l) => [l.hreflang, new URL(l.href).pathname]), image: q('meta[property="og:image"]').content, words: q('.lead').textContent.trim().split(/\s+/).length,
            shots: [...document.querySelectorAll('.art-shot')].map((f) => ({ href: f.querySelector('a').getAttribute('href'), blank: f.querySelector('a').target === '_blank', wide: +f.querySelector('img').getAttribute('width') })),
            pictures: [...document.querySelectorAll('main img')].map((i) => i.getAttribute('src')), forest: [...document.querySelectorAll('main a[href$="/compare/"]')].map((a) => { const cap = a.closest('figcaption'), line = cap ? cap.querySelector('.credit') : a.closest('p')?.nextElementSibling; return line?.matches('.credit') && /World Labs Atlas\..+World Labs/.test(line.textContent); }),
            out: [...document.querySelectorAll('main a[href^="http"]')].map((a) => a.href), switched: [...document.querySelectorAll('.top-lang a')].map((a) => a.getAttribute('href')), menu: [...document.querySelectorAll('.nav a, .foot-nav a')].filter((a) => /\/(articles|artykuly)\/$/.test(a.getAttribute('href'))).length
        };
    });
    const AUTHOR = 'https://shramko.flyreelstudio.eu/#andrii';
    ok(`${path}: one author, the crumbs, the right kind of page`, r.author === AUTHOR && r.person === AUTHOR && r.types.includes('BreadcrumbList') && (list ? r.types.includes('Blog') : r.types.includes('BlogPosting') && r.types.includes('FAQPage')), JSON.stringify(r.types));
    ok(`${path}: canonical, five languages, the same pages in the switch`, new URL(r.canonical).pathname === path && r.langs.map((x) => x[0]).join() === 'en,es,pl,ru,x-default' && r.switched.join() === r.langs.slice(0, 4).map((x) => x[1]).join(), JSON.stringify(r.langs));
    for (const [, to] of r.langs) ok(`${path}: ${to} opens`, (await fetch(BASE + to)).status === 200);
    ok(`${path}: the section is in the menu and in the footer`, r.menu === 2, String(r.menu));
    const share = await fetch(BASE + new URL(r.image).pathname);
    ok(`${path}: the share picture opens`, share.status === 200);
    ok(`${path}: no picture of the generated world`, r.pictures.length > 0 && r.pictures.every((x) => /^\/img\/(scene\/|articles\/|andrii-shramko-)/.test(x)), r.pictures.join());
    ok(`${path}: the credit line stands beside every link to the forest`, (list || r.forest.length > 0) && r.forest.every(Boolean), String(r.forest));
    if (!list) {
        ok(`${path}: the questions on the page are the ones in the markup`, r.seen.length >= 4 && JSON.stringify(r.seen) === JSON.stringify(r.asked));
        ok(`${path}: the date of the change is on the page and in the markup`, r.dates.includes(r.modified), r.dates.join());
        ok(`${path}: the first paragraph has 40 to 60 words`, r.words >= 40 && r.words <= 60, String(r.words));
        for (const s of r.shots) {
            const big = await p.evaluate((u) => new Promise((done) => { const i = new Image(); i.onload = () => done(i.naturalWidth); i.onerror = () => done(0); i.src = u; }), s.href);
            ok(`${path}: ${s.href} opens in its full size`, s.blank && big === s.wide && big >= 960, `${big} px`);
        }
        await tap(p, '.article [data-copy]'); await sleep(200);
        ok(`${path}: the sentence for the agent is copied`, await p.evaluate(async () => (await navigator.clipboard.readText()) === document.getElementById(document.querySelector('.article [data-copy]').dataset.copy).textContent));
        for (const u of r.out) outside.add(u);
    }
    await p.close();
}
if (args.includes('--links')) for (const u of outside) {
    const status = await fetch(u, { redirect: 'follow', headers: { 'user-agent': 'Mozilla/5.0 (link check)' } }).then((r) => r.status, (e) => e.message);
    ok(`outside ${u}`, status === 200 || (status === 999 && u.includes('linkedin.com')), String(status));   // LinkedIn answers 999 to everything that is no browser
}
}

if (part('home')) {
// ---------- home: every control ----------
const p = await open('/en/', 1440);
const posts = [];
p.on('request', (r) => { if (r.method() === 'POST') posts.push({ url: r.url(), body: r.postData() }); });
await sleep(500);

// copy the prompt for contributors
await tap(p, '[data-copy="agent-prompt"]');
const prompt = await p.evaluate(() => navigator.clipboard.readText());
ok('agent prompt copied', prompt.includes('shramko-gigasplat') && prompt.includes('/issues/12'), String(prompt.length));

// request form, negative control: empty form says what is missing, sends nothing, the button stays orange
const leadsBefore = posts.filter((x) => x.url.endsWith('/api/lead')).length;
const bg0 = await p.$eval('#rq-send', (b) => getComputedStyle(b).backgroundColor);
await tap(p, '#rq-send'); await sleep(200);
const neg = await p.evaluate(() => ({
    role: !document.getElementById('rq-role-err').hidden && document.getElementById('rq-role-err').textContent,
    email: !document.getElementById('rq-email-err').hidden && document.getElementById('rq-email-err').textContent,
    consent: !document.getElementById('rq-consent-err').hidden && document.getElementById('rq-consent-err').textContent,
    focus: document.activeElement?.name, invalid: document.getElementById('rq-email').getAttribute('aria-invalid'),
    describedby: document.getElementById('rq-email').getAttribute('aria-describedby'),
    disabled: document.getElementById('rq-send').disabled, bg: getComputedStyle(document.getElementById('rq-send')).backgroundColor,
}));
ok('empty form: hint at every missing field', neg.role && neg.email && neg.consent, JSON.stringify(neg));
ok('empty form: focus on the first missing field', neg.focus === 'role', neg.focus);
ok('empty form: aria-invalid and aria-describedby', neg.invalid === 'true' && /rq-email-err/.test(neg.describedby || ''));
ok('empty form: nothing sent', posts.filter((x) => x.url.endsWith('/api/lead')).length === leadsBefore);
ok('empty form: button not disabled, same colour', !neg.disabled && neg.bg === bg0, `${bg0} -> ${neg.bg}`);

// "Request for this" picks the role; a reload keeps what was typed
await tap(p, 'a[data-role="museum"]'); await sleep(300);
ok('card button picks the role', await p.$eval('input[name=role][value=museum]', (r) => r.checked));
await tap(p, 'input[name=input][value=scan]');
await p.type('#rq-email', 'check@example.org');
await p.type('#rq-message', 'Automatic check of the form, please ignore.');
await p.reload({ waitUntil: 'networkidle0' });
const kept = await p.evaluate(() => ({ role: document.querySelector('input[name=role]:checked')?.value, input: document.querySelector('input[name=input]:checked')?.value, email: document.getElementById('rq-email').value, msg: document.getElementById('rq-message').value }));
ok('reload keeps the request text', kept.role === 'museum' && kept.input === 'scan' && kept.email === 'check@example.org' && kept.msg.startsWith('Automatic'), JSON.stringify(kept));
await tap(p, '#rq-consent');
await tap(p, '#rq-send'); await sleep(150);
ok('sending shows "Sending…" with aria-busy', await p.$eval('#rq-send', (b) => b.getAttribute('aria-busy') === 'true' && /Sending/.test(b.textContent) && !b.disabled));
await tap(p, '#rq-send'); // a second click while sending is ignored
await sleep(3800);
const rqStatus = await p.$eval('#rq-status', (e) => e.textContent);
ok('request sent, number shown', /L-\d{8}-/.test(rqStatus), rqStatus);
ok('one click = one request', posts.filter((x) => x.url.endsWith('/api/lead')).length === leadsBefore + 1);
const leadBody = JSON.parse(posts.filter((x) => x.url.endsWith('/api/lead')).pop()?.body || '{}');
ok('request carries role, input, consent, honeypot, timer', leadBody.role === 'museum' && leadBody.input === 'scan' && leadBody.consent === true && leadBody.website === '' && leadBody.t >= 3000, JSON.stringify(leadBody).slice(0, 200));
ok('form cleared after sending', await p.$eval('#rq-email', (e) => e.value === ''));

// feedback dialog
ok('dialog closed is hidden', await p.$eval('#fb', (d) => getComputedStyle(d).display === 'none'));
await tap(p, '.fb-open');
ok('dialog opens', await p.$eval('#fb', (d) => d.open));
await tap(p, '#fb-send'); await sleep(100);
ok('empty feedback refused at the field', await p.$eval('#fb-message-err', (e) => !e.hidden && e.textContent.length > 3));
await p.type('#fb-message', 'Automatic check: bug without the technical data tick.');
await tap(p, '#fb-send'); await sleep(3800);
const rep = JSON.parse(posts.filter((x) => x.url.endsWith('/api/report')).pop()?.body || '{}');
ok('bug without the tick sends no diagnostics', rep.kind === 'bug' && rep.diagnosticsConsent === false && rep.diagnostics === undefined, JSON.stringify(rep).slice(0, 200));
ok('report number shown', /R-\d{8}-\d+/.test(await p.$eval('#fb .form-status', (e) => e.textContent)));
await tap(p, '.tab:nth-of-type(3)');
ok('cooperation tab shows the way to the request form', await p.$eval('.fb-coop', (e) => !e.hidden && getComputedStyle(e).display !== 'none'));
ok('diag tick hidden on cooperation', await p.$eval('.fb-diag', (e) => e.hidden));
await p.keyboard.press('Escape');
ok('Escape closes dialog', await p.$eval('#fb', (d) => !d.open));

// events
const ev = posts.filter((x) => x.url.endsWith('/api/e')).map((x) => JSON.parse(x.body).e);
for (const e of ['page_view', 'prompt_copy', 'cta_click', 'feedback_open', 'lead_submit']) ok(`event ${e} sent`, ev.includes(e), ev.join(','));

// hidden really hidden, outside links in a new tab, targets
const hid = await p.$$eval('[hidden]', (els) => els.filter((e) => getComputedStyle(e).display !== 'none').length);
ok('[hidden] elements are not displayed', hid === 0, String(hid));
const ext = await p.$$eval('a[href^="http"], a[href^="mailto"]', (as) => as.filter((a) => a.target !== '_blank' || !/noopener/.test(a.rel)).map((a) => a.href));
ok('outside links open in a new tab with noopener', ext.length === 0, ext.join(' '));
const small = await p.$$eval('a, button, summary, input[type=checkbox], input[type=radio]', (els) => els.filter((e) => {
    if (e.closest('[hidden], dialog:not([open]), .hp, .sr-only, .skip')) return false;
    if (e.matches('input')) e = e.closest('label') || e;
    const r = e.getBoundingClientRect();
    if (!r.width) return false;
    const inline = e.matches('p a, dd a, li a, span a, td a, figcaption a, small a') && !e.classList.contains('btn');
    return !inline && (r.height < 43.5 || r.width < 24);
}).map((e) => (e.className || e.tagName) + ':' + Math.round(e.getBoundingClientRect().height)));
ok('control targets at least 44 px high (inline text links excepted)', small.length === 0, small.slice(0, 8).join(' '));
await p.close();
}

if (part('letter')) {
// ---------- the e-mail list of the test period and the page of its letter (the live server sends no letter to a check) ----------
if (!LIVE) {
    const q = await open('/pl/', 375);
    const sent = [];
    q.on('request', (r) => { if (r.method() === 'POST') sent.push({ path: new URL(r.url()).pathname, body: r.postData() }); });
    const last = (path) => JSON.parse(sent.filter((x) => x.path === path).pop()?.body || '{}');
    ok('test period form is shown when the server is open', await q.$eval('#join', (e) => !e.hidden));
    ok('news is not ticked beforehand', await q.$eval('#jn-news', (e) => !e.checked));
    await tap(q, '#jn-send'); await sleep(150);
    ok('test period: an empty address is refused at the field', await q.$eval('#jn-email-err', (e) => !e.hidden && e.textContent.length > 3) && !sent.some((x) => x.path === '/api/access'));
    await q.type('#jn-email', 'check@example.com');
    await tap(q, '#jn-send'); await sleep(3800);
    const b = last('/api/access');
    ok('test period: address, language, no news, honeypot, timer', b.email === 'check@example.com' && b.name === '' && b.news === false && b.lang === 'pl' && b.website === '' && b.t >= 3000, JSON.stringify(b));
    ok('test period: the page says to look for the letter', await q.$eval('#jn-status', (e) => e.classList.contains('ok') && e.textContent.length > 20));
    await q.close();
    for (const [hash, what, path, want] of [['#c=good-token-0123456789', 'confirm', '/api/access/confirm', 'confirmed'], ['#u=good-token-0123456789', 'stop', '/api/access/leave', 'stopped'], ['#u=good-token-0123456789', 'erase', '/api/access/leave', 'erased'], ['#c=bad-token-0123456789', 'confirm', '/api/access/confirm', 'wrong']]) {
        const l = await open(`/ru/access/${hash}`, 375, { quiet: want === 'wrong' });
        const got = [];
        l.on('request', (r) => { if (r.method() === 'POST') got.push({ path: new URL(r.url()).pathname, body: JSON.parse(r.postData()) }); });
        ok(`letter page ${want}: the key leaves the address line, nothing is sent before a press`, await l.evaluate(() => location.hash === '') && !got.some((x) => x.path.startsWith('/api/access')));
        await tap(l, `[data-do="${what}"]`); await sleep(400);
        const g = got.filter((x) => x.path === path);
        ok(`letter page ${want}`, g.length === 1 && g[0].body.token === hash.slice(3) && (what === 'confirm' || g[0].body.erase === (what === 'erase')) && await l.$eval('#ac-status', (e, k) => e.textContent === e.dataset[k], want), JSON.stringify(g));
        await l.close();
    }
}
}

if (part('first')) {
// ---------- the main door on the first screen of a phone: connect ----------
for (const lang of LANGS) {
    const q = await open(`/${lang}/`, 375);
    const box = await q.$eval('.hero a.btn-hot[href="#connect"]', (b) => { const r = b.getBoundingClientRect(); return { bottom: r.bottom, width: r.width, screen: innerHeight }; });
    ok(`${lang}: connect button on the first screen of a phone`, box.bottom < box.screen && box.width >= 280, JSON.stringify(box));
    await q.close();
}

// ---------- the prompt on the first screen, every language ----------
const SKILL = 'https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/skills/splat-scene/SKILL.md';
const HERO = '.hero [data-copy="guide-prompt"]';
const LOST = 'nothing was copied';
// "allowed": the normal way; "refused": the page may not use the clipboard; "blocked": the old way of copying is off too
for (const lang of LANGS) for (const mode of ['allowed', 'refused', 'blocked']) {
    const q = await open(`/${lang}/`, 375, { before: async (pg) => { if (mode !== 'allowed') await pg.evaluateOnNewDocument((both) => { Clipboard.prototype.writeText = () => Promise.reject(new DOMException('refused', 'NotAllowedError')); if (both) document.execCommand = () => false; }, mode === 'blocked'); } });
    await q.bringToFront();
    if (mode === 'allowed') {
        const box = await q.$eval(HERO, (b) => { const r = b.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, width: r.width, screen: innerHeight }; });
        ok(`${lang}: copy button on the first screen of a phone, at least 280 px wide`, box.bottom < box.screen && box.width >= 280, JSON.stringify(box));
        await q.evaluate((t) => navigator.clipboard.writeText(t), LOST);
    }
    const want = await q.$eval('#guide-prompt', (e) => e.textContent);
    ok(`${lang}: prompt names the skill once`, want.split(SKILL).length === 2 && want.split('\n').length === 4, want.slice(0, 80));
    const before = await q.$eval(HERO, (b) => b.textContent);
    await q.focus(HERO); // by keyboard
    await q.keyboard.press('Enter'); await sleep(250);
    const got = await q.evaluate(async (sel) => ({ clip: await navigator.clipboard.readText(), button: document.querySelector(sel).textContent, line: document.querySelector('.hero .copy-status').textContent, bad: document.querySelector('.hero .copy-status').classList.contains('bad'), marked: getSelection().toString(), focus: document.activeElement?.dataset.copy || document.activeElement?.id, texts: JSON.parse(document.getElementById('gs-data').textContent).copy }), HERO);
    if (mode === 'blocked') {
        ok(`${lang}: copying impossible: the prompt is selected and the line says what to press`, got.marked.trim() === want.trim() && got.line === got.texts.fail && got.bad && got.button === before && got.focus === 'guide-prompt', JSON.stringify(got).slice(0, 300));
    } else {
        ok(`${lang}: Enter copies the prompt (${mode})`, got.clip.replace(/\r/g, '') === want, got.clip.slice(0, 80));
        ok(`${lang}: the page says it is copied (${mode})`, got.button === got.texts.done && got.line === got.texts.next && !got.bad && got.focus === 'guide-prompt', JSON.stringify(got).slice(0, 300));
        await q.evaluate((t) => navigator.clipboard.writeText?.(t).catch(() => {}), LOST);
        await sleep(3000);
        ok(`${lang}: the button gets its words back (${mode})`, await q.$eval(HERO, (b) => b.textContent) === before);
    }
    await q.close();
}
}

if (part('files')) {
// ---------- error plaque: a foreign error stays silent, an error of our own script shows the plaque ----------
{
    const q = await open('/en/', 1200, { boom: true, quiet: true });
    await q.evaluate(() => setTimeout(() => { throw new Error('foreign error'); }, 0)); await sleep(300);
    ok('foreign error: no plaque', await q.$eval('#err-plaque', (e) => e.hidden));
    await q.evaluate(() => { const s = document.createElement('script'); s.src = '/assets/js/boom.js'; document.body.append(s); }); await sleep(600);
    ok('our script error: plaque shown', await q.$eval('#err-plaque', (e) => !e.hidden && getComputedStyle(e).display !== 'none'));
    await tap(q, '#err-report');
    ok('plaque "Report" opens Bug with the tick set', await q.evaluate(() => document.getElementById('fb').open && document.querySelector('input[name=kind]:checked').value === 'bug' && document.querySelector('input[name=diag]').checked));
    await q.close();
}

// ---------- files and anchors ----------
const internal = new Set();
for (const path of ['/en/', '/es/', '/pl/', '/ru/', '/en/privacy/', '/404.html']) {
    const q = await open(path, 1200, { allow404: true });
    for (const h of await q.$$eval('a[href], link[href], script[src], img[src], source[srcset]', (els) => els.map((e) => e.getAttribute('href') || e.getAttribute('src') || e.getAttribute('srcset').split(' ')[0]))) {
        if (h.startsWith('/')) internal.add(h.split('#')[0]);
        if (h.startsWith('#') && h.length > 1) ok(`anchor ${path}${h}`, await q.$(`[id="${h.slice(1)}"]`) !== null);
        if (h.startsWith('/') && h.includes('#')) internal.add(h);
    }
    await q.close();
}
for (const extra of ['/robots.txt', '/sitemap.xml', '/llms.txt', '/og.png', '/favicon.svg', '/release.json', '/en/index.md', '/ru/index.md']) internal.add(extra);
for (const h of internal) {
    const [file, frag] = h.split('#');
    const r = await fetch(BASE + file);
    ok(`file ${file}`, r.status === 200, String(r.status));
    if (frag) ok(`anchor ${h}`, (await r.text()).includes(`id="${frag}"`));
}

// ---------- weight and layout shift ----------
const wp = await open('/en/', 1440);
await sleep(500);
const bytes = await wp.evaluate(() => { const nav = performance.getEntriesByType('navigation')[0]; return nav.decodedBodySize + performance.getEntriesByType('resource').filter((r) => !r.name.includes('/img/andrii') && !r.name.includes('/api/')).reduce((a, r) => a + r.decodedBodySize, 0); });
const cls = await wp.evaluate(() => new Promise((res) => { let s = 0; new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) s += e.value; }).observe({ type: 'layout-shift', buffered: true }); setTimeout(() => res(s), 500); }));
ok('home page under 600 KB without the photo (uncompressed)', bytes < 600 * 1024, `${bytes} B`);
ok('layout shift below 0.05', cls < 0.05, cls.toFixed(4));
console.log(`home bytes ${bytes}, CLS ${cls.toFixed(4)}`);
await wp.close();
}

ok('no console errors or CSP violations', problems.length === 0, problems.slice(0, 10).join('\n'));
await browser.close();
const pass = results.filter((r) => r.pass).length;
console.log(`checks: ${pass} passed, ${results.length - pass} failed`);
process.exit(results.length === pass ? 0 : 1);
