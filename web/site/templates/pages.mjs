// HTML templates of the Shramko Gigasplat landing page. Text comes only from content/<lang>.json; this
// file holds structure. Inline markup allowed in content strings: **bold** and [text](@linkKey or https://...).

import { SECTION } from '../tools/articles.mjs';

/** One author on all his sites: the address of his page there is the name of the person in the markup. */
export const AUTHOR = 'https://shramko.flyreelstudio.eu/#andrii';

export const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export function makeFmt(links, lang) {
    const url = (u) => (u === '@privacy' ? `/${lang}/privacy/` : u.startsWith('@') ? (links[u.slice(1)] ?? '#').replace('{lang}', lang) : u);
    const ext = (u) => /^https?:/.test(u);
    const fmt = (s) => esc(s)
        .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
        .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, t, u) => {
            const h = url(u);
            return `<a href="${esc(h)}"${ext(h) ? ' target="_blank" rel="noopener"' : ''}>${t}</a>`;
        });
    const plain = (s) => String(s ?? '').replace(/\*\*(.+?)\*\*/g, '$1').replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '$1');
    const md = (s) => String(s ?? '').replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, t, u) => `[${t}](${url(u).startsWith('/') ? links.site + url(u) : url(u)})`);
    return { fmt, plain, md, url };
}

const a = (href, text, attrs = '') => `<a href="${esc(href)}"${/^https?:|^mailto:/.test(href) ? ' target="_blank" rel="noopener"' : ''}${attrs}>${text}</a>`;
const opt = (ctx) => ` <span class="opt">${esc(ctx.c.request.optional)}</span>`;

function head(ctx, page) {
    const { c, lang, langs, site, assets, translated } = ctx;
    const at = ctx.at ?? {};   // an article brings its own addresses, title and picture
    const pathOf = (code) => at.paths?.[code] ?? (page === 'home' ? '' : `${page}/`);
    const path = pathOf(lang);
    const key = page === 'home' ? 'home' : page;
    const title = at.title ?? c.meta[`${key}Title`];
    const desc = at.description ?? c.meta[`${key}Description`] ?? c.meta.homeDescription;
    const alt = langs.filter((l) => l.translated).map((l) => `<link rel="alternate" hreflang="${l.code}" href="${site}/${l.code}/${pathOf(l.code)}">`).join('\n');
    const preload = assets.preload(lang).map((f) => `<link rel="preload" href="${f}" as="font" type="font/woff2" crossorigin>`).join('\n');
    const index = page !== 'notFound' && page !== 'access';   // the page of a private link is for one person
    return `<!doctype html>
<html lang="${translated ? lang : 'en'}" data-page="${page}" data-lang="${lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title>
<meta name="description" content="${esc(desc)}">
${translated && index ? '' : '<meta name="robots" content="noindex">\n'}${index ? `<link rel="canonical" href="${site}/${lang}/${path}">
${alt}
<link rel="alternate" hreflang="x-default" href="${site}/en/${pathOf('en')}">
<link rel="alternate" type="text/markdown" href="${site}/${lang}/${path}index.md">
` : ''}<meta name="theme-color" content="#0b0e14">
<meta property="og:type" content="${at.type ?? 'website'}">
<meta property="og:site_name" content="${esc(c.meta.siteName)}">
<meta property="og:title" content="${esc(at.ogTitle ?? title)}">
<meta property="og:description" content="${esc(desc)}">
<meta property="og:url" content="${site}/${lang}/${path}">
<meta property="og:image" content="${site}${at.image ?? '/og.png'}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="${esc(at.imageAlt ?? c.meta.ogAlt)}">${at.published ? `\n<meta property="article:published_time" content="${at.published}">\n<meta property="article:modified_time" content="${at.updated}">\n<meta name="author" content="Andrii Shramko">` : ''}
<meta property="og:locale" content="${{ en: 'en_US', es: 'es_ES', pl: 'pl_PL', ru: 'ru_RU' }[lang]}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
${preload}
<link rel="stylesheet" href="${assets.css}">
<script type="module" src="${assets.js}"></script>${page === 'home' ? `\n<script type="module" src="${assets.art}"></script>` : ''}
</head>`;
}

function langSwitch(ctx, page, cls) {
    const { c, lang, langs } = ctx;
    const pathOf = (code) => ctx.at?.paths[code] ?? (page === 'home' || page === 'notFound' ? '' : `${page}/`);
    return `<nav class="${cls}" aria-label="${esc(c.nav.language)}"><ul>${langs.map((l) => `<li><a href="/${l.code}/${pathOf(l.code)}" hreflang="${l.code}" lang="${l.code}" data-lang="${l.code}"${l.code === lang ? ' aria-current="true"' : ''}>${l.code.toUpperCase()}</a></li>`).join('')}</ul></nav>`;
}

function header(ctx, page) {
    const { c, lang } = ctx;
    const base = page === 'home' ? '' : `/${lang}/`;
    const nav = [['#how', c.nav.how], ['#tools', c.nav.tools], ['#status', c.nav.status], ['#story', c.nav.story], [`/${lang}/compare/`, c.nav.compare], [`/${lang}/${SECTION[lang]}/`, c.nav.articles], ['#build', c.nav.build], ['#faq', c.nav.faq]];
    return `<a class="skip" href="#main">${esc(c.meta.skip)}</a>
<header class="top">
  <a class="mark" href="/${lang}/" aria-label="${esc(c.meta.siteName)}"><svg class="mark-icon" viewBox="0 0 32 32" aria-hidden="true"><circle cx="16" cy="16" r="13" fill="none" stroke="#5b6f8c" stroke-width="2" stroke-dasharray="2 4"/><circle cx="16" cy="16" r="7.5" fill="none" stroke="#f39a4c" stroke-width="2.4"/><circle cx="16" cy="16" r="3" fill="#ffd27f"/></svg><span>Gigasplat</span></a>
  <nav class="nav" aria-label="${esc(c.meta.menu)}">${nav.map(([h, t]) => `<a href="${h.startsWith('#') ? base : ''}${h}">${esc(t)}</a>`).join('')}</nav>
  <a class="btn btn-hot btn-small top-cta" href="${base}#connect" data-track="cta_click" data-where="header">${esc(c.nav.prompt)}</a>
  ${langSwitch(ctx, page, 'top-lang')}
</header>`;
}

