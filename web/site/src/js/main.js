// Every page: error catching, counters, language cookie, feedback; the home page adds the request form
// and the copy buttons of the two prompts. No third-party code, no cookies besides the language.

const $ = (id) => document.getElementById(id);
const fill = (s, v) => s.replace(/\{(\w+)\}/g, (m, k) => (k in v ? v[k] : m));
const page = document.documentElement.dataset.page;
const MIN_MS = 3000;
const EMAIL = /^[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,24}$/;
const shown = Date.now();

// ---------- errors: kept for an optional bug report; the plaque only for our own scripts ----------
const errors = [];
const keep = (s) => { errors.push(`${new Date().toISOString().slice(11, 19)} ${String(s).replace(/(https?:\/\/[^\s?#'")]+)[?#][^\s'")]*/g, '$1').slice(0, 400)}`); if (errors.length > 20) errors.shift(); };
const ours = (file) => { try { const u = new URL(file, location.href); return u.origin === location.origin && u.pathname.startsWith('/assets/'); } catch { return false; } };
function plaque() {
    const p = $('err-plaque');
    if (p) p.hidden = false;
}
addEventListener('error', (e) => {
    if (!e.message) return;                 // a broken image or font: not a script error
    keep(`error: ${e.message} @ ${e.filename || '-'}:${e.lineno || 0}`);
    if (ours(e.filename)) plaque();
});
addEventListener('unhandledrejection', (e) => keep(`rejection: ${e.reason && e.reason.message ? e.reason.message : e.reason}`));

let data = { lang: 'en', feedback: {}, request: {}, join: {}, copy: {} };
try { data = JSON.parse($('gs-data').textContent); } catch (e) { keep(`data: ${e.message}`); }

// ---------- counters: daily totals only, no cookie, no id ----------
function track(e, p) {
    try {
        const body = { e };
        if (p !== undefined) body.p = p;
        fetch('/api/e', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), keepalive: true, credentials: 'omit' }).catch(() => {});
    } catch { /* never breaks the page */ }
}
track('page_view', data.lang);

document.addEventListener('click', (e) => {
    const t = e.target.closest('[data-track]');
    if (t) track(t.dataset.track, t.dataset.where);
    const l = e.target.closest('a[data-lang]');
    if (l) {
        document.cookie = `gigasplat_lang=${l.dataset.lang}; path=/; max-age=31536000; SameSite=Lax; Secure`;
        if (l.dataset.lang !== data.lang) track('lang_switch', l.dataset.lang);
    }
});

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function post(path, body) {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), credentials: 'omit' });
    const out = await r.json().catch(() => ({}));
    if (!r.ok) { const err = new Error(`HTTP ${r.status}`); err.status = r.status; throw err; }
    return out;
}
async function release() {
    try { const r = await fetch('/release.json', { cache: 'no-store' }); if (r.ok) return (await r.json()).sha || 'dev'; } catch { /* dev */ }
    return 'dev';
}
// a button that says "Sending…" and ignores clicks meanwhile; it never turns grey
function busy(btn, on, text) {
    if (on) { btn.dataset.label = btn.textContent; btn.textContent = text; btn.setAttribute('aria-busy', 'true'); }
    else { btn.textContent = btn.dataset.label || btn.textContent; btn.removeAttribute('aria-busy'); }
}
function fieldError(id, text) {
    const p = $(`${id}-err`);
    if (!p) return;
    p.textContent = text || '';
    p.hidden = !text;
}

// ---------- copy a prompt: [data-copy] names the element with the text ----------
async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch { /* fall back */ }
    try {
        const t = document.createElement('textarea');
        t.value = text; t.setAttribute('readonly', ''); t.className = 'hp';
        document.body.append(t); t.select();
        const ok = document.execCommand('copy');
        t.remove();
        return ok;
    } catch { return false; }
}
document.querySelectorAll('[data-copy]').forEach((btn) => {
    const text = $(btn.dataset.copy);
    const line = btn.closest('.copy-zone')?.querySelector('.copy-status');
    const label = btn.textContent;
    let timer = 0;
    btn.addEventListener('click', async () => {
        const ok = await copyText(text.textContent);
        track(btn.dataset.event || 'prompt_copy', btn.dataset.where);
        clearTimeout(timer);
        if (line) { line.textContent = ok ? btn.dataset.next || data.copy.next : data.copy.fail; line.classList.toggle('bad', !ok); }
        if (ok) {
            btn.style.minWidth = `${btn.offsetWidth}px`;   // the shorter word does not make the button jump
            btn.textContent = data.copy.done;
            btn.focus({ preventScroll: true });            // the fallback moved the focus to its own field
            timer = setTimeout(() => { btn.textContent = label; }, 3000);
            return;
        }
        // last resort: the text is selected, the person copies it by hand
        const fold = text.closest('details');
        if (fold) fold.open = true;
        text.focus({ preventScroll: true });
        text.scrollIntoView({ block: 'nearest' });
        const r = document.createRange();
        r.selectNodeContents(text);
        getSelection().removeAllRanges();
        getSelection().addRange(r);
    });
});

