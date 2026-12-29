// The articles: one folder in content/articles/ per article, one file per language in it. How to add one:
// content/articles/README.md. Everything here stops the build, so a half-translated article is never built.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { diffContent, diffNumbers } from './parity.mjs';

/** The folder of the section in the address, by language. */
export const SECTION = { en: 'articles', es: 'articles', pl: 'artykuly', ru: 'articles' };
/** Fields with the same value in every language. */
const SAME = ['published', 'updated'];
/** Our camera plans, and the pictures made for the articles. No picture of the generated world: it is shown only at /compare/. */
const PICTURE = /^\/img\/(scene|articles)\/.+\.webp$/;

/** All strings of a node with their paths. */
function strings(node, path = '') {
    if (typeof node === 'string') return [[path, node]];
    if (!node || typeof node !== 'object') return [];
    return Object.entries(node).flatMap(([k, v]) => strings(v, path ? `${path}.${k}` : k));
}
export const words = (s) => s.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;
export const picturesOf = (art) => [art.cover, ...art.body.filter((b) => b?.picture)];
/** Does a text send the reader to the forest? Then the credit line stands under it. */
export const toForest = (s) => /\]\(\/[a-z]{2}\/compare\/[^)]*\)/.test(s);
export const shareOf = (id, lang) => `/img/articles/${id}/share-${lang}.jpg`;

/** What is wrong with one language of an article, as readable strings. `links`: content/links.json, `exists`: is a file of the site there. */
export function articleFaults(en, art, lang, links, exists = () => true) {
    const shape = diffContent(en, art);
    if (shape.length) return shape;
    const out = diffNumbers(en, art, ['title', 'answer', 'cover', 'body', 'faq']);
    for (const k of SAME) if (art[k] !== en[k]) out.push(`${k}: ${en[k]} in English, ${art[k]} here`);
    for (const k of SAME) if (!/^\d{4}-\d\d-\d\d$/.test(art[k])) out.push(`${k}: write it as 2026-12-29`);
    if (art.updated < art.published) out.push('updated: before published');
    if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(art.slug)) out.push(`slug: ${art.slug} is not small letters, digits and hyphens`);
    const n = words(art.answer);
    if (n < 40 || n > 60) out.push(`answer: ${n} words, it takes 40 to 60`);
    if (art.faq.length < 4 || art.faq.length > 5) out.push(`faq: ${art.faq.length} questions, it takes 4 or 5`);
    const [a, b] = [picturesOf(en), picturesOf(art)];
    b.forEach((p, i) => {
        if (p.picture !== a[i].picture) out.push(`picture ${i}: ${a[i].picture} in English, ${p.picture} here`);
        if (!PICTURE.test(p.picture)) out.push(`picture ${p.picture}: only .webp files from /img/scene/ and /img/articles/, never the generated world`);
        else if (!exists(p.picture)) out.push(`picture ${p.picture}: no such file in public/`);
    });
    if (lang !== 'en') {
        const own = new Map(strings(en));
        for (const [path, s] of strings(art)) if (words(s) > 4 && own.get(path) === s) out.push(`${path}: still in English`);
    }
    for (const [path, s] of strings(art)) for (const [, , to] of s.matchAll(/\[([^\]]+)\]\(([^)\s]*)\)/g)) {
        if (to.startsWith('@')) { if (!links[to.slice(1)]) out.push(`${path}: ${to} is not in content/links.json`); }
        else if (!to.startsWith(`/${lang}/`)) out.push(`${path}: ${to} is no page of this language (outside addresses go into content/links.json)`);
    }
    return out;
}

/** All articles, the newest first: [{ id, by: { en: {...}, es: {...} } }]. Throws when anything is missing. */
export function loadArticles(root, langs, links) {
    const dir = join(root, 'content/articles'), exists = (p) => existsSync(join(root, 'public', p));
    const out = [], faults = [], taken = new Set();
    for (const { name: id } of readdirSync(dir, { withFileTypes: true }).filter((d) => d.isDirectory())) {
        const by = {};
        for (const lang of langs) {
            const f = join(dir, id, `${lang}.json`);
            if (!existsSync(f)) { faults.push(`${id}/${lang}.json is missing`); continue; }
            by[lang] = JSON.parse(readFileSync(f, 'utf8'));
        }
        if (langs.some((l) => !by[l])) continue;
        for (const lang of langs) {
            faults.push(...articleFaults(by.en, by[lang], lang, links, exists).map((x) => `${id}/${lang}.json: ${x}`));
            const address = `${lang}/${by[lang].slug}`;
            if (taken.has(address)) faults.push(`${id}/${lang}.json: the slug ${by[lang].slug} is taken`);
            taken.add(address);
        }
        out.push({ id, by });
    }
    if (faults.length) throw new Error(`content/articles:\n  ${faults.join('\n  ')}`);
    return out.sort((x, y) => (x.by.en.published < y.by.en.published ? 1 : x.by.en.published > y.by.en.published ? -1 : x.id < y.id ? -1 : 1));
}

/** Links of a built page that lead nowhere. `page(path)` gives the text of a file of the site, or null. */
export function brokenLinks(html, page) {
    const out = [];
    for (const [, to] of html.matchAll(/(?:href|src)="(\/[^"]*|#[^"]+|)"/g)) {
        const [path, frag] = to.split('#');
        const file = path === '' ? html : page(path.endsWith('/') ? `${path}index.html` : path);
        if (to === '' || file === null) out.push(to || '(empty)');
        else if (frag && !file.includes(`id="${frag}"`)) out.push(to);
    }
    return [...new Set(out)];
}

/** Width and height of a .webp file. */
export function webpSize(b) {
    const kind = b.toString('latin1', 12, 16);
    if (kind === 'VP8 ') return [b.readUInt16LE(26) & 0x3fff, b.readUInt16LE(28) & 0x3fff];
    if (kind === 'VP8L') { const v = b.readUInt32LE(21); return [(v & 0x3fff) + 1, ((v >> 14) & 0x3fff) + 1]; }
    if (kind === 'VP8X') return [b.readUIntLE(24, 3) + 1, b.readUIntLE(27, 3) + 1];
    throw new Error('not a .webp file');
}