function feedbackDialog(ctx) {
    const { c, lang } = ctx;
    const f = c.feedback;
    return `<button class="fb-open" type="button" data-fb="bug">${esc(f.button)}</button>
<div class="err-plaque" id="err-plaque" role="alert" hidden><p>${esc(f.errorPlaque)}</p><div class="err-actions"><button type="button" class="btn btn-hot btn-small" id="err-report">${esc(f.errorReport)}</button><button type="button" class="btn btn-small" id="err-close">${esc(f.errorClose)}</button></div></div>
<dialog id="fb" aria-labelledby="fb-title">
  <form method="dialog" class="fb-form" novalidate>
    <div class="fb-head"><h2 id="fb-title">${esc(f.title)}</h2><button type="button" class="icon-btn" id="fb-close" aria-label="${esc(f.close)}">×</button></div>
    <fieldset class="tabs"><legend>${esc(f.kindLabel)}</legend>
      <label class="tab"><input type="radio" name="kind" value="bug" checked><span>${esc(f.bug)}</span></label>
      <label class="tab"><input type="radio" name="kind" value="idea"><span>${esc(f.idea)}</span></label>
      <label class="tab"><input type="radio" name="kind" value="coop"><span>${esc(f.coop)}</span></label>
    </fieldset>
    <div class="fb-msg">
      <label for="fb-message">${esc(f.message)}</label>
      <textarea id="fb-message" name="message" rows="5" maxlength="2000" required aria-describedby="fb-message-err"></textarea>
      <p class="field-err" id="fb-message-err" hidden></p>
      <label for="fb-contact">${esc(f.contact)}${opt(ctx)}</label>
      <input id="fb-contact" name="contact" type="text" maxlength="200" autocomplete="email" placeholder="${esc(f.contactPh)}">
      <div class="fb-diag"><label class="tick"><input type="checkbox" name="diag"><span>${esc(f.diag)}</span></label><p class="small">${esc(f.diagList)}</p></div>
      <div class="hp" aria-hidden="true"><label>Website <input name="website" tabindex="-1" autocomplete="off"></label></div>
      <p class="form-status" role="status" aria-live="polite"></p>
      <div class="fb-actions"><button type="button" class="btn btn-hot" id="fb-send">${esc(f.send)}</button></div>
    </div>
    <div class="fb-coop" hidden>
      <p>${esc(f.coopText)}</p>
      <p><a class="btn btn-hot" href="/${lang}/#request" id="fb-coop-go" data-track="cta_click" data-where="feedback">${esc(f.coopGo)}</a></p>
    </div>
  </form>
</dialog>`;
}

function footer(ctx, page) {
    const { c, lang, links } = ctx;
    const f = c.footer;
    const base = page === 'home' ? '' : `/${lang}/`;
    const sections = ['how', 'tools', 'status', 'build', 'story', 'different', 'ways', 'learnt', 'detail', 'who', 'request', 'faq'];
    return `<footer class="foot">
  <nav class="foot-nav" aria-label="${esc(f.sections)}"><p class="small">${esc(f.sections)}:</p><p class="foot-links">${sections.map((id) => `<a href="${base}#${id}">${esc(c.nav[id])}</a>`).join('')}<a href="/${lang}/compare/">${esc(c.nav.compare)}</a><a href="/${lang}/${SECTION[lang]}/">${esc(c.nav.articles)}</a></p></nav>
  <div class="foot-grid">
    <div>
      <p class="foot-name">${esc(f.by)}</p>
      <p class="small">${esc(f.licence)}</p>
      <p class="small">${esc(f.notAffiliated)}</p>
    </div>
    <div>
      <p class="foot-links">${a(links.repo, esc(f.repo), ' data-track="repo_click" data-where="footer"')}</p>
      <p class="foot-links"><a href="/${lang}/privacy/">${esc(f.privacy)}</a> · <button type="button" class="link-btn" data-fb="bug">${esc(f.feedback)}</button></p>
    </div>
    <div>
      <p class="small">${esc(f.languages)}:</p>
      ${langSwitch(ctx, page, 'foot-lang')}
    </div>
  </div>
</footer>`;
}

function dataBlock(ctx) {
    const { c, lang } = ctx;
    const r = c.request;
    const data = {
        lang,
        feedback: c.feedback,
        request: { sending: r.sending, ok: r.ok, fail: r.fail, limited: r.limited, needRole: r.needRole, needEmail: r.needEmail, needConsent: r.needConsent },
        join: { sending: c.join.sending, ok: c.join.ok, needEmail: c.join.needEmail, fail: c.join.fail, limited: c.join.limited },
        copy: { done: c.copy.done, next: c.copy.next, fail: c.copy.fail }
    };
    return `<script type="application/json" id="gs-data">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>`;
}

export function shell(ctx, page, main, extra = '') {
    const untranslated = ctx.translated ? '' : `<p class="untranslated" lang="en">${esc(ctx.c.meta.untranslated)}</p>`;
    return `${head(ctx, page)}
<body class="page-${page}">
${header(ctx, page)}
${untranslated}
<main id="main" tabindex="-1">
${main}
</main>
${footer(ctx, page)}
${feedbackDialog(ctx)}
${dataBlock(ctx)}
${extra}
</body>
</html>
`;
}

const figure = (src, w, h, alt, caption, eager = false) => `<figure class="diagram"><img src="${src}" width="${w}" height="${h}" alt="${esc(alt)}"${eager ? ' fetchpriority="high"' : ' loading="lazy" decoding="async"'}>${caption ? `<figcaption>${caption}</figcaption>` : ''}</figure>`;

// a big headline breaks neither inside a word with a hyphen nor after a word of one letter
const headline = (s) => esc(s).replace(/(?<=^|\s)(\S)\s/g, '$1\u00a0').replace(/[^\s-]+-[^\s-]+/g, '<span class="nb">$&</span>');

// a copy button and its message line; main.js finds the line in the nearest .copy-zone
const copyButton = (ctx, id, where, text, cls = '') => `<button type="button" class="btn btn-hot${cls ? ' ' + cls : ''}" data-copy="${id}" data-where="${where}">${esc(text)}</button>`;
const copyStatus = '<p class="copy-status" role="status" aria-live="polite"></p>';

/** The numbers of one request of the test scene, from content/scene.json, in the words of the language. */
function stepFacts(ctx, i) {
    const s = ctx.scene[i];
    const say = (k, n) => ctx.c.story.labels[k].replace('{n}', n.toLocaleString(ctx.lang === 'en' ? 'en-US' : ctx.lang));
    return ['views', 'width', 'trusted', 'credits'].filter((k) => s[k] !== undefined).map((k) => say(k, s[k]));
}

/** A picture drawn by src/js/art.js; the labels are text, so they are translated, read aloud and found. */
const art = (name, alt, labels, attrs = '') => `<figure class="art art-${name}" data-art="${name}"${attrs}><canvas role="img" aria-label="${esc(alt)}"></canvas>${labels}</figure>`;
const teachArt = (A) => art('teach', A.alt, `<ul class="art-tools">${A.tools.map((x) => `<li>${esc(x)}</li>`).join('')}</ul><p class="art-agent"><span>${esc(A.agent)}</span> <span>+ ${esc(A.skill)}</span></p><figcaption>${esc(A.you)}</figcaption><noscript><img src="/og.png" width="1200" height="630" alt=""></noscript>`);

/** Text with the numbers of the finished scene, from content/scene.json. */
function madeText(ctx, s) {
    const m = ctx.made, say = (n, o) => n.toLocaleString(ctx.lang === 'en' ? 'en-US' : ctx.lang, o);
    const v = { rings: m.rings, views: say(m.views), trusted: say(m.trusted), share: Math.floor(100 * m.trusted / m.views), million: say(m.splats / 1e6, { maximumFractionDigits: 1 }), dot: m.dot };
    return s.replace(/\{(\w+)\}/g, (_, k) => v[k]);
}
function sceneArt(ctx) {
    const M = ctx.c.story.made, x = (s) => esc(madeText(ctx, s)), m = ctx.made;
    return art('scene', madeText(ctx, M.alt), `<ol class="made"><li><b>1</b> ${x(M.photo)}</li><li><b>11</b> ${x(M.walk)}</li><li><b>${x('{views}')}</b> ${x(M.views)}<span>${x(M.gold)}</span></li><li><b class="gold">${x(M.splats)}</b> ${x(M.trained)}<span>${x(M.dot)}</span></li></ol><figcaption>${x(M.note)}</figcaption>`, ` data-splats="${m.splats}" data-dot="${m.dot}"`);
}