// ---------- the request form ----------
(function requestForm() {
    const form = $('rq');
    if (!form) return;
    const T = data.request;
    const btn = $('rq-send'), status = $('rq-status');
    const KEY = 'gs.request';
    const email = $('rq-email'), name = $('rq-name'), message = $('rq-message'), consent = $('rq-consent');
    const radio = (n) => form.querySelector(`input[name=${n}]:checked`);

    // a reload keeps what was typed (session storage of this tab only)
    const save = () => {
        try { sessionStorage.setItem(KEY, JSON.stringify({ role: radio('role')?.value, input: radio('input')?.value, email: email.value, name: name.value, message: message.value })); } catch { /* off */ }
    };
    try {
        const s = JSON.parse(sessionStorage.getItem(KEY) || 'null');
        if (s) {
            for (const n of ['role', 'input']) if (s[n]) { const r = form.querySelector(`input[name=${n}][value="${CSS.escape(s[n])}"]`); if (r) r.checked = true; }
            email.value = s.email || ''; name.value = s.name || ''; message.value = s.message || '';
        }
    } catch { /* off */ }
    form.addEventListener('input', save);
    form.addEventListener('change', (e) => {
        save();
        if (e.target.name === 'role') { fieldError('rq-role', ''); form.querySelectorAll('input[name=role]').forEach((r) => r.removeAttribute('aria-invalid')); }
        if (e.target === consent && consent.checked) { fieldError('rq-consent', ''); consent.removeAttribute('aria-invalid'); }
    });
    email.addEventListener('input', () => { if (EMAIL.test(email.value.trim())) { fieldError('rq-email', ''); email.removeAttribute('aria-invalid'); } });

    // "Request for this" on a card picks the role
    document.querySelectorAll('a[data-role]').forEach((a) => a.addEventListener('click', () => {
        const r = form.querySelector(`input[name=role][value="${a.dataset.role}"]`);
        if (r) { r.checked = true; fieldError('rq-role', ''); save(); }
    }));

    let sending = false;
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (sending) return;
        status.textContent = '';
        const role = radio('role')?.value || '';
        const mail = email.value.trim();
        const problems = [];
        if (!role) problems.push(['rq-role', T.needRole, form.querySelector('input[name=role]')]);
        if (!EMAIL.test(mail)) problems.push(['rq-email', T.needEmail, email]);
        if (!consent.checked) problems.push(['rq-consent', T.needConsent, consent]);
        fieldError('rq-role', ''); fieldError('rq-email', ''); fieldError('rq-consent', '');
        form.querySelectorAll('[aria-invalid]').forEach((x) => x.removeAttribute('aria-invalid'));
        if (problems.length) {
            for (const [id, text, el] of problems) {
                fieldError(id, text);
                if (id === 'rq-role') form.querySelectorAll('input[name=role]').forEach((r) => r.setAttribute('aria-invalid', 'true'));
                else el.setAttribute('aria-invalid', 'true');
            }
            problems[0][2].focus();
            return;
        }
        sending = true;
        busy(btn, true, T.sending);
        const w = MIN_MS - (Date.now() - shown);
        if (w > 0) await wait(w);
        try {
            const r = await post('/api/lead', {
                role, input: radio('input')?.value || '', email: mail, name: name.value.trim(), message: message.value.trim(),
                consent: true, lang: data.lang, page, website: form.querySelector('input[name=website]').value, t: Date.now() - shown
            });
            status.textContent = fill(T.ok, { id: r.id || '-' });
            status.className = 'form-status ok';
            track('lead_submit', role);
            form.reset();
            try { sessionStorage.removeItem(KEY); } catch { /* off */ }
        } catch (err) {
            status.textContent = err.status === 429 ? T.limited : T.fail;
            status.className = 'form-status bad';
        } finally {
            sending = false;
            busy(btn, false);
        }
    });
})();

// ---------- the e-mail list of the test period: shown only when the server can send letters ----------
(async function joinForm() {
    const box = $('join'), form = $('jn');
    if (!form) return;
    try {
        const r = await fetch('/api/access', { cache: 'no-store', credentials: 'omit' });
        if (!r.ok || !(await r.json()).open) return;
    } catch { return; }
    box.hidden = false;
    if (location.hash === '#join') box.scrollIntoView();
    const T = data.join, email = $('jn-email'), btn = $('jn-send'), status = $('jn-status');
    let sending = false;
    email.addEventListener('input', () => { if (EMAIL.test(email.value.trim())) { fieldError('jn-email', ''); email.removeAttribute('aria-invalid'); } });
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (sending) return;
        const mail = email.value.trim();
        status.textContent = '';
        if (!EMAIL.test(mail)) { fieldError('jn-email', T.needEmail); email.setAttribute('aria-invalid', 'true'); email.focus(); return; }
        sending = true;
        busy(btn, true, T.sending);
        const w = MIN_MS - (Date.now() - shown);
        if (w > 0) await wait(w);
        try {
            await post('/api/access', { email: mail, name: $('jn-name').value.trim(), news: $('jn-news').checked, lang: data.lang, website: form.querySelector('input[name=website]').value, t: Date.now() - shown });
            status.textContent = T.ok;
            status.className = 'form-status ok';
            form.reset();
        } catch (err) {
            status.textContent = err.status === 429 ? T.limited : err.status === 400 ? T.needEmail : T.fail;
            status.className = 'form-status bad';
        } finally {
            sending = false;
            busy(btn, false);
        }
    });
})();

