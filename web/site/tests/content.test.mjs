// node --test: the content of the four languages and the batch numbers agree.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { SHARED, diffContent, diffNumbers, numbers } from '../tools/parity.mjs';

const load = (name) => JSON.parse(readFileSync(new URL(`../content/${name}.json`, import.meta.url), 'utf8'));
const en = load('en');
const OTHERS = ['es', 'pl', 'ru'];
const FACTS = ['hero', 'how', 'different', 'ways', 'risks', 'story', 'learnt', 'detail', 'tools', 'status', 'build', 'faq'];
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
    const item = c.learnt.items.find((x) => x.result.includes('320'));
    item.result = item.result.replace('320', '302');
    assert.equal(diffNumbers(en, c, FACTS).length, 1);
    assert.deepEqual(numbers('about 1,390 of 0.2'), numbers('около 1\u00a0390 из 0,2'));
});

test('every status row has a kind, in every language', () => {
    assert.ok(SHARED.includes('status.kinds'));
    for (const c of [en, ...OTHERS.map(load)]) assert.equal(c.status.rows.length, en.status.kinds.length);
});

test('what the agent can do: every tool says what it is for, what to say and why it helps', () => {
    for (const c of [en, ...OTHERS.map(load)]) {
        assert.equal(c.tools.items.length, 9);
        for (const x of c.tools.items) for (const k of ['t', 'd', 'say', 'why']) assert.ok(x[k].length > 10, `${x.t}: ${k}`);
        assert.deepEqual([c.status.columns.length, c.status.plan.length, c.build.loop.length], [3, 5, 3]);
    }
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

test('the test scene: the requests add up, follow the rate card and have a text in every language', () => {
    const { steps, made } = load('scene');
    const ten = steps.slice(1, 11), rings = steps[11];
    const sum = (k) => ten.reduce((a, s) => a + s[k], 0);
    assert.deepEqual([ten.length, sum('views'), sum('trusted'), sum('credits')], [10, 915, 614, 9550]);
    for (const s of ten) assert.equal(s.credits, 40 + 10 * s.views, `step ${s.id}`); // first view with depth 50, each further one 10
    assert.deepEqual([rings.views, rings.trusted], [made.views, made.trusted]);        // the drawing and the list tell the same
    assert.equal(rings.credits, made.rings * 40 + 10 * made.views);                    // one request is one ring
    assert.deepEqual([steps[12].views, steps[12].trusted, steps[12].credits], [800, 793, 9000]); // rings round the things, 25 requests again
    assert.equal(steps.length, 13);
    for (const c of [en, ...OTHERS.map(load)]) assert.equal(c.story.steps.length, steps.length);
});

// ---------- the prompt that is copied on the first screen ----------
const guide = (lang) => readFileSync(new URL(`../content/guide-prompt.${lang}.txt`, import.meta.url), 'utf8').replace(/\r/g, '').trim();
const SKILL = 'https://raw.githubusercontent.com/AndriiShramko/shramko-gigasplat/main/skills/splat-scene/SKILL.md';
const promptFaults = (text) => [
    ...(text.split(SKILL).length === 2 ? [] : ['the address of the skill must stand in it once']),
    ...(text.split('\n').length === guide('en').split('\n').length ? [] : ['other number of paragraphs']),
    ...['Spirula Studio', 'World Labs', 'API'].filter((w) => !text.includes(w)).map((w) => `no ${w}`),
    ...(/sk-|token/i.test(text) ? ['private words'] : [])
];

for (const lang of ['en', ...OTHERS]) {
    test(`${lang}: the guide prompt names the skill, the trainers and the API`, () => {
        assert.deepEqual(promptFaults(guide(lang)), []);
    });
}

test('negative control: a guide prompt with a broken address or a lost paragraph is found', () => {
    assert.equal(promptFaults(guide('ru').replace('/main/', '/master/')).length, 1);
    assert.equal(promptFaults(guide('es').split('\n').slice(0, 3).join('\n')).length, 1);
});

for (const file of ['README.md', 'AGENT_SETUP.md', 'llms.txt']) {
    test(`the English guide prompt is word for word the one in ${file}`, (t) => {
        const text = readFileSync(new URL(`../../../${file}`, import.meta.url), 'utf8').replace(/\r/g, '');
        const blocks = [...text.matchAll(/```text\n([\s\S]*?)\n```/g)].map((m) => m[1].trim()).filter((b) => b.includes(SKILL) && b.includes('become my guide'));
        if (!blocks.length) return t.skip(`${file} has no guide prompt on this branch yet`);
        for (const b of blocks) assert.equal(b, guide('en'));
    });
}
