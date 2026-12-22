// Every language must carry the same content as English: same keys, same list lengths, same placeholders
// and the same numbers. The build stops on any difference, so a half-translated page is never built.

// Not translated on purpose: taken from en.json.
export const SHARED = ['meta.siteName', 'status.kinds'];

const kind = (v) => (Array.isArray(v) ? 'list' : v === null ? 'null' : typeof v);

/** Structural differences between English and another language, as readable strings. */
export function diffContent(en, other, path = '') {
    if (SHARED.includes(path)) return [];
    if (other === undefined) return [`missing: ${path}`];
    if (kind(en) !== kind(other)) return [`${path}: ${kind(en)} in English, ${kind(other)} here`];
    if (kind(en) === 'list') {
        const out = en.length === other.length ? [] : [`${path}: ${en.length} entries in English, ${other.length} here`];
        for (let i = 0; i < Math.min(en.length, other.length); i++) out.push(...diffContent(en[i], other[i], `${path}[${i}]`));
        return out;
    }
    if (kind(en) === 'object') {
        const at = (k) => (path ? `${path}.${k}` : k);
        return [
            ...Object.keys(en).flatMap((k) => diffContent(en[k], other[k], at(k))),
            ...Object.keys(other).filter((k) => !(k in en)).map((k) => `not in English: ${at(k)}`)
        ];
    }
    if (kind(en) === 'string') {
        if (en.trim() && !other.trim()) return [`empty: ${path}`];
        const marks = (s) => (s.match(/\{\w+\}/g) ?? []).sort().join(' ');
        if (marks(en) !== marks(other)) return [`${path}: placeholders ${marks(en) || 'none'} in English, ${marks(other) || 'none'} here`];
    }
    return [];
}

/** Numbers of a text without the separators, which differ by language: 1,390 = 1390 = 1 390, 0.2 = 0,2. */
export const numbers = (s) => (s.replace(/(\d)[.,\u00a0\u202f ](?=\d)/g, '$1').match(/\d+/g) ?? []).sort();

/** Strings under `keys` whose numbers differ from the English text. Call it after diffContent is clean. */
export function diffNumbers(en, other, keys) {
    const out = [];
    const walk = (a, b, path) => {
        if (typeof a === 'string') {
            const [x, y] = [numbers(a).join(' '), numbers(b).join(' ')];
            if (x !== y) out.push(`${path}: ${x || 'none'} in English, ${y || 'none'} here`);
        } else if (a && typeof a === 'object') for (const k of Object.keys(a)) if (!SHARED.includes(`${path}.${k}`)) walk(a[k], b[k], `${path}.${k}`);
    };
    for (const k of keys) walk(en[k], other[k], k);
    return out;
}