/** The ways to connect the know-how for good: buttons that open a program filled in, and lines to copy. All from the address of our MCP server and the name of the repository. */
export function connectWays({ site, links }) {
    const url = `${site}/mcp`, repo = links.repo.replace('https://github.com/', '');
    const q = (o) => new URLSearchParams(o).toString().replace(/\+/g, '%20');
    return {
        claude: `https://claude.ai/customize/connectors?${q({ modal: 'add-custom-connector', connectorName: 'Gigasplat', connectorUrl: url })}`,
        vscode: `vscode:mcp/install?${encodeURIComponent(JSON.stringify({ name: 'gigasplat', type: 'http', url }))}`,
        cursor: `cursor://anysphere.cursor-deeplink/mcp/install?${q({ name: 'gigasplat', config: Buffer.from(JSON.stringify({ url })).toString('base64') })}`,
        code: `claude mcp add --transport http --scope user gigasplat ${url}`,
        codex: `codex mcp add gigasplat --url ${url}`,
        codePlugin: `claude plugin install splat-scene --marketplace ${repo}`,
        codexPlugin: `codex plugin marketplace add ${repo}\ncodex plugin add splat-scene@gigasplat`,
        skills: `npx skills add ${repo}`,
        address: url
    };
}

// the three scenes on the first page: one picture, what is in each window, the way to the viewer
function compareSection(ctx) {
    const { c, lang } = ctx, P = c.compare;
    return `<section class="compare-home" id="compare" aria-labelledby="compare-title">
  <div class="section-head"><h2 id="compare-title">${esc(P.h1)}</h2><p>${esc(P.lead)}</p></div>
  <a class="shot" href="/${lang}/compare/" data-track="cta_click" data-where="compare-poster"><img src="/img/compare/poster-1600.webp" srcset="/img/compare/poster-900.webp 900w, /img/compare/poster-1600.webp 1600w" sizes="(max-width: 1100px) 94vw, 1200px" width="1600" height="600" alt="${esc(P.posterAlt)}" loading="lazy" decoding="async"></a>
  <ol class="trio">${P.windows.map((w) => `<li><h3>${esc(w.t)}</h3><p>${esc(w.p)}</p></li>`).join('')}</ol>
  <p class="row-btns"><a class="btn btn-hot btn-big" href="/${lang}/compare/" data-track="cta_click" data-where="compare-home">${esc(P.link)} →</a></p>
  <p class="small">${esc(P.credit)}</p>
</section>`;
}

// The sunken city: a picture and the way to the scene on superspl.at. The scene itself is heavy, so it is never loaded or
// embedded here. No address in content/links.json: no block. The pictures lie on the hub beside the releases, not in git
// (docs/warnings.md, 4); web/deploy/scenes.sh puts them there, and the names carry the hash of what is in them.
export const CITY = { small: '/scenes/city/poster-900.cae2cd019b.webp', big: '/scenes/city/poster-1600.601c7d5966.webp' };
export function citySection(ctx) {
    const { c, links } = ctx, V = c.city;
    if (!links.city) return '';
    const open = (where, cls, body) => `<a class="${cls}" href="${esc(links.city)}" target="_blank" rel="noopener" data-track="cta_click" data-where="${where}">${body}</a>`;
    return `<section class="city-home" id="city" aria-labelledby="city-title">
  <div class="city-grid">
    <div class="city-say"><h2 id="city-title">${headline(V.title)}</h2><p>${esc(V.text)}</p></div>
    ${open('city-poster', 'shot', `<img src="${CITY.big}" srcset="${CITY.small} 900w, ${CITY.big} 1600w" sizes="(max-width: 900px) 94vw, 730px" width="1600" height="900" alt="${esc(V.alt)}" loading="lazy" decoding="async">`)}
    <div class="city-do">
      <p class="city-heavy">${esc(V.heavy)}</p>
      <p class="row-btns">${open('city', 'btn btn-hot btn-big', `${esc(V.open)} →`)} <a class="btn btn-big" href="#connect" data-track="cta_click" data-where="city-connect">${esc(c.hero.connect)}</a></p>
      <p class="small">${esc(V.credit)}</p>
    </div>
  </div>
</section>
`;
}

function connectSection(ctx) {
    const C = ctx.c.connect, w = connectWays(ctx);
    const open = (id, text) => `<a class="btn btn-hot" href="${esc(w[id])}"${id === 'claude' ? ' target="_blank" rel="noopener"' : ''} data-track="connect_click" data-where="${id}">${esc(text)}</a>`;
    const card = (id, body) => `<li class="lcard copy-zone"><h3>${esc(C[id].t)}</h3><p>${esc(C[id].d)}</p>${body}</li>`;
    const line = (id) => card(id, `<pre class="prompt" id="connect-${id}" tabindex="0">${esc(w[id])}</pre>
      <p class="row-btns"><button type="button" class="btn" data-copy="connect-${id}" data-event="connect_click" data-where="${id}" data-next="${esc(C.next)}">${esc(C[id].b)}</button></p>${copyStatus}`);
    return `
<section class="connect" id="connect" aria-labelledby="connect-title">
  <div class="section-head"><h2 id="connect-title">${esc(C.title)}</h2><p>${esc(C.intro)}</p></div>
  <ul class="connect-grid">
    ${card('claude', `<p class="row-btns">${open('claude', C.claude.b)}</p>`)}
    ${card('editors', `<p class="row-btns">${open('vscode', C.editors.vscode)} ${open('cursor', C.editors.cursor)}</p>`)}
    ${['code', 'codex', 'address'].map(line).join('\n    ')}
  </ul>
  <details class="fold connect-more"><summary>${esc(C.more)}</summary>
    <p>${esc(C.moreIntro)}</p>
    <ul class="connect-grid">
    ${['codePlugin', 'codexPlugin', 'skills'].map(line).join('\n    ')}
    </ul>
    <p><a class="text-link" href="#prompt">${esc(ctx.c.copy.button)} ↑</a></p>
  </details>
  <p class="small">${esc(C.note)}</p>
  <p class="small">${esc(C.tested)}</p>
  ${joinForm(ctx)}
</section>`;
}

/** The e-mail list of the test period. It stays hidden until /api/access says that letters can be sent. */
function joinForm(ctx) {
    const J = ctx.c.join;
    return `<div class="join" id="join" hidden>
    <h3>${esc(J.title)}</h3>
    <p>${esc(J.lead)}</p>
    <form class="rq-form" id="jn" method="post" action="/api/access" novalidate>
      <label for="jn-email">${esc(J.email)}</label>
      <input id="jn-email" name="email" type="email" maxlength="254" autocomplete="email" inputmode="email" required aria-describedby="jn-email-err">
      <p class="field-err" id="jn-email-err" hidden></p>
      <label for="jn-name">${esc(J.name)}${opt(ctx)}</label>
      <input id="jn-name" name="name" type="text" maxlength="100" autocomplete="name">
      <label class="tick"><input type="checkbox" id="jn-news" name="news"><span>${esc(J.news)}</span></label>
      <p class="small">${ctx.F.fmt(J.data)}</p>
      <div class="hp" aria-hidden="true"><label>Website <input name="website" tabindex="-1" autocomplete="off"></label></div>
      <button type="submit" class="btn btn-hot btn-big" id="jn-send">${esc(J.send)}</button>
      <p class="form-status" id="jn-status" role="status" aria-live="polite"></p>
    </form>
  </div>`;
}

