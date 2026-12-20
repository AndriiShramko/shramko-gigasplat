"""S9 `gigasplat doctor` on an in-process mock (no network): GET only, outcomes, next step, no key in output."""
from __future__ import annotations

import logging

import httpx
import pytest
from typer.testing import CliRunner

from gigasplat import doctor as D
from gigasplat.cli import app

SECRET = "wlt-test-SECRET-0123456789"


class Atlas:
    """Records every request that reaches the network side of the doctor's transport."""

    def __init__(self, health=200, ops=(200, {"operations": []}), fail=None):
        self.health, self.ops, self.fail = health, ops, fail
        self.seen: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.fail is not None and request.url.path.endswith(self.fail):
            raise httpx.ConnectError("no route", request=request)
        if request.url.path.endswith("/health"):
            return httpx.Response(self.health, json={"status": "ok"})
        if request.url.path.endswith("/operations"):
            status, body = self.ops
            return httpx.Response(status, json=body)
        return httpx.Response(200, json={"id": "op-1", "done": False})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def _profile(tmp_path, monkeypatch, body: str) -> None:
    p = tmp_path / "profiles.toml"
    p.write_text(body, encoding="utf-8")
    monkeypatch.setenv("GIGASPLAT_PROFILES", str(p))


def test_non_get_refused():
    atlas = Atlas()
    with D.doctor_client(atlas.transport) as client:
        assert client.get("/health").status_code == 200
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with pytest.raises(D.NonGetRefused):
                client.request(method, "/worlds:generate", json={})
    assert [r.method for r in atlas.seen] == ["GET"]  # nothing but the GET reached the server


def test_no_key_names_the_next_step(capsys):
    atlas = Atlas()
    res = D.run_doctor(transport=atlas.transport)  # conftest: empty profiles file
    assert (res.outcome, res.exit_code) == ("no key, endpoints reachable", 3)
    assert [(r.method, r.url.path) for r in atlas.seen] == [("GET", "/api/v2/health")]
    assert "wlt-api-key" not in {k.lower() for k in atlas.seen[0].headers}  # health goes without a key
    text = "\n".join(res.lines)
    nexts = [ln for ln in res.lines if ln.startswith("next step")]
    assert len(nexts) == 1 and "ONE paid World Labs key" in nexts[0]
    assert 'access_tier = "paid"' in text and "python -X utf8 -m gigasplat doctor --profile main" in text


def test_ok_reads_once_and_never_shows_the_key(tmp_path, monkeypatch, caplog):
    _profile(tmp_path, monkeypatch, f'[profiles.main]\nkey = "{SECRET}"\naccess_tier = "paid"\ndefault = true\n')
    atlas = Atlas(ops=(200, {"operations": [{"id": "op-1", "done": True}]}))
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(D, "default_transport", lambda: atlas.transport)
    out = CliRunner().invoke(app, ["doctor"])
    assert out.exit_code == 0, out.output
    assert "outcome: ok" in out.output and "key accepted (1 operation listed)" in out.output
    seen = [(r.method, r.url.path, dict(r.url.params)) for r in atlas.seen]
    assert seen == [("GET", "/api/v2/health", {}), ("GET", "/api/v2/operations", {"pageSize": "1"})]
    assert atlas.seen[1].headers["WLT-Api-Key"] == SECRET
    assert SECRET not in out.output and SECRET not in caplog.text


@pytest.mark.parametrize("status, body, outcome, hint", [
    (401, {"detail": f"invalid key {SECRET}"}, "401", "key was refused"),
    (403, {"code": "REGION_NOT_DECLARED", "message": "declare a region"}, "403 REGION_NOT_DECLARED", "region"),
    (451, {"code": "REGION_NOT_SUPPORTED"}, "451 REGION_NOT_SUPPORTED", "other_errors"),
])
def test_auth_errors(tmp_path, monkeypatch, status, body, outcome, hint):
    _profile(tmp_path, monkeypatch, '[profiles.main]\nkey_env = "WLT_TEST_KEY"\naccess_tier = "paid"\n')
    monkeypatch.setenv("WLT_TEST_KEY", SECRET)
    res = D.run_doctor(transport=Atlas(ops=(status, body)).transport)
    assert (res.outcome, res.exit_code) == (outcome, 1)
    text = "\n".join(res.lines)
    assert hint in text and SECRET not in text  # a body echoing the key is scrubbed


def test_profile_without_env_key(tmp_path, monkeypatch):
    _profile(tmp_path, monkeypatch, '[profiles.mine]\nkey_env = "WLT_TEST_KEY"\naccess_tier = "paid"\n')
    monkeypatch.delenv("WLT_TEST_KEY", raising=False)
    atlas = Atlas()
    res = D.run_doctor(transport=atlas.transport)
    assert (res.outcome, res.exit_code) == ("no key, endpoints reachable", 3)
    assert len(atlas.seen) == 1
    assert res.lines[-1] == ("next step: set WLT_TEST_KEY in your shell to your paid World Labs key, then run E0: "
                             "python -X utf8 -m gigasplat doctor --profile mine")


def test_no_network():
    res = D.run_doctor(transport=Atlas(fail="/health").transport)
    assert (res.outcome, res.exit_code) == ("no network", 1)
    assert "ConnectError" in "\n".join(res.lines)