// ---------- the page a letter leads to: #c=… confirms, #u=… stops the news or deletes the address ----------
(function accessPage() {
    const status = $('ac-status');
    if (!status) return;
    const m = location.hash.match(/^#([cu])=([\w.-]{16,200})$/);
    if (!m) return;
    history.replaceState(null, '', location.pathname);   // the key does not stay in the address line
    const part = $(m[1] === 'c' ? 'ac-confirm' : 'ac-leave');
    $('ac-none').hidden = true;
    part.hidden = false;
    let sending = false;
    part.addEventListener('click', async (e) => {
        const what = e.target.closest('[data-do]')?.dataset.do;
        if (!what || sending) return;
        sending = true;
        status.textContent = '…';
        try {
            await post(what === 'confirm' ? '/api/access/confirm' : '/api/access/leave', what === 'confirm' ? { token: m[2] } : { token: m[2], erase: what === 'erase' });
            status.textContent = status.dataset[{ confirm: 'confirmed', stop: 'stopped', erase: 'erased' }[what]];
            status.className = 'form-status ok';
            if (what !== 'stop') part.hidden = true;
            if (what === 'confirm') $('ac-next').hidden = false;
        } catch (err) {
            const gone = err.status === 404 || err.status === 410 || err.status === 400;
            status.textContent = gone ? status.dataset.wrong : status.dataset.fail;
            status.className = 'form-status bad';
        } finally {
            sending = false;
            status.focus();
        }
    });
})();

// ---------- feedback: Bug · Idea · Cooperation ----------
(function feedback() {
    const F = data.feedback;
    const dlg = $('fb');
    if (!dlg) return;
    const form = dlg.querySelector('form');
    const status = form.querySelector('.form-status');
    const msg = $('fb-message'), contact = $('fb-contact');
    const diag = form.querySelector('input[name=diag]'), hp = form.querySelector('input[name=website]');
    const send = $('fb-send');
    let openedAt = 0, sending = false;
    const kind = () => form.querySelector('input[name=kind]:checked').value;
    const sync = () => {
        const k = kind();
        form.querySelector('.fb-msg').hidden = k === 'coop';
        form.querySelector('.fb-coop').hidden = k !== 'coop';
        form.querySelector('.fb-diag').hidden = k !== 'bug';
        status.textContent = '';
        fieldError('fb-message', '');
    };
    form.addEventListener('change', (e) => { if (e.target.name === 'kind') sync(); });
    const open = (k, withDiag) => {
        form.querySelector(`input[name=kind][value="${k}"]`).checked = true;
        openedAt = Date.now();
        sync();
        if (withDiag) diag.checked = true;
        dlg.showModal();
        track('feedback_open');
        (k === 'coop' ? $('fb-coop-go') : msg).focus();
    };
    document.querySelectorAll('[data-fb]').forEach((b) => b.addEventListener('click', () => open(b.dataset.fb, false)));
    const errReport = $('err-report');
    if (errReport) errReport.addEventListener('click', () => { $('err-plaque').hidden = true; open('bug', true); });
    const errClose = $('err-close');
    if (errClose) errClose.addEventListener('click', () => { $('err-plaque').hidden = true; });
    $('fb-close').addEventListener('click', () => dlg.close());
    $('fb-coop-go').addEventListener('click', () => dlg.close());
    dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
    form.addEventListener('submit', (e) => e.preventDefault());
    msg.addEventListener('input', () => { if (msg.value.trim()) { fieldError('fb-message', ''); msg.removeAttribute('aria-invalid'); } });

    send.addEventListener('click', async () => {
        if (sending) return;
        const k = kind();
        const text = msg.value.trim();
        if (!text) { fieldError('fb-message', F.empty); msg.setAttribute('aria-invalid', 'true'); msg.focus(); return; }
        sending = true;
        busy(send, true, F.sending);
        status.textContent = '';
        const w = MIN_MS - (Date.now() - openedAt);
        if (w > 0) await wait(w);
        const withDiag = k === 'bug' && diag.checked;
        try {
            const rel = await release();
            const r = await post('/api/report', {
                kind: k, message: text, contact: contact.value.trim() || undefined, lang: data.lang, page, release: rel,
                diagnosticsConsent: withDiag,
                diagnostics: withDiag ? { release: rel, userAgent: navigator.userAgent, language: navigator.language, platform: navigator.platform, screen: `${screen.width}x${screen.height}@${devicePixelRatio}`, errors: errors.slice() } : undefined,
                website: hp.value, t: Date.now() - openedAt
            });
            status.textContent = fill(F.ok, { id: r.id || '-' });
            msg.value = '';
            diag.checked = false;
        } catch (err) {
            status.textContent = err.status === 429 ? F.limited : F.fail;
        } finally {
            sending = false;
            busy(send, false);
        }
    });
})();
