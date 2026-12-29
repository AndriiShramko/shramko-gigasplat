// The section with the articles and the page of one article. The text comes from content/articles/<article>/<lang>.json,
// the words around it from content/<lang>.json, key "articles". Blocks of a text: content/articles/README.md.
import { AUTHOR, esc, shell } from './pages.mjs';
import { SECTION, picturesOf, shareOf, toForest, words } from '../tools/articles.mjs';

const at = (lang, art) => `${SECTION[lang]}/${art ? `${art.by[lang].slug}/` : ''}`;
const date = (iso, lang) => new Date(`${iso}T12:00:00Z`).toLocaleDateString(lang === 'en' ? 'en-GB' : lang, { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
const time = (iso, lang) => `<time datetime="${iso}">${esc(date(iso, lang))}</time>`;
const ld = (graph) => `<script type="application/ld+json">${JSON.stringify({ '@context': 'https://schema.org', '@graph': graph }).replace(/</g, '\\u003c')}</script>`;

const person = ({ site, links, lang, c }) => ({
    '@type': 'Person', '@id': AUTHOR, name: 'Andrii Shramko', alternateName: ['Андрей Шрамко', 'Андрій Шрамко'], url: links.author.replace('{lang}', lang),
    image: `${site}/img/andrii-shramko-320.jpg`, description: c.articles.about, sameAs: [links.linkedin, links.github, links.huggingface]
});
const crumbs = (list) => ({ '@type': 'BreadcrumbList', itemListElement: list.map(([name, item], i) => ({ '@type': 'ListItem', position: i + 1, name, item })) });

/** A picture that opens in its full size. `size(path)` gives [width, height], `small(path)` the smaller copy or null. */
function shot(ctx, p, first = false) {
    const { c: { articles: A }, F } = ctx, [w, h] = ctx.size(p.picture), small = ctx.small(p.picture);
    const set = small ? ` srcset="${small} ${ctx.size(small)[0]}w, ${p.picture} ${w}w" sizes="(max-width: 860px) 94vw, 780px"` : '';
    return `<figure class="art-shot"><a class="shot" href="${p.picture}" target="_blank" rel="noopener" aria-label="${esc(A.zoom)}: ${esc(F.plain(p.caption))}"><img src="${small ?? p.picture}"${set} width="${w}" height="${h}" alt="${esc(p.alt)}"${first ? ' fetchpriority="high"' : ' loading="lazy" decoding="async"'}></a><figcaption>${F.fmt(p.caption)}${toForest(p.caption) ? ` <span class="credit">${esc(A.credit)}</span>` : ''}</figcaption></figure>`;
}

const byline = (ctx, t) => {
    const { c, lang, F } = ctx, A = c.articles;
    return `<p class="art-by"><img src="/img/andrii-shramko-160.webp" width="48" height="48" alt=""><span>${esc(A.by)} <a href="${esc(F.url('@author'))}" target="_blank" rel="noopener author">Andrii Shramko</a><br><span class="small">${esc(A.published)} ${time(t.published, lang)} · ${esc(A.updated)} ${time(t.updated, lang)}</span></span></p>`;
};

export function articlesPage(ctx, articles) {
    const { c, lang, langs, site } = ctx, A = c.articles;
    const list = articles.map((a) => {
        const t = a.by[lang], url = `/${lang}/${at(lang, a)}`, img = ctx.small(t.cover.picture) ?? t.cover.picture, [w, h] = ctx.size(img);
        return `<li class="art-card"><a class="shot" href="${url}" tabindex="-1" aria-hidden="true"><img src="${img}" width="${w}" height="${h}" alt="" loading="lazy" decoding="async"></a>
  <h2><a href="${url}">${esc(t.title)}</a></h2><p class="small">${esc(A.published)} ${time(t.published, lang)} · Andrii Shramko</p><p>${esc(t.description)}</p><p><a class="text-link" href="${url}">${esc(A.read)} →</a></p></li>`;
    });
    const main = `<div class="doc"><p class="kicker"><a href="/${lang}/">← ${esc(c.nav.home)}</a></p><h1>${esc(A.h1)}</h1><p class="lead">${esc(A.lead)}</p>
<ul class="art-list">${list.join('\n')}</ul></div>`;
    const url = `${site}/${lang}/${at(lang)}`;
    const graph = [
        { '@type': 'Blog', '@id': `${url}#blog`, name: c.meta.articlesTitle, description: c.meta.articlesDescription, url, inLanguage: lang, author: { '@id': AUTHOR },
            blogPost: articles.map((a) => ({ '@type': 'BlogPosting', '@id': `${url}${a.by[lang].slug}/#article`, headline: a.by[lang].title, url: `${url}${a.by[lang].slug}/`, datePublished: a.by[lang].published, dateModified: a.by[lang].updated, author: { '@id': AUTHOR } })) },
        person(ctx),
        crumbs([[c.meta.siteName, `${site}/${lang}/`], [A.h1, url]])
    ];
    const paths = Object.fromEntries(langs.map((l) => [l.code, at(l.code)]));
    return shell({ ...ctx, at: { paths, title: c.meta.articlesTitle, description: c.meta.articlesDescription } }, 'articles', main, ld(graph));
}

export function articlePage(ctx, a) {
    const { c, lang, langs, site, links, F } = ctx, A = c.articles, t = a.by[lang];
    let prompts = 0;
    const block = (b) => {
        if (typeof b === 'string') return b.startsWith('## ') ? `<h2>${esc(b.slice(3))}</h2>` : `<p>${F.fmt(b)}</p>${toForest(b) ? `<p class="credit">${esc(A.credit)}</p>` : ''}`;
        if (b.picture) return shot(ctx, b);
        if (b.steps) return `<ol class="next">${b.steps.map((x) => `<li>${F.fmt(x)}</li>`).join('')}</ol>`;
        if (b.list) return `<ul class="art-ul">${b.list.map((x) => `<li>${F.fmt(x)}</li>`).join('')}</ul>`;
        if (b.prompt) {
            const id = `say-${++prompts}`;
            return `<div class="copy-zone"><pre class="prompt" id="${id}" tabindex="0">${esc(b.prompt)}</pre><p class="row-btns"><button type="button" class="btn btn-hot" data-copy="${id}" data-where="article" data-next="${esc(A.copied)}">${esc(A.copy)}</button></p><p class="copy-status" role="status" aria-live="polite"></p></div>`;
        }
        throw new Error(`${a.id}/${lang}.json: unknown block ${Object.keys(b)}`);
    };
    const out = (href, text) => `<a class="btn" href="${esc(href)}" target="_blank" rel="noopener">${esc(text)}</a>`;
    const main = `<article class="doc article"><p class="kicker"><a href="/${lang}/${at(lang)}">← ${esc(A.back)}</a></p><h1>${esc(t.title)}</h1>
${byline(ctx, t)}
<p class="lead">${F.fmt(t.answer)}</p>
${shot(ctx, t.cover, true)}
${t.body.map(block).join('\n')}
<section class="doc-sec faq" id="questions"><h2>${esc(A.faqTitle)}</h2><div class="faq-list">${t.faq.map((q) => `<details><summary>${esc(q.q)}</summary><p>${F.fmt(q.a)}</p></details>`).join('')}</div></section>
<section class="doc-sec"><h2>${esc(A.aboutTitle)}</h2><p>${esc(A.about)}</p></section>
<section class="doc-sec"><h2>${esc(A.contactTitle)}</h2><p>${esc(A.contact)}</p><p class="row-btns">${out(links.linkedin, c.people.linkedin)} ${out(links.issues, A.issue)} ${out(links.calendar, c.people.call)}</p></section>
<p class="small"><a href="/${lang}/${at(lang, a)}index.md">${esc(A.plain)}</a></p></article>`;
    const section = `${site}/${lang}/${at(lang)}`, url = `${site}/${lang}/${at(lang, a)}`, share = shareOf(a.id, lang);
    const graph = [
        { '@type': 'BlogPosting', '@id': `${url}#article`, mainEntityOfPage: url, url, headline: t.title, name: t.metaTitle, description: t.description, abstract: F.plain(t.answer),
            image: [site + share, ...picturesOf(t).map((p) => site + p.picture)], datePublished: t.published, dateModified: t.updated, inLanguage: lang, author: { '@id': AUTHOR }, publisher: { '@id': AUTHOR },
            wordCount: words([t.answer, ...t.body.flatMap((b) => (typeof b === 'string' ? b : b.steps ?? b.list ?? b.prompt ?? []))].join(' ')), isAccessibleForFree: true, isPartOf: { '@id': `${section}#blog` },
            about: { '@type': 'SoftwareSourceCode', '@id': `${site}/#code`, name: c.meta.siteName, codeRepository: links.repo } },
        person(ctx),
        crumbs([[c.meta.siteName, `${site}/${lang}/`], [A.h1, section], [t.title, url]]),
        { '@type': 'FAQPage', '@id': `${url}#faq`, inLanguage: lang, mainEntity: t.faq.map((q) => ({ '@type': 'Question', name: F.plain(q.q), acceptedAnswer: { '@type': 'Answer', text: F.plain(q.a) } })) }
    ];
    const paths = Object.fromEntries(langs.map((l) => [l.code, at(l.code, a)]));
    return shell({ ...ctx, at: { paths, title: `${t.metaTitle} · Andrii Shramko`, ogTitle: t.title, description: t.description, type: 'article', image: share, imageAlt: `${t.share.join(' ')}. ${t.cover.alt}`, published: t.published, updated: t.updated } }, 'article', main, ld(graph));
}

export function articlesMd(ctx, articles) {
    const { c, lang, site } = ctx, A = c.articles;
    return [`# ${A.h1}`, '', A.lead, '', ...articles.map((a) => `- [${a.by[lang].title}](${site}/${lang}/${at(lang, a)}index.md) (${a.by[lang].published}): ${a.by[lang].description}`), ''].join('\n');
}

export function articleMd(ctx, a) {
    const { c, lang, site, links, F } = ctx, A = c.articles, t = a.by[lang];
    const credited = (s) => F.md(s) + (toForest(s) ? ` ${A.credit}` : '');
    const pic = (p) => [`![${p.alt}](${site}${p.picture})`, '', credited(p.caption)];
    const block = (b) => (typeof b === 'string' ? [credited(b)] : b.picture ? pic(b) : b.steps ? b.steps.map((x, i) => `${i + 1}. ${F.md(x)}`) : b.list ? b.list.map((x) => `- ${F.md(x)}`) : ['```text', b.prompt, '```']);
    return [`# ${t.title}`, '', `${A.by} Andrii Shramko, ${F.url('@author')} · ${A.published} ${t.published} · ${A.updated} ${t.updated} · ${site}/${lang}/${at(lang, a)}`, '', F.md(t.answer), '', ...pic(t.cover), '',
        ...t.body.flatMap((b) => [...block(b), '']), `## ${A.faqTitle}`, '', ...t.faq.flatMap((q) => [`### ${q.q}`, '', F.md(q.a), '']),
        `## ${A.aboutTitle}`, '', A.about, '', `## ${A.contactTitle}`, '', A.contact, '', `LinkedIn: ${links.linkedin} · GitHub: ${links.issues} · ${c.people.call}: ${links.calendar}`, ''].join('\n');
}
