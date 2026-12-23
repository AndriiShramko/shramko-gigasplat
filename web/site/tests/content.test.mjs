// node --test: the content of the four languages and the batch numbers agree.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { SHARED, diffContent, diffNumbers, numbers } from '../tools/parity.mjs';

const load = (name) => JSON.parse(readFileSync(new URL(`../content/${name}.json`, import.meta.url), 'utf8'));
const en = load('en');
const OTHERS = ['es', 'pl', 'ru'];
const FACTS = ['hero', 'problem', 'how', 'status', 'story', 'learnt', 'why', 'risks', 'faq'];
const { rows } = load('batches');

for (const lang of OTHERS) {
    test(`${lang}: same keys, lists and placeholders as English`, () => {
        assert.deepEqual(diffContent(en, load(lang)), []);
    });
    test(`${lang}: same numbers as English`, () => {
        assert.deepEqual(diffNumbers(en, load(lang), FACTS), []);
    });
    test(`${lang}: negative control, every key of the new section is missed when it is gone`, () => {
        const leaves = [];
        const walk = (node, keys) => { for (const k of Object.keys(node)) { const v = node[k]; if (v && typeof v === 'object') walk(v, [...keys, k]); if (!Array.isArray(node)) leaves.push([...keys, k]); } };
        walk(en.learnt, ['learnt']);
        assert.ok(leaves.length > 30);
        for (const keys of leaves) {
            const c = load(lang);
            const node = keys.slice(0, -1).reduce((o, k) => o[k], c);
            delete node[keys.at(-1)];
            const found = diffContent(en, c);
            assert.equal(found.length, 1, keys.join('.'));
            assert.match(found[0], /^missing: learnt\./);
        }
    });
}

test('negative control: a wrong number in a translation is found', () => {
    const c = load('pl');
    c.learnt.items[5].result = c.learnt.items[5].result.replace('320', '302');
    assert.equal(diffNumbers(en, c, FACTS).length, 1);
    assert.deepEqual(numbers('about 1,390 of 0.2'), numbers('около 1\u00a0390 из 0,2'));
});

test('every status row has a kind, in every language', () => {
    assert.ok(SHARED.includes('status.kinds'));
    for (const c of [en, ...OTHERS.map(load)]) assert.equal(c.status.rows.length, en.status.kinds.length);
});

test('batch numbers add up and follow the rate card', () => {
    const batches = rows.filter((r) => r.views);
    const sum = (k, list = batches) => list.reduce((a, r) => a + r[k], 0);
    assert.deepEqual([sum('views'), sum('accepted'), sum('failed'), sum('credits', rows)], [77, 61, 16, 1390]);
    for (const r of batches) {
        assert.equal(r.accepted + r.failed, r.views, r.id);
        assert.equal(r.credits, 50 + 10 * (r.views - 1), r.id); // first view with depth 50, each further one 10
    }
    for (const c of [en, ...OTHERS.map(load)]) {
        assert.equal(c.learnt.chart.bars.length, batches.length);
        for (const r of rows) assert.ok(c.learnt.table[r.id], r.id);
        const alt = numbers(c.learnt.chart.alt).join(' ');
        assert.equal(alt, numbers(batches.map((r, i) => `${i + 1}: ${r.failed} / ${r.views}`).join('; ') + '; 1 / 3').join(' '));
    }
});

test('the test scene: nine requests add up, follow the rate card and have a text in every language', () => {
    const { steps } = load('scene');
    const nine = steps.slice(1);
    const sum = (k) => nine.reduce((a, s) => a + s[k], 0);
    assert.deepEqual([nine.length, sum('views'), sum('trusted'), sum('credits')], [9, 656, 460, 6920]);
    for (const s of nine) assert.equal(s.credits, 40 + 10 * s.views, `step ${s.id}`); // first view with depth 50, each further one 10
    for (const c of [en, ...OTHERS.map(load)]) assert.equal(c.story.steps.length, steps.length);
});
