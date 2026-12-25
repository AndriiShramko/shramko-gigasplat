"""The free test period: people who leave an e-mail address, and only addresses whose owner confirmed them by a letter.

The know-how itself is open (GitHub, the MCP server) and stays reachable without this: nothing here is a lock.

  ask(email, name, news, lang)  keeps a pending row and returns the letter with the link; a known address gets its own link again
  confirm(token)                the row counts from now on
  leave(token, erase)           no more news, or the whole row deleted at once

Kept in access.sqlite3 in DATA_DIR, never in the repository: address, name if given, language, the news tick with its time and the
version of the text beside it, times of asking and confirming. No IP address, no browser. A pending row is deleted after PENDING_DAYS.
A copy of the file is made every day in access-copies/ (7 days), so a damaged file is not the end.

From the hub:  docker exec gigasplat-api python /app/access.py count | list | erase <address>
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import time
import urllib.request
from contextlib import closing
from pathlib import Path

PENDING_DAYS = 3
COPY_DAYS = 7
CONSENT_VERSION = "2026-12-25"        # raise it when the words beside the news tick change
AGAIN_SECONDS = 600                   # at most one letter to an address in this time
LETTERS_A_DAY = int(os.environ.get("ACCESS_LETTERS_A_DAY", "80"))
SITE_URL = "https://gigasplat.flyreelstudio.eu"
SENDER = {"name": "Andrii Shramko, Gigasplat", "email": "info@flyreelstudio.eu"}
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
TEST_DOMAIN = "@example.com"          # the only addresses an acceptance check may use: nobody owns them

LETTERS = {
    "en": ("Confirm your e-mail for Gigasplat",
           "Hello,\n\nyou left this address on the Shramko Gigasplat page. Press the button on this page to confirm that it is yours:\n{confirm}\n\n"
           "The link works for {days} days. If it was not you, do nothing: the address is deleted by itself.\n\n"
           "Keep this letter. This link stops the news or deletes your address at any time:\n{leave}\n\nAndrii Shramko\n{site}"),
    "es": ("Confirma tu correo para Gigasplat",
           "Hola:\n\nDejaste esta dirección en la página de Shramko Gigasplat. Pulsa el botón de esta página para confirmar que es tuya:\n{confirm}\n\n"
           "El enlace funciona durante {days} días. Si no fuiste tú, no hagas nada: la dirección se borra sola.\n\n"
           "Guarda este mensaje. Con este enlace puedes dejar de recibir noticias o borrar tu dirección en cualquier momento:\n{leave}\n\nAndrii Shramko\n{site}"),
    "pl": ("Potwierdź swój e-mail w Gigasplat",
           "Dzień dobry,\n\nten adres został podany na stronie Shramko Gigasplat. Naciśnij przycisk na tej stronie, aby potwierdzić, że należy do Ciebie:\n{confirm}\n\n"
           "Link działa przez {days} dni. Jeśli to nie Ty, nic nie rób: adres usunie się sam.\n\n"
           "Zachowaj tę wiadomość. Tym linkiem w każdej chwili wyłączysz wiadomości albo usuniesz swój adres:\n{leave}\n\nAndrii Shramko\n{site}"),
    "ru": ("Подтвердите свой e-mail для Gigasplat",
           "Здравствуйте!\n\nЭтот адрес оставили на странице Shramko Gigasplat. Нажмите кнопку на этой странице, чтобы подтвердить, что он ваш:\n{confirm}\n\n"
           "Ссылка работает {days} дня. Если это были не вы, ничего не делайте: адрес удалится сам.\n\n"
           "Сохраните это письмо. По этой ссылке можно в любой момент отказаться от новостей или удалить свой адрес:\n{leave}\n\nAndrii Shramko\n{site}"),
}


class Busy(Exception):
    """No letter now: this address had one a moment ago."""


class Full(Exception):
    """No letter now: the day's letters are used up."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Access:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.path = self.folder / "access.sqlite3"

    def _db(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.execute("PRAGMA secure_delete=ON")     # a deleted address does not stay readable in the file
        db.execute("""CREATE TABLE IF NOT EXISTS people (
            email TEXT PRIMARY KEY, name TEXT NOT NULL, lang TEXT NOT NULL, news INTEGER NOT NULL, news_at REAL, news_text TEXT,
            asked_at REAL NOT NULL, confirmed_at REAL, letter_at REAL NOT NULL, confirm_hash TEXT, leave_token TEXT NOT NULL UNIQUE,
            pending_news INTEGER NOT NULL DEFAULT 0, test INTEGER NOT NULL DEFAULT 0)""")
        db.execute("CREATE TABLE IF NOT EXISTS letters (day TEXT PRIMARY KEY, n INTEGER NOT NULL)")
        return closing(db)

    def ask(self, email: str, name: str, news: bool, lang: str, now: float | None = None, test: bool = False) -> dict:
        """Keep the wish and return the letter: {to, name, subject, text, confirm, leave}. Nothing counts before confirm()."""
        now = time.time() if now is None else now
        email = email.lower()
        if test != email.endswith(TEST_DOMAIN):
            raise ValueError("test addresses are for tests only")
        lang = lang if lang in LETTERS else "en"
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        confirm = secrets.token_urlsafe(32)
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                old = db.execute("SELECT letter_at, leave_token FROM people WHERE email=?", (email,)).fetchone()
                if old and 0 <= now - old[0] < AGAIN_SECONDS:
                    raise Busy
                if not test:
                    db.execute("INSERT INTO letters VALUES (?,1) ON CONFLICT(day) DO UPDATE SET n=n+1", (day,))
                    if db.execute("SELECT n FROM letters WHERE day=?", (day,)).fetchone()[0] > LETTERS_A_DAY:
                        raise Full
                if old:      # anybody can type an address: name, news and language of a known one change only through its own letter
                    leave = old[1]
                    db.execute("UPDATE people SET letter_at=?, confirm_hash=?, pending_news=? WHERE email=?", (now, _hash(confirm), int(news), email))
                else:
                    leave = secrets.token_urlsafe(32)
                    db.execute("INSERT INTO people (email,name,lang,news,asked_at,letter_at,confirm_hash,leave_token,pending_news,test) VALUES (?,?,?,0,?,?,?,?,?,?)",
                               (email, name, lang, now, now, _hash(confirm), leave, int(news), int(test)))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        page = f"{SITE_URL}/{lang}/access/"
        subject, text = LETTERS[lang]
        # the name is typed by a stranger and goes to an address the stranger chose: it stays out of the letter
        text = text.format(confirm=f"{page}#c={confirm}", leave=f"{page}#u={leave}", days=PENDING_DAYS, site=SITE_URL)
        return {"to": email, "subject": subject, "text": text, "confirm": confirm, "leave": leave}

    def letter_failed(self, email: str) -> None:
        """The letter did not go: a new try is allowed at once, and an address nobody confirmed is not kept."""
        with self._db() as db:
            db.execute("DELETE FROM people WHERE email=? AND confirmed_at IS NULL", (email.lower(),))
            db.execute("UPDATE people SET letter_at=0, confirm_hash=NULL WHERE email=?", (email.lower(),))

    def confirm(self, token: str, now: float | None = None) -> str | None:
        """"new" the first time, "again" for a known address, None for a wrong or old link."""
        now = time.time() if now is None else now
        if not TOKEN_RE.fullmatch(token):
            return None
        with self._db() as db:
            row = db.execute("""UPDATE people SET confirm_hash=NULL, news=max(news, pending_news),
                news_at=CASE WHEN pending_news=1 AND news=0 THEN ? ELSE news_at END, news_text=CASE WHEN pending_news=1 AND news=0 THEN ? ELSE news_text END
                WHERE confirm_hash=? AND letter_at>? RETURNING email, confirmed_at""", (now, CONSENT_VERSION, _hash(token), now - PENDING_DAYS * 86400)).fetchall()
            if not row:
                return None
            if row[0][1] is not None:
                return "again"
            db.execute("UPDATE people SET confirmed_at=? WHERE email=?", (now, row[0][0]))
            return "new"

    def leave(self, token: str, erase: bool) -> bool:
        if not TOKEN_RE.fullmatch(token):
            return False
        sql = "DELETE FROM people WHERE leave_token=?" if erase else "UPDATE people SET news=0, pending_news=0 WHERE leave_token=?"
        with self._db() as db:
            done = db.execute(sql, (token,)).rowcount == 1
        if done and erase:
            self.copy(fresh=True)
        return done

    def erase(self, email: str) -> bool:
        with self._db() as db:
            done = db.execute("DELETE FROM people WHERE email=?", (email.lower(),)).rowcount == 1
        if done:
            self.copy(fresh=True)
        return done

    def count(self) -> dict:
        with self._db() as db:
            c, n, p = db.execute("SELECT count(confirmed_at), coalesce(sum(news AND confirmed_at IS NOT NULL),0), sum(confirmed_at IS NULL) FROM people WHERE test=0").fetchone()
        return {"confirmed": c, "news": n, "pending": p or 0}

    def rows(self) -> list[dict]:
        """Confirmed people, for a letter: `leave` is the link that every letter must carry."""
        with self._db() as db:
            got = db.execute("SELECT email,name,lang,news,confirmed_at,leave_token FROM people WHERE test=0 AND confirmed_at IS NOT NULL ORDER BY confirmed_at").fetchall()
        return [{"email": e, "name": n, "lang": l, "news": bool(w), "confirmed": time.strftime("%Y-%m-%d", time.gmtime(t)), "leave": f"{SITE_URL}/{l}/access/#u={k}"}
                for e, n, l, w, t, k in got]

    def tidy(self, now: float | None = None) -> None:
        """Delete what was never confirmed and what tests left, and keep one copy a day."""
        if not self.path.exists():
            return
        now = time.time() if now is None else now
        with self._db() as db:
            db.execute("DELETE FROM people WHERE confirmed_at IS NULL AND letter_at<?", (now - PENDING_DAYS * 86400,))
            db.execute("DELETE FROM people WHERE test=1 AND asked_at<?", (now - 3600,))
            db.execute("DELETE FROM letters WHERE day<?", (time.strftime("%Y-%m-%d", time.gmtime(now - 7 * 86400)),))
        self.copy(now)

    def copy(self, now: float | None = None, fresh: bool = False) -> None:
        """One copy a day, COPY_DAYS of them. After a deletion (`fresh`) the older copies go, so nobody deleted lives on in them."""
        day = time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))
        d = self.folder / "access-copies"
        d.mkdir(exist_ok=True)
        target = d / f"access-{day}.sqlite3"
        if target.exists() and not fresh:
            return
        part = d / "part.tmp"
        part.unlink(missing_ok=True)
        with self._db() as db, closing(sqlite3.connect(part)) as out:
            db.backup(out)
        os.replace(part, target)
        keep = 1 if fresh else COPY_DAYS
        for f in sorted(d.glob("access-*.sqlite3"))[:-keep]:
            f.unlink(missing_ok=True)


def mail_key() -> str:
    return os.environ.get("MAIL_API_KEY", "").strip()


def send(letter: dict) -> bool:
    """One letter through the mail service (Brevo). Never prints the address or the key."""
    body = {"sender": SENDER, "to": [{"email": letter["to"], "contactPixelTrackingConsent": False}], "subject": letter["subject"],
            "textContent": letter["text"], "tags": ["gigasplat-access"]}
    req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", data=json.dumps(body).encode(), method="POST",
                                 headers={"api-key": mail_key(), "content-type": "application/json", "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status in (200, 201, 202)
    except Exception as e:  # noqa: BLE001
        print(f"{time.strftime('%H:%M:%S')} letter not sent: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        return False


if __name__ == "__main__":
    A = Access(Path(os.environ.get("DATA_DIR", "/data")))
    match sys.argv[1:]:
        case ["count"]:
            print(json.dumps(A.count()))
        case ["list"]:
            print(json.dumps(A.rows(), ensure_ascii=False, indent=1))
        case ["erase", address]:
            print("deleted" if A.erase(address) else "not found")
        case _:
            sys.exit(__doc__)