function table(caption, cols, rows, cls) {
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="${esc(caption)}"><table class="${cls}"><caption>${esc(caption)}</caption><thead><tr>${cols.map((x) => `<th scope="col">${esc(x)}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((x, i) => (i === 0 ? `<th scope="row">${esc(x)}</th>` : `<td>${esc(x)}</td>`)).join('')}</tr>`).join('')}</tbody></table></div>`;
}

// a table that turns into one card per row on a phone: every cell carries the name of its column
function stackTable(caption, cols, rows) {
    return `<table class="t-diff" role="table"><caption>${esc(caption)}</caption><thead role="rowgroup"><tr role="row">${cols.map((x) => `<th scope="col" role="columnheader">${esc(x)}</th>`).join('')}</tr></thead><tbody role="rowgroup">${rows.map((r) => `<tr role="row">${r.map((x, i) => (i === 0 ? `<th scope="row" role="rowheader">${esc(x)}</th>` : `<td role="cell" data-label="${esc(cols[i])}">${esc(x)}</td>`)).join('')}</tr>`).join('')}</tbody></table>`;
}

// rows of the batch table: numbers from content/batches.json, labels of the language
function batchRows(ctx) {
    const { batches } = ctx;
    const T = ctx.c.learnt.table;
    const sum = (k) => batches.reduce((n, r) => n + (r[k] ?? 0), 0);
    return [...batches.map((r) => [T[r.id], r.views ?? '–', r.accepted ?? '–', r.failed ?? '–', r.credits]), [T.total, sum('views'), sum('accepted'), sum('failed'), T.totalCredits]];
}

// ---------------------------------------------------------------- home

export function homePage(ctx) {
    const { c, lang, links, F, agentPrompt, guidePrompt } = ctx;
    const H = c.hero, W = c.how, X = c.different, Y = c.ways, D = c.detail, T = c.tools, R = c.request, B = c.build, L = c.learnt, S = c.story, Z = c.status;
    const main = `
<section class="hero" id="top" aria-labelledby="hero-title">
  <div class="hero-grid">
    <div class="hero-text">
      <p class="kicker">${esc(H.kicker)}</p>
      <h1 id="hero-title"><span>${headline(H.title[0])}</span> ${headline(H.title[1])}</h1>
      <p class="hero-sub">${esc(H.sub)}</p>
    </div>
    <div class="hero-prompt copy-zone" id="prompt">
      <h2 class="sr-only" id="prompt-title">${esc(H.promptTitle)}</h2>
      <p class="hero-act"><a class="btn btn-hot btn-big" href="#connect" data-track="cta_click" data-where="hero">${esc(H.connect)}</a> <button type="button" class="btn btn-big" data-copy="guide-prompt" data-where="hero">${esc(c.copy.button)}</button></p>
      ${copyStatus}
      <details class="fold peek"><summary>${esc(H.peek)}</summary><pre class="prompt" id="guide-prompt" tabindex="0" aria-labelledby="prompt-title">${esc(guidePrompt)}</pre></details>
      <p class="agents">${F.fmt(H.agents)}</p>
    </div>
    ${teachArt(H.art)}
  </div>
  <div class="hero-more">
    <p class="status"><span class="status-dot" aria-hidden="true"></span>${esc(H.status)}</p>
    <p class="hero-links">${a(links.repo, esc(H.repo) + ' →', ' class="text-link" data-track="repo_click" data-where="hero"')} <a class="text-link" href="#request" data-track="cta_click" data-where="hero">${esc(H.cta)} →</a></p>
    <a class="byline" href="#people"><picture><source type="image/webp" srcset="/img/andrii-shramko-160.webp 1x, /img/andrii-shramko-320.webp 2x"><img src="/img/andrii-shramko-160.jpg" width="48" height="48" alt="${esc(H.photoAlt)}"></picture><span>${esc(H.by)}</span></a>
    <p class="proof">${F.fmt(H.proof)}</p>
  </div>
</section>

${citySection(ctx)}${compareSection(ctx)}
${connectSection(ctx)}

<section class="how band" id="how" aria-labelledby="how-title">
  <h2 id="how-title">${esc(W.title)}</h2>
  <ol class="big-steps">${W.steps.map((s, i) => `<li><span class="step-n">${i + 1}</span><strong>${esc(s.t)}</strong><span>${esc(s.d)}</span></li>`).join('')}</ol>
</section>

<section class="tools" id="tools" aria-labelledby="tools-title">
  <div class="section-head"><h2 id="tools-title">${esc(T.title)}</h2><p>${esc(T.intro)}</p></div>
  <ol class="tool-grid">
    ${T.items.map((x) => `<li class="lcard"><h3>${esc(x.t)}</h3><p>${esc(x.d)}</p><p class="tool-say"><span>${esc(T.labels.say)}:</span> ${esc(x.say)}</p><p class="tool-why"><strong>${esc(T.labels.why)}:</strong> ${esc(x.why)}</p></li>`).join('\n    ')}
  </ol>
  <div class="tools-more">
    <div><p>${F.fmt(T.money)}</p>
    <p class="row-btns">${a(links.programs, esc(T.programs), ' class="btn" data-track="repo_click" data-where="programs"')} ${a(links.sceneSkill, esc(T.skill), ' class="btn" data-track="repo_click" data-where="tools"')}</p></div>
    ${figure('/img/scene/all-start.webp', 1280, 800, T.planAlt, esc(T.planCaption))}
  </div>
</section>

<section class="status-sec band" id="status" aria-labelledby="status-title">
  <div class="section-head"><h2 id="status-title">${esc(Z.title)}</h2><p>${esc(Z.intro)}</p></div>
  <ul class="stand">${Z.columns.map((x, i) => `<li><h3><span class="st st-${['done', 'now', 'later'][i]}">${esc(x.t)}</span></h3><ul>${x.items.map((t) => `<li>${F.fmt(t)}</li>`).join('')}</ul></li>`).join('')}</ul>
  <div class="goal"><h3>${esc(Z.goalTitle)}</h3><p class="say gold">${esc(Z.goal)}</p></div>
  <h3>${esc(Z.planTitle)}</h3>
  <ol class="steps">${Z.plan.map((s, i) => `<li><span class="step-n">${i + 1}</span><strong>${esc(s.t)}</strong><span>${esc(s.d)}</span></li>`).join('')}</ol>
  <p>${esc(Z.planNote)} ${a(links.nextWork, esc(Z.planLink) + ' →', ' class="text-link" data-track="repo_click" data-where="next-work"')}</p>
  <details class="fold"><summary><h3>${esc(Z.caption)}</h3></summary><div class="table-wrap" tabindex="0" role="region" aria-label="${esc(Z.caption)}"><table class="t-status"><caption class="sr-only">${esc(Z.caption)}</caption><thead><tr>${Z.cols.map((x) => `<th scope="col">${esc(x)}</th>`).join('')}</tr></thead><tbody>${Z.rows.map(([p, s], i) => `<tr><th scope="row">${esc(p)}</th><td><span class="st st-${Z.kinds[i]}">${esc(s)}</span></td></tr>`).join('')}</tbody></table></div>
  <p class="small">${esc(Z.note)}</p>
  <p>${a(links.statusFile, esc(Z.link) + ' →', ' data-track="repo_click" data-where="status"')}</p></details>
</section>

<section class="build" id="build" aria-labelledby="build-title">
  <div class="section-head"><h2 id="build-title">${esc(B.title)}</h2><p class="lead">${esc(B.lead)}</p></div>
  <ol class="big-steps">${B.loop.map((s, i) => `<li><span class="step-n">${i + 1}</span><strong>${esc(s.t)}</strong><span>${esc(s.d)}</span></li>`).join('')}</ol>
  <div class="start-row">
    <p class="start-here">${a(links.startHere, `<strong>${esc(B.start)} (#12)</strong>`, ' class="btn btn-hot" data-track="issue_click" data-where="build"')} <span>${esc(B.startText)}</span></p>
    <p class="start-here">${a(links.wanted, esc(B.tasks), ' class="btn" data-track="repo_click" data-where="wanted"')} <span>${esc(B.tasksText)}</span></p>
  </div>
  <div class="doors">
    <div class="door copy-zone">
      <h3>${esc(B.agentTitle)}</h3>
      <p>${esc(B.agentText)}</p>
      <pre class="prompt" id="agent-prompt" lang="en" tabindex="0">${esc(agentPrompt)}</pre>
      <p class="small">${esc(B.promptNote)}</p>
      ${copyButton(ctx, 'agent-prompt', 'build', B.copy)}
      ${copyStatus}
    </div>
    <div class="door">
      <h3>${esc(B.proTitle)}</h3>
      <p>${esc(B.proText)}</p>
      <p class="links-col">${a(links.architecture, 'docs/architecture.md', ' data-track="repo_click" data-where="architecture"')}${a(links.decisions, 'docs/decisions.md', ' data-track="repo_click" data-where="decisions"')}${a(links.contributing, 'CONTRIBUTING.md', ' data-track="repo_click" data-where="contributing"')}${a(links.issues, 'Issues', ' data-track="repo_click" data-where="issues"')}</p>
      <h3 class="for-agents">${esc(B.forAgents)}</h3>
      <p class="links-col">${a(links.agentSetup, 'AGENT_SETUP.md', ' data-track="repo_click" data-where="agent-setup"')}${a(links.agents, 'AGENTS.md', ' data-track="repo_click" data-where="agents"')}${a(links.repoLlms, 'llms.txt', ' data-track="repo_click" data-where="llms"')}</p>
    </div>
  </div>
  <details class="fold"><summary><h3>${esc(B.levelsCaption)}</h3></summary>${table(B.levelsCaption, B.levelsCols, B.levels, 't-levels')}</details>
  <p>${esc(B.credit)}</p>
  <p class="row-btns">${a(links.repo, esc(B.repo), ' class="btn" data-track="repo_click" data-where="build"')} ${a(links.repo, '★ ' + esc(B.star), ' class="btn" data-track="star_click" data-where="build"')}</p>
</section>

<section class="story" id="story" aria-labelledby="story-title">
  <div class="section-head"><h2 id="story-title">${esc(S.title)}</h2><p>${esc(S.lead)}</p></div>
  ${sceneArt(ctx)}
  <p class="row-btns compare-link"><a class="btn btn-hot" href="/${ctx.lang}/compare/" data-track="cta_click" data-where="compare-story">${esc(c.compare.link)} →</a></p>
  <div class="art-row">
    ${art('woods', S.forest.alt, `<span class="you">${esc(S.forest.you)}</span>`)}
    <div><h3 class="say">${esc(S.forest.title)}</h3><p class="say">${esc(S.forest.room)}</p><p class="say gold">${esc(S.forest.wood)}</p><p>${esc(S.forest.text)}</p></div>
  </div>
  ${art('apart', S.worlds.alt, `<div class="one"><p class="say gold">${esc(S.worlds.one)}</p><p>${esc(madeText(ctx, S.worlds.oneText))}</p></div><div class="many"><p class="say cold">${esc(S.worlds.many)}</p><p>${esc(S.worlds.manyText)}</p></div>`)}
  <h3 class="story-h">${esc(S.stepsTitle)}</h3>
  <p class="story-intro">${ctx.F.fmt(S.intro)}</p>
  <ul class="fold-list story-steps">
    ${S.steps.map((s, i) => `<li><details class="fold" id="step-${i}"><summary><h4><span class="step-n">${i}</span> ${esc(s.t)}</h4><span class="facts">${stepFacts(ctx, i).map((x) => `<span>${esc(x)}</span>`).join(' ')}</span></summary>
      <div class="step-body"><a class="shot" href="/img/scene/step-${i}.webp" target="_blank" rel="noopener" aria-label="${esc(S.labels.zoom)}: ${i}"><img src="/img/scene/step-${i}.webp" width="960" height="600" alt="${esc(s.alt)}" loading="lazy" decoding="async"></a>
      <dl><dt>${esc(S.labels.why)}</dt><dd>${esc(s.why)}</dd><dt>${esc(S.labels.got)}</dt><dd class="res">${esc(s.got)}</dd></dl></div></details></li>`).join('\n    ')}
  </ul>
  <h3 class="story-h">${esc(S.judge.title)}</h3>
  <ul class="fold-list">
    ${S.judge.items.map((x) => `<li><details class="fold"><summary><h4>${esc(x.t)}</h4></summary><p>${esc(x.d)}</p></details></li>`).join('\n    ')}
    <li><details class="fold"><summary><h4>${esc(S.table.caption)}</h4></summary>${table(S.table.caption, S.table.cols, S.table.rows, 't-batches')}<p class="small">${esc(S.tableNote)}</p></details></li>
    <li><details class="fold"><summary><h4>${esc(S.pick.title)}</h4></summary>${S.pick.body.map((p) => `<p>${esc(p)}</p>`).join('')}</details></li>
    <li><details class="fold"><summary><h4>${esc(S.all.caption)}</h4></summary><a class="shot" href="/img/scene/all-top.webp" target="_blank" rel="noopener" aria-label="${esc(S.labels.zoom)}"><img src="/img/scene/all-top.webp" width="1280" height="800" alt="${esc(S.all.alt)}" loading="lazy" decoding="async"></a></details></li>
    <li><details class="fold" id="your-scene"><summary><h4>${esc(S.rules.title)}</h4></summary><ol class="next">${S.rules.items.map((x) => `<li>${esc(x)}</li>`).join('')}</ol></details></li>
  </ul>
  <p>${a(links.sceneStory, esc(S.more) + ' →', ' data-track="repo_click" data-where="story"')}</p>
</section>
<section class="different band" id="different" aria-labelledby="different-title">
  <div class="section-head"><h2 id="different-title">${esc(X.title)}</h2><p>${esc(X.intro)}</p></div>
  ${stackTable(X.caption, X.cols, X.rows)}
  <p class="small">${F.fmt(X.note)}</p>
</section>


<section class="ways band" id="ways" aria-labelledby="ways-title">
  <div class="section-head"><h2 id="ways-title">${esc(Y.title)}</h2><p>${esc(Y.intro)}</p></div>
  <ol class="ways-grid">
    ${Y.items.map((w, i) => `<li class="lcard" id="way-${w.id}"><span class="step-n">${i + 1}</span><h3>${esc(w.t)}</h3><p>${esc(w.d)}</p><dl><dt>${esc(Y.labels.need)}</dt><dd class="res">${esc(w.need)}</dd><dt>${esc(Y.labels.tested)}</dt><dd>${esc(w.tested)}</dd></dl><p class="way-links">${F.fmt(w.links)}</p></li>`).join('\n    ')}
  </ol>
  <p class="small">${esc(Y.note)}</p>
</section>

<section class="risks" id="risks" aria-labelledby="risks-title">
  <div class="risk-box">
    <h2 id="risks-title">${esc(c.risks.title)}</h2>
    <ul>${c.risks.items.map((r) => `<li>${F.fmt(r)}</li>`).join('')}</ul>
    <p class="row-btns">${a(links.warnings, esc(c.risks.warnings), ' class="btn" data-track="repo_click" data-where="warnings"')} ${a(links.security, esc(c.risks.security), ' class="btn" data-track="repo_click" data-where="security"')}</p>
  </div>
</section>

<section class="learnt" id="learnt" aria-labelledby="learnt-title">
  <div class="section-head"><h2 id="learnt-title">${esc(L.title)}</h2><p>${esc(L.intro)}</p></div>
  <ul class="fold-list">
    ${L.items.map((it) => `<li><details class="fold"><summary><h3>${esc(it.t)}</h3></summary>${it.tag ? `<p><span class="st st-now">${esc(it.tag)}</span></p>` : ''}<dl><dt>${esc(L.labels.problem)}</dt><dd>${esc(it.problem)}</dd><dt>${esc(L.labels.tried)}</dt><dd>${esc(it.tried)}</dd><dt>${esc(L.labels.result)}</dt><dd class="res">${esc(it.result)}</dd></dl></details></li>`).join('\n    ')}
    <li><details class="fold"><summary><h3>${esc(L.table.caption)}</h3></summary><div class="learnt-top">
        ${figure(`/img/failed-views-${lang}.svg`, 600, 420, L.chart.alt, esc(L.chart.caption))}
        <div>
          ${table(L.table.caption, L.table.cols, batchRows(ctx), 't-batches')}
          <p class="small">${esc(L.tableNote)}</p>
          <p class="small">${esc(L.rights)}</p>
        </div>
      </div></details></li>
  </ul>
  <p class="row-btns">${a(links.journal, esc(L.journal), ' class="btn" data-track="repo_click" data-where="journal"')} ${a(links.journalOpen, esc(L.open), ' class="btn" data-track="repo_click" data-where="journal-open"')}</p>
</section>

<section class="detail band" id="detail" aria-labelledby="detail-title">
  <div class="section-head"><h2 id="detail-title">${esc(D.title)}</h2><p>${esc(D.intro)}</p></div>
  <div class="split">
    <div>${D.limit.body.map((p) => `<p>${F.fmt(p)}</p>`).join('')}</div>
    <div class="pair">
      ${figure('/img/detail-even.svg', 600, 400, D.limit.evenAlt, esc(D.limit.evenCaption))}
      ${figure('/img/detail-aimed.svg', 600, 400, D.limit.aimedAlt, esc(D.limit.aimedCaption))}
    </div>
  </div>
  <details class="fold"><summary><h3>${esc(D.examples)}</h3></summary><div class="cards3">
    ${D.items.map((it) => `<article class="dcard" aria-labelledby="d-${it.id}">
      ${figure(`/img/detail-${it.id}.svg`, 600, 400, it.alt, '')}
      <h3 id="d-${it.id}">${esc(it.name)}</h3>
      <p>${esc(it.text)}</p>
      <p class="numbers">${esc(it.numbers)}</p>
      <p class="preset"><code>preset: ${esc(it.preset)}</code></p>
    </article>`).join('\n    ')}
  </div>
  <p class="more">${esc(D.more)} ${a(links.presets, esc(D.presetsLink) + ' →', ' data-track="repo_click" data-where="presets"')}</p></details>
  <p class="note">${esc(D.note)}</p>
</section>

<section class="who" id="who" aria-labelledby="who-title">
  <div class="section-head"><h2 id="who-title">${esc(c.who.title)}</h2><p>${esc(c.who.intro)}</p></div>
  <ul class="who-grid">
    ${c.who.items.map((w) => `<li class="wcard"><h3>${esc(w.t)}</h3><p>${esc(w.d)}</p><a class="btn btn-small" href="#request" data-role="${w.id}" data-track="cta_click" data-where="who-${w.id}">${esc(c.who.button)}</a></li>`).join('\n    ')}
  </ul>
</section>

<section class="request" id="request" aria-labelledby="request-title">
  <div class="rq-grid">
    <div class="rq-side">
      <h2 id="request-title">${esc(R.title)}</h2>
      <p class="lead">${esc(R.intro)}</p>
      <h3>${esc(R.nextTitle)}</h3>
      <ol class="next">${R.next.map((n) => `<li>${esc(n)}</li>`).join('')}</ol>
    </div>
    <form class="rq-form" id="rq" method="post" action="/api/lead" novalidate>
      <fieldset class="chips" id="rq-role"><legend>${esc(R.roleLabel)}</legend>
        ${Object.entries(R.roles).map(([k, v]) => `<label class="chip"><input type="radio" name="role" value="${k}" aria-describedby="rq-role-err"><span>${esc(v)}</span></label>`).join('')}
      </fieldset>
      <p class="field-err" id="rq-role-err" hidden></p>
      <fieldset class="chips" id="rq-input"><legend>${esc(R.inputLabel)}${opt(ctx)}</legend>
        ${Object.entries(R.inputs).map(([k, v]) => `<label class="chip"><input type="radio" name="input" value="${k}"><span>${esc(v)}</span></label>`).join('')}
      </fieldset>
      <label for="rq-email">${esc(R.email)}</label>
      <input id="rq-email" name="email" type="email" maxlength="254" autocomplete="email" inputmode="email" required aria-describedby="rq-email-err">
      <p class="field-err" id="rq-email-err" hidden></p>
      <label for="rq-name">${esc(R.name)}${opt(ctx)}</label>
      <input id="rq-name" name="name" type="text" maxlength="100" autocomplete="name">
      <label for="rq-message">${esc(R.message)}${opt(ctx)}</label>
      <textarea id="rq-message" name="message" rows="4" maxlength="1000" placeholder="${esc(R.messagePh)}"></textarea>
      <label class="tick"><input type="checkbox" id="rq-consent" name="consent" required aria-describedby="rq-consent-err"><span>${F.fmt(R.consent)}</span></label>
      <p class="field-err" id="rq-consent-err" hidden></p>
      <div class="hp" aria-hidden="true"><label>Website <input name="website" tabindex="-1" autocomplete="off"></label></div>
      <button type="submit" class="btn btn-hot btn-big" id="rq-send">${esc(R.send)}</button>
      <p class="form-status" id="rq-status" role="status" aria-live="polite"></p>
    </form>
  </div>
</section>

<section class="faq" id="faq" aria-labelledby="faq-title">
  <h2 id="faq-title">${esc(c.faq.title)}</h2>
  <div class="faq-list">${c.faq.items.map((q) => `<details><summary>${esc(q.q)}</summary><p>${F.fmt(q.a)}</p></details>`).join('')}</div>
</section>

<section class="people band" id="people" aria-labelledby="people-title">
  <div class="people-grid">
    <picture class="people-photo"><source type="image/webp" srcset="/img/andrii-shramko-320.webp"><img src="/img/andrii-shramko-320.jpg" width="320" height="320" loading="lazy" alt="${esc(H.photoAlt)}"></picture>
    <div>
      <p class="kicker">${esc(c.people.kicker)}</p>
      <h2 id="people-title">${esc(c.people.title)}</h2>
      ${c.people.body.map((p) => `<p>${F.fmt(p)}</p>`).join('')}
      <p class="phrase">${esc(c.people.phrase)}</p>
      <p class="contacts">${a(links.calendar, esc(c.people.call), ' class="btn btn-hot"')} ${a(links.linkedin, esc(c.people.linkedin), ' class="btn"')} ${a('mailto:' + links.email, esc(links.email), ' class="btn"')} ${a(links.github, esc(c.people.github), ' class="btn" data-track="repo_click" data-where="people"')}</p>
      <p class="small">${F.fmt(c.people.related)}</p>
    </div>
  </div>
</section>`;
    return shell(ctx, 'home', main, jsonLd(ctx));
}

function jsonLd(ctx) {
    const { c, lang, links, site, F } = ctx;
    const graph = [
        { '@type': 'WebSite', '@id': `${site}/#site`, name: c.meta.siteName, url: `${site}/${lang}/`, inLanguage: lang, description: c.hero.sub, author: { '@id': AUTHOR } },
        { '@type': 'Person', '@id': AUTHOR, name: 'Andrii Shramko', url: links.linkedin, image: `${site}/img/andrii-shramko-320.jpg`, sameAs: [links.linkedin, links.github], email: `mailto:${links.email}` },
        { '@type': 'SoftwareSourceCode', '@id': `${site}/#code`, name: c.meta.siteName, codeRepository: links.repo, url: `${site}/${lang}/`, license: 'https://opensource.org/licenses/MIT', programmingLanguage: 'Python', description: c.hero.sub, creativeWorkStatus: c.hero.status, author: { '@id': AUTHOR } },
        { '@type': 'FAQPage', inLanguage: lang, mainEntity: c.faq.items.map((q) => ({ '@type': 'Question', name: F.plain(q.q), acceptedAnswer: { '@type': 'Answer', text: F.plain(q.a) } })) }
    ];
    return `<script type="application/ld+json">${JSON.stringify({ '@context': 'https://schema.org', '@graph': graph }).replace(/</g, '\\u003c')}</script>`;
}

