"""Tests of the free test period: api/access.py and its three addresses in api/server.py. No network: letters are recorded, never sent."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_api import Api, server  # noqa: E402
import access  # noqa: E402
import mcp_skills  # noqa: E402

DAY = 86400


class Base(Api):
    def setUp(self):
        super().setUp()
        self.letters, self.goes = [], True
        env = mock.patch.dict(os.environ, {"MAIL_API_KEY": "not-a-real-one"})
        env.start(); self.addCleanup(env.stop)
        out = mock.patch.object(access, "send", lambda letter: self.letters.append(letter) or self.goes)
        out.start(); self.addCleanup(out.stop)
        self.db = access.Access(self.dir)

    def post(self, path="/api/access", ip="203.0.113.5", headers=None, **b):
        s, raw = self.call("POST", path, b, ip=ip, headers=headers)
        return s, json.loads(raw)

    def ask(self, email="ann@mail.test", **over):
        return self.post(**{"email": email, "lang": "en", "t": 9000, "website": "", **over})


class Flow(Base):
    def test_from_the_form_to_a_confirmed_address(self):
        self.assertEqual(self.ask(name="Ann", news=True, lang="pl"), (200, {"ok": True}))
        [letter] = self.letters
        self.assertEqual(letter["to"], "ann@mail.test")
        self.assertIn(f"/pl/access/#c={letter['confirm']}", letter["text"])
        self.assertNotIn("Ann,", letter["text"])            # a stranger's words do not travel in our letter
        self.assertEqual(self.db.count(), {"confirmed": 0, "news": 0, "pending": 1})
        self.assertEqual(self.post("/api/access/confirm", token=letter["confirm"]), (200, {"ok": True}))
        self.assertEqual(self.db.count(), {"confirmed": 1, "news": 1, "pending": 0})
        self.assertEqual(self.post("/api/access/confirm", token=letter["confirm"])[0], 404)   # once
        self.assertEqual([(p["email"], p["name"], p["news"]) for p in self.db.rows()], [("ann@mail.test", "Ann", True)])
        self.assertTrue(self.sent and "ann@" not in self.sent[0][0])     # the note to Telegram carries no address

    def test_no_tick_no_news(self):
        for news in (None, False, "true", 1):
            self.ask(f"n{news}@mail.test".lower(), news=news, ip=f"203.0.113.{len(self.letters) + 20}")
            self.post("/api/access/confirm", token=self.letters[-1]["confirm"])
        self.assertEqual(self.db.count(), {"confirmed": 4, "news": 0, "pending": 0})

    def test_leave_and_erase(self):
        self.ask(news=True)
        leave = self.letters[0]["leave"]
        self.post("/api/access/confirm", token=self.letters[0]["confirm"])
        self.db.copy()
        self.assertEqual(self.post("/api/access/leave", token=leave), (200, {"ok": True}))
        self.assertEqual(self.db.count()["news"], 0)
        self.assertEqual(self.post("/api/access/leave", token=leave, erase=True)[0], 200)
        self.assertEqual(self.post("/api/access/leave", token=leave, erase=True), (404, {"ok": False}))
        for f in [self.db.path, *self.dir.glob("access-copies/*")]:
            self.assertNotIn(b"ann@mail.test", f.read_bytes(), f.name)

    def test_a_known_address_is_not_given_away_nor_changed_by_a_stranger(self):
        self.ask()
        self.post("/api/access/confirm", token=self.letters[0]["confirm"])
        with closing(sqlite3.connect(self.db.path)) as c:
            c.execute("UPDATE people SET letter_at=letter_at-1000"); c.commit()
        self.assertEqual(self.ask("ANN@mail.test", news=True, name="Other"), (200, {"ok": True}))
        self.assertEqual((self.db.rows()[0]["news"], self.db.rows()[0]["name"]), (False, ""))
        self.assertEqual(self.letters[1]["leave"], self.letters[0]["leave"])
        self.assertEqual(self.db.confirm(self.letters[1]["confirm"]), "again")
        self.assertTrue(self.db.rows()[0]["news"])


class Guards(Base):
    def test_robots_bad_input_and_a_second_letter(self):
        for over in ({"website": "x"}, {"t": 100}, {"t": None}):
            self.assertEqual(self.ask(**over)[0], 200)
        self.assertEqual((self.letters, self.db.path.exists()), ([], False))
        self.assertEqual(self.ask("no-address")[0], 400)
        self.assertEqual(self.ask("a@example.com")[0], 400)              # kept for checks
        for bad in ("", "x", "'" * 43, 7, None):
            self.assertEqual(self.post("/api/access/confirm", token=bad)[0], 404)
        self.ask(ip="203.0.113.77"); self.ask(ip="203.0.113.78")
        self.assertEqual(len(self.letters), 1)                           # no flood to one address

    def test_limits(self):
        got = [self.ask(f"a{i}@mail.test")[0] for i in range(6)]
        self.assertEqual(got, [200] * 5 + [429])
        with mock.patch.object(access, "LETTERS_A_DAY", 5):
            self.assertEqual(self.ask("late@mail.test", ip="203.0.113.99")[0], 503)

    def test_a_letter_that_did_not_go_keeps_nothing(self):
        self.goes = False
        self.assertEqual(self.ask()[0], 502)
        self.assertEqual(self.db.count()["pending"], 0)
        self.goes = True
        self.assertEqual(self.ask()[0], 200)

    def test_closed_without_a_key(self):
        self.assertEqual(json.loads(self.call("GET", "/api/access")[1]), {"open": True})
        with mock.patch.dict(os.environ, {"MAIL_API_KEY": ""}):
            self.assertEqual(json.loads(self.call("GET", "/api/access")[1]), {"open": False})
            self.assertEqual(self.ask()[0], 503)

    def test_a_check_leaves_nothing(self):
        h = {"X-Gigasplat-Test": "1"}
        self.assertEqual(self.ask(headers=h)[0], 400)                    # a real address with the header: refused, no token given out
        s, out = self.ask("check@example.com", headers=h)
        self.assertEqual((s, self.letters), (200, []))
        self.assertEqual(self.post("/api/access/confirm", headers=h, token=out["confirm"])[0], 200)
        self.assertEqual((self.db.count()["confirmed"], self.sent), (0, []))

    def test_tidy(self):
        self.db.ask("old@mail.test", "", True, "en", now=100 * DAY)
        self.db.ask("kept@mail.test", "", True, "en", now=100 * DAY + 2 * DAY)
        self.assertIsNone(self.db.confirm("x" * 43))
        self.db.tidy(now=100 * DAY + 3 * DAY + 1)
        self.assertEqual(self.db.count()["pending"], 1)
        for d in range(4, 16):
            self.db.copy(now=(100 + d) * DAY)
        self.assertEqual(len(list(self.dir.glob("access-copies/access-*"))), access.COPY_DAYS)

    def test_an_old_link(self):
        t = self.db.ask("old@mail.test", "", False, "en", now=100 * DAY)["confirm"]
        self.assertIsNone(self.db.confirm(t, now=100 * DAY + 3 * DAY + 1))
        self.assertEqual(self.db.confirm(t, now=100 * DAY + 3 * DAY - 1), "new")


class Letters(unittest.TestCase):
    def test_every_language_of_the_site(self):
        self.assertEqual(set(access.LETTERS), {"en", "es", "pl", "ru"})
        for subject, text in access.LETTERS.values():
            for k in ("{confirm}", "{leave}", "{days}", "{site}"):
                self.assertEqual(text.count(k), 1)


class About(unittest.TestCase):
    """The agent hears only of what works."""

    def guide(self, **env):
        with mock.patch.dict(os.environ, {"MAIL_API_KEY": "", "DONATE_URL": "", **env}):
            return mcp_skills._call({"name": "splat_scene_guide"})["content"][0]["text"]

    def test_lines_follow_the_settings(self):
        self.assertNotIn("About this project", self.guide())
        self.assertNotIn("About this project", self.guide(DONATE_URL="https://evil.test/x"))
        mail, both = self.guide(MAIL_API_KEY="k"), self.guide(MAIL_API_KEY="k", DONATE_URL="https://opencollective.com/a-b")
        self.assertIn("#join", mail); self.assertNotIn("donation", mail.rpartition("---")[2])
        self.assertIn("https://opencollective.com/a-b", both)


del Api, Base   # their tests run in their own file
