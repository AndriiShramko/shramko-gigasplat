// node --test: the articles are whole in the four languages, and what is missing or broken is found.
import assert from 'node:assert/strict';
import { cpSync, existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { articleFaults, brokenLinks, loadArticles, picturesOf, shareOf, toForest, webpSize } from '../tools/articles.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const LANGS = ['en', 'es', 'pl', 'ru'];
const links = JSON.parse(readFileSync(join(ROOT, 'content/links.json'), 'utf8'));
const articles = loadArticles(ROOT, LANGS, links);
const [first] = articles;
const copy = (o) => JSON.parse(JSON.stringify(o));

test('every article is whole in every language and has its share pictures', () => {
    assert.ok(articles.length >= 1);
    for (const a of articles) for (const l of LANGS) {
        assert.deepEqual(articleFaults(a.by.en, a.by[l], l, links, (p) => existsSync(join(ROOT, 'public', p))), []);
        const jpg = readFileSync(join(ROOT, 'public', shareOf(a.id, l)));
        assert.equal(jpg.readUInt16BE(0), 0xffd8, shareOf(a.id, l));
    }
});

test('a text that sends people to the forest gets the credit line, and the line is there in every language', () => {
    assert.equal(toForest('[a walk](/en/compare/) and more'), true);
    for (const s of ['a walk', '[Connect](/en/#connect)', 'compare/']) assert.equal(toForest(s), false, s);
    for (const l of LANGS) assert.ok([...first.by[l].body.filter((b) => typeof b === 'string'), ...picturesOf(first.by[l]).map((p) => p.caption)].some(toForest), l);
    for (const l of LANGS) assert.match(JSON.parse(readFileSync(join(ROOT, `content/${l}.json`), 'utf8')).articles.credit, /World Labs Atlas\. .+\. .*World Labs/);
    assert.deepEqual(webpSize(readFileSync(join(ROOT, 'public/img/scene/step-10.webp'))), [960, 600]);
});

// one change, one fault
const BREAK = {
    'a lost paragraph': [(t) => t.body.pop(), /body: \d+ entries/],
    'a paragraph left in English': [(t) => { t.body[1] = first.by.en.body[1]; }, /still in English/],
    'a wrong number': [(t) => { const i = t.body.findIndex((b) => /792/.test(b)); t.body[i] = t.body[i].replace('792', '729'); }, /body\.\d+: .*729/],
    'an unknown address': [(t) => { const i = t.body.findIndex((b) => /@issues/.test(b)); t.body[i] = t.body[i].replace('@issues', '@isues'); }, /@isues is not in/],
    'a page of another language': [(t) => { const i = t.body.findIndex((b) => /\/pl\/compare/.test(b)); t.body[i] = t.body[i].replace('/pl/', '/en/'); }, /no page of this language/],
    'an outside address in the text': [(t) => { t.body[1] += ' [x](https://example.com/)'; }, /outside addresses go into/],
    'a lost picture': [(t) => { t.cover.picture = '/img/articles/nothing.webp'; }, /nothing\.webp/],
    'a picture of the generated world': [(t) => { t.cover.picture = '/img/compare/poster-1600.webp'; }, /never the generated world/],
    'a long answer': [(t) => { t.answer += ' słowo'.repeat(30); }, /it takes 40 to 60/],
    'an older date than the English text': [(t) => { t.updated = '2026-12-30'; }, /^updated: /]
};
for (const [name, [spoil, want]] of Object.entries(BREAK)) {
    test(`negative control: ${name} is found`, () => {
        const pl = copy(first.by.pl);
        spoil(pl);
        const found = articleFaults(first.by.en, pl, 'pl', links, (p) => !p.includes('nothing'));
        assert.ok(found.length >= 1 && found.some((x) => want.test(x)), JSON.stringify(found));
    });
}

test('negative control: an article without one language stops the build', () => {
    const tmp = mkdtempSync(join(tmpdir(), 'articles-'));
    try {
        cpSync(join(ROOT, 'content/articles'), join(tmp, 'content/articles'), { recursive: true });
        cpSync(join(ROOT, 'public/img'), join(tmp, 'public/img'), { recursive: true });
        assert.equal(loadArticles(tmp, LANGS, links).length, articles.length);
        rmSync(join(tmp, 'content/articles', first.id, 'es.json'));
        assert.throws(() => loadArticles(tmp, LANGS, links), /es\.json is missing/);
    } finally { rmSync(tmp, { recursive: true, force: true }); }
});

test('a link to a page or a place that is not there is found', () => {
    const site = { '/en/index.html': '<h2 id="connect">', '/img/a.webp': '' };
    const page = (p) => site[p] ?? null;
    assert.deepEqual(brokenLinks('<p id="x"><a href="/en/#connect"><a href="/en/"><img src="/img/a.webp"><a href="#x"><a href="https://example.com/">', page), []);
    assert.deepEqual(brokenLinks('<a href="/en/#conect"><a href="/fr/"><img src="/img/b.webp"><a href="#y"><a href="">', page), ['/en/#conect', '/fr/', '/img/b.webp', '#y', '(empty)']);
});

test('the note beside the articles names every field of the file', () => {
    const note = readFileSync(join(ROOT, 'content/articles/README.md'), 'utf8');
    for (const k of Object.keys(first.by.en)) assert.ok(note.includes(`\`${k}\``), k);
    assert.ok(readdirSync(join(ROOT, 'content/articles')).includes('README.md'));
});