export function privacyPage(ctx) {
    const { c, lang } = ctx;
    const P = c.privacy;
    const main = `<div class="doc"><p class="kicker"><a href="/${lang}/">← ${esc(P.back)}</a></p><h1>${esc(P.title)}</h1><p class="lead">${esc(P.lead)}</p>
${P.sections.map((s) => `<section class="doc-sec"><h2>${esc(s.t)}</h2><p>${esc(s.p)}</p></section>`).join('')}<p class="small">${esc(P.updated)}</p></div>`;
    return shell(ctx, 'privacy', main);
}

/** The page the letter leads to: the token stays behind the # and goes to our server only when a button is pressed. */
export function accessPage(ctx) {
    const { c, lang } = ctx;
    const A = c.access;
    const main = `<div class="doc" id="access"><p class="kicker"><a href="/${lang}/">← ${esc(c.privacy.back)}</a></p><h1>${esc(A.title)}</h1>
<p class="lead" id="ac-none">${esc(A.noLink)}</p>
<div id="ac-confirm" hidden><p class="lead">${esc(A.confirmText)}</p><p class="row-btns"><button type="button" class="btn btn-hot btn-big" data-do="confirm">${esc(A.confirm)}</button></p></div>
<div id="ac-leave" hidden><p class="lead">${esc(A.leaveText)}</p><p class="row-btns"><button type="button" class="btn btn-big" data-do="stop">${esc(A.stop)}</button> <button type="button" class="btn btn-big" data-do="erase">${esc(A.erase)}</button></p></div>
<p class="form-status" id="ac-status" role="status" aria-live="polite" tabindex="-1" data-confirmed="${esc(A.confirmed)}" data-stopped="${esc(A.stopped)}" data-erased="${esc(A.erased)}" data-wrong="${esc(A.wrong)}" data-fail="${esc(A.fail)}"></p>
<p id="ac-next" hidden><a class="btn btn-hot" href="/${lang}/#connect">${esc(A.connect)}</a></p></div>`;
    return shell(ctx, 'access', main);
}

