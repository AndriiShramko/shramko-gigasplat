// node --test: the block about the sunken city. Without an address it is nowhere; with one it is whole in every language.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { CITY, citySection, homeMd, homePage, makeFmt } from '../templates/pages.mjs';

const load = (name) => JSON.parse(readFileSync(new URL(`../content/${name}.json`, import.meta.url), 'utf8'));
const links = load('links');
const LANGS = ['en', 'es', 'pl', 'ru'];
const SCENE = 'https://superspl.at/scene/00000000';   // made up: the real one stands only in content/links.json
const { steps: scene, made } = load('scene');

/** What the build gives to a page, with the address of the scene set to `city`. */
const ctx = (lang, city) => {
    const own = { ...links, city };
    const c = load(lang);
    c.status.kinds = load('en').status.kinds;       // the one list that is not translated (tools/parity.mjs, SHARED)
    return { c, lang, langs: LANGS.map((code) => ({ code, translated: true })), links: own, site: links.site, assets: { css: '', js: '', art: '', preload: () => [] }, translated: true, F: makeFmt(own, lang), agentPrompt: '', guidePrompt: '', batches: load('batches').rows, scene, made };
};

test('the address of the scene is empty or a page of superspl.at', () => {
    assert.equal(typeof links.city, 'string');
    assert.match(links.city, /^$|^https:\/\/superspl\.at\/\S+$/);
});

for (const lang of LANGS) {
    test(`${lang}: no address, no trace of the block`, () => {
        for (const page of [homePage(ctx(lang, '')), homeMd(ctx(lang, ''))]) {
            assert.ok(page.length > 10000);
            for (const word of ['id="city"', '/scenes/city/', load(lang).city.title, load(lang).city.credit]) assert.ok(!page.includes(word), word);
        }
    });

    test(`${lang}: with an address the block stands before the forest and is whole`, () => {
        const page = homePage(ctx(lang, SCENE)), block = citySection(ctx(lang, SCENE)), words = load(lang).city;
        assert.ok(page.includes(block));
        assert.ok(page.indexOf('id="city"') < page.indexOf('id="compare"'));
        const ways = [...block.matchAll(/<a [^>]*>/g)].map((m) => m[0]);
        const out = ways.filter((x) => x.includes(`href="${SCENE}"`));
        assert.deepEqual([ways.length, out.length], [3, 2]);                     // the picture, the button, and the way to #connect
        for (const x of out) assert.ok(x.includes('target="_blank"') && x.includes('rel="noopener"'), x);
        assert.ok(ways.some((x) => x.includes('href="#connect"')) && page.includes('id="connect"'));
        for (const k of ['text', 'alt', 'open', 'heavy', 'credit']) assert.ok(block.includes(words[k]), k);
        assert.ok(block.indexOf(words.heavy) < block.indexOf(words.open));       // the warning is read before the button
        assert.ok(words.credit.includes('World Labs Atlas'));
        assert.doesNotMatch(block, /<(iframe|script|video|canvas)/);             // the scene itself is not in the page
        const md = homeMd(ctx(lang, SCENE));
        for (const x of [SCENE, words.credit, words.heavy]) assert.ok(md.includes(x), x);
    });
}

test('the names of the pictures carry a hash, so nginx keeps them and a new picture gets a new name', () => {
    for (const x of Object.values(CITY)) assert.match(x, /^\/scenes\/city\/poster-\d+\.[0-9a-f]{10}\.webp$/);
});