export function notFoundPage(ctx) {
    const { c } = ctx;
    const main = `<div class="doc nf"><h1>${esc(c.notFound.title)}</h1><p class="lead">${esc(c.notFound.text)}</p><p><a class="btn btn-hot" href="/en/">${esc(c.notFound.home)}</a></p><p class="small">${ctx.langs.map((l) => `<a href="/${l.code}/" hreflang="${l.code}">${l.code.toUpperCase()}</a>`).join(' · ')}</p></div>`;
    return shell(ctx, 'notFound', main).replace('data-page="notFound"', 'data-page="404"');
}

// The comparison of the three scenes: the page explains, the button opens the viewer (web/deploy/scenes.sh puts it
// on the hub). The viewer is a page of its own: the site forbids frames, and nothing heavy loads before the click.
export function comparePage(ctx) {
    const { c, lang, scenesMb } = ctx;
    const P = c.compare;
    const size = P.size.replace('{full}', scenesMb.full).replace('{phone}', scenesMb.phone);
    const main = `<div class="doc"><p class="kicker"><a href="/${lang}/">← ${esc(P.back)}</a></p><h1>${esc(P.h1)}</h1><p class="lead">${esc(P.lead)}</p>
<p class="row-btns"><a class="btn btn-hot btn-big" href="/scenes/compare/index.html?lang=${lang}" data-track="cta_click" data-where="compare-open">${esc(P.open)} →</a></p><p class="small">${esc(size)}</p>
<img class="compare-shot" src="/img/compare/poster-1600.webp" srcset="/img/compare/poster-900.webp 900w, /img/compare/poster-1600.webp 1600w" sizes="(max-width: 860px) 94vw, 780px" width="1600" height="600" alt="${esc(P.posterAlt)}">
<section class="doc-sec"><h2>${esc(P.windowsTitle)}</h2><ol class="next">${P.windows.map((w) => `<li><strong>${esc(w.t)}.</strong> ${esc(w.p)}</li>`).join('')}</ol></section>
<section class="doc-sec"><h2>${esc(P.newTitle)}</h2><ol class="next">${P.new.map((x) => `<li>${esc(x)}</li>`).join('')}</ol><p>${esc(P.newUse)} ${a(ctx.links.repo + '/tree/main/scripts/scene', esc(P.newBtn), ' data-track="repo_click" data-where="compare-steps"')}</p></section>
<section class="doc-sec"><h2>${esc(P.honestTitle)}</h2><p>${esc(P.better)}</p><p>${esc(P.worse)}</p></section>
<section class="doc-sec"><h2>${esc(P.howTitle)}</h2>${P.how.map((p) => `<p>${esc(p)}</p>`).join('')}</section>
<section class="doc-sec"><h2>${esc(P.tryTitle)}</h2><p>${esc(P.tryText)}</p><p>${esc(P.giveText)}</p><p class="row-btns"><a class="btn btn-hot" href="/${lang}/#connect" data-track="cta_click" data-where="compare-try">${esc(P.tryBtn)}</a> ${a(ctx.links.contributing, esc(P.giveBtn), ' class="btn" data-track="repo_click" data-where="compare-give"')}</p></section>
<p class="small">${esc(P.credit)}</p></div>`;
    return shell(ctx, 'compare', main);
}

// ---------------------------------------------------------------- markdown mirror

export function homeMd(ctx) {
    const { c, F, links, lang, site, agentPrompt, guidePrompt } = ctx;
    const tbl = (cols, rows) => [`| ${cols.map((x) => x || ' ').join(' | ')} |`, `|${cols.map(() => '---').join('|')}|`, ...rows.map((r) => `| ${r.join(' | ').replace(/\u00ad/g, '')} |`)].join('\n');
    const H = c.hero, W = c.how, X = c.different, Y = c.ways, D = c.detail, T = c.tools, S = c.story, L = c.learnt, B = c.build, Z = c.status;
    const out = [`# ${H.title.join(' ')}`, '', H.sub, '', F.md(H.agents), '', `Status: ${H.status}`, '', `Code (MIT): ${links.repo} · ${H.cta}: ${site}/${lang}/#request`, '', F.md(H.proof), ''];
    const N = c.connect, w = connectWays(ctx);
    const P = c.compare;
    if (links.city) out.push(`## ${c.city.title}`, '', c.city.text, '', `![${c.city.alt}](${site}${CITY.big})`, '', `${c.city.open}: ${links.city}`, '', c.city.heavy, '', c.city.credit, '');
    out.push(`## ${P.h1}`, '', P.lead, '', ...P.windows.map((w) => `- **${w.t}:** ${w.p}`), '', `${P.link}: ${site}/${lang}/compare/`, '', P.credit, '');
    out.push(`## ${N.title}`, '', N.intro, '', `- **${N.claude.t}:** ${w.claude}`, `- **VS Code:** ${w.vscode}`, `- **Cursor:** ${w.cursor}`, '');
    const lines = (ids) => { for (const id of ids) out.push(`**${N[id].t}.** ${N[id].d}`, '', '```text', w[id], '```', ''); };
    lines(['code', 'codex', 'address']);
    out.push(`### ${N.more}`, '', N.moreIntro, '');
    lines(['codePlugin', 'codexPlugin', 'skills']);
    out.push(`**${H.promptTitle}.**`, '', '```text', guidePrompt, '```', '', N.note, '', N.tested, '');
    out.push(`## ${W.title}`, '');
    W.steps.forEach((s, i) => out.push(`${i + 1}. **${s.t}.** ${s.d}`));
    out.push('', `## ${T.title}`, '', T.intro, '');
    T.items.forEach((x, i) => out.push(`${i + 1}. **${x.t}.** ${x.d} ${T.labels.say}: *${x.say}* ${T.labels.why}: ${x.why}`));
    out.push('', F.md(T.money), '', `- ${T.programs}: ${links.programs}`, `- ${T.skill}: ${links.sceneSkill}`, '', `![${T.planAlt}](${site}/img/scene/all-start.webp)`, '', T.planCaption, '');
    out.push(`## ${Z.title}`, '', Z.intro, '');
    for (const x of Z.columns) out.push(`### ${x.t}`, '', ...x.items.map((t) => `- ${F.md(t)}`), '');
    out.push(`### ${Z.goalTitle}`, '', Z.goal, '', `### ${Z.planTitle}`, '', ...Z.plan.map((s, i) => `${i + 1}. **${s.t}.** ${s.d}`), '', Z.planNote, '', `${Z.planLink}: ${links.nextWork}`, '');
    out.push(`### ${Z.caption}`, '', tbl(Z.cols, Z.rows), '', Z.note, '', `${Z.link}: ${links.statusFile}`, '');
    out.push(`## ${B.title}`, '', B.lead, '', ...B.loop.map((s, i) => `${i + 1}. **${s.t}.** ${s.d}`), '', `${B.start}: ${links.startHere}`, `${B.tasks}: ${links.wanted}`, '', `### ${B.agentTitle}`, '', B.agentText, '', '```text', agentPrompt, '```', '', `### ${B.proTitle}`, '', B.proText, '', `- ${links.architecture}`, `- ${links.decisions}`, `- ${links.contributing}`, '', `### ${B.forAgents}`, '', `- ${links.agentSetup}`, `- ${links.agents}`, `- ${links.repoLlms}`, '', tbl(B.levelsCols, B.levels), '', B.credit, '');
    out.push(`## ${X.title}`, '', X.intro, '', tbl(X.cols, X.rows), '', F.md(X.note), '');
    out.push(`## ${Y.title}`, '', Y.intro, '');
    Y.items.forEach((w, i) => out.push(`### ${i + 1}. ${w.t}`, '', w.d, '', `- **${Y.labels.need}:** ${w.need}`, `- **${Y.labels.tested}:** ${w.tested}`, `- ${F.md(w.links)}`, ''));
    out.push(Y.note, '');
    out.push(`## ${c.risks.title}`, '', ...c.risks.items.map((r) => `- ${F.md(r)}`), '', `- ${links.warnings}`, `- ${links.security}`, '');
    const M = S.made, say = (x) => madeText(ctx, x);
    out.push(`## ${S.title}`, '', S.lead, '', `- 1 ${M.photo}`, `- 11 ${M.walk}`, `- ${say('{views}')} ${say(M.views)}; ${say(M.gold)}`, `- ${say(M.splats)}, ${M.trained}`, '', `### ${S.forest.title}`, '', S.forest.room, S.forest.wood, '', S.forest.text, '');
    out.push(`**${S.worlds.one}.** ${say(S.worlds.oneText)}`, '', `**${S.worlds.many}.** ${S.worlds.manyText}`, '', `### ${S.stepsTitle}`, '', F.md(S.intro), '');
    S.steps.forEach((s, i) => out.push(`### ${i}. ${s.t}`, '', `![${s.alt}](${site}/img/scene/step-${i}.webp)`, '', stepFacts(ctx, i).join(' · '), '', `- **${S.labels.why}:** ${s.why}`, `- **${S.labels.got}:** ${s.got}`, ''));
    out.push(`![${S.all.alt}](${site}/img/scene/all-top.webp)`, '', S.all.caption, '', `### ${S.judge.title}`, '', ...S.judge.items.map((x) => `- **${x.t}.** ${x.d}`), '');
    out.push(`${S.table.caption}:`, '', tbl(S.table.cols, S.table.rows), '', S.tableNote, '', `### ${S.pick.title}`, '', ...S.pick.body.flatMap((p) => [p, '']));
    out.push(`### ${S.rules.title}`, '', ...S.rules.items.map((x, i) => `${i + 1}. ${x}`), '', `${S.more}: ${links.sceneStory}`, '');
    out.push(`## ${L.title}`, '', L.intro, '', `${L.table.caption}:`, '', tbl(L.table.cols, batchRows(ctx)), '', L.tableNote, '', `${L.chart.alt} ${L.chart.caption.split('. ').slice(-2).join('. ')}`, '');
    for (const it of L.items) out.push(`### ${it.t}${it.tag ? ` (${it.tag})` : ''}`, '', `- **${L.labels.problem}:** ${it.problem}`, `- **${L.labels.tried}:** ${it.tried}`, `- **${L.labels.result}:** ${it.result}`, '');
    out.push(L.rights, '', `- ${L.journal}: ${links.journal}`, `- ${L.open}: ${links.journalOpen}`, '');
    out.push(`## ${D.title}`, '', D.intro, '', ...D.limit.body.flatMap((p) => [F.md(p), '']));
    out.push(`### ${D.examples}`, '');
    for (const it of D.items) out.push(`#### ${it.name}`, '', it.text, '', `- ${it.numbers}`, `- preset: \`${it.preset}\``, '');
    out.push(D.more, `${D.presetsLink}: ${links.presets}`, '', `> ${D.note}`, '');
    out.push(`## ${c.who.title}`, '', c.who.intro, '');
    for (const w of c.who.items) out.push(`- **${w.t}.** ${w.d}`);
    out.push('', `## ${c.request.title}`, '', c.request.intro, '', `${site}/${lang}/#request`, '');
    c.request.next.forEach((n, i) => out.push(`${i + 1}. ${n}`));
    out.push('');
    out.push(`## ${c.faq.title}`, '');
    for (const q of c.faq.items) out.push(`### ${q.q}`, '', F.md(q.a), '');
    out.push(`## ${c.people.title}`, '', ...c.people.body.flatMap((p) => [F.md(p), '']), c.people.phrase, '', `${c.people.call}: ${links.calendar} · LinkedIn: ${links.linkedin} · ${links.email} · GitHub: ${links.github}`, '', F.md(c.people.related), '');
    out.push('---', '', `${c.footer.licence} ${c.footer.notAffiliated} ${c.footer.privacy}: ${site}/${lang}/privacy/`, '');
    return out.join('\n');
}
