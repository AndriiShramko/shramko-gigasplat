import logging
import pickle

import pytest

from gigasplat.jobs import profiles as P

LITERAL = "wlt-LITERAL-secret-7f3a"
ENV_VALUE = "wlt-ENV-secret-91bc"

TOML = f"""
[profiles.main]
key_env = "GIGASPLAT_TEST_KEY"
access_tier = "paid"
default = true

[profiles.lab]
key = "{LITERAL}"
access_tier = "free"
"""


@pytest.fixture
def pfile(tmp_path, monkeypatch):
    f = tmp_path / "profiles.toml"
    f.write_text(TOML, encoding="utf-8")
    monkeypatch.setenv("GIGASPLAT_PROFILES", str(f))
    monkeypatch.setenv("GIGASPLAT_TEST_KEY", ENV_VALUE)
    return f


def test_key_absent_from_repr_str_format(pfile):
    profs = P.load_profiles()
    for prof in profs.values():
        key = prof.api_key()
        for text in (repr(prof), str(prof), repr(key), str(key), f"{key}", f"{prof}", repr(profs)):
            assert LITERAL not in text and ENV_VALUE not in text
    assert profs["lab"].api_key().reveal() == LITERAL
    assert profs["main"].api_key().reveal() == ENV_VALUE
    with pytest.raises(TypeError):
        pickle.dumps(profs["lab"].api_key())


def test_key_absent_from_logs(pfile, caplog):
    caplog.set_level(logging.DEBUG)
    prof = P.get_profile()
    logging.getLogger("test").info("using %r / %s", prof, prof.api_key())
    assert prof.name == "main"
    assert caplog.records, "loading should log something"
    assert LITERAL not in caplog.text and ENV_VALUE not in caplog.text


def test_errors_do_not_leak(tmp_path, monkeypatch):
    f = tmp_path / "p.toml"
    f.write_text(f'[profiles.x]\nkey = "{LITERAL}"\nkey_env = "V"\naccess_tier = "paid"\n', encoding="utf-8")
    with pytest.raises(P.ProfileError) as exc:
        P.load_profiles(f)
    assert LITERAL not in str(exc.value)
    monkeypatch.delenv("GIGASPLAT_TEST_KEY", raising=False)
    f.write_text('[profiles.y]\nkey_env = "GIGASPLAT_TEST_KEY"\naccess_tier = "free"\n', encoding="utf-8")
    with pytest.raises(P.ProfileError, match="not set"):
        P.load_profiles(f)["y"].api_key()


def test_validation(tmp_path):
    f = tmp_path / "p.toml"
    f.write_text('[profiles.a]\nkey_env = "A"\naccess_tier = "gold"\n', encoding="utf-8")
    with pytest.raises(P.ProfileError, match="access_tier"):
        P.load_profiles(f)
    f.write_text('[profiles.a]\nkey_env = "A"\naccess_tier = "paid"\npool = ["B"]\n', encoding="utf-8")
    with pytest.raises(P.ProfileError, match="unknown keys"):
        P.load_profiles(f)
    f.write_text('[profiles.a]\nkey_env = "A"\naccess_tier = "paid"\ndefault = true\n'
                 '[profiles.b]\nkey_env = "B"\naccess_tier = "paid"\ndefault = true\n', encoding="utf-8")
    with pytest.raises(P.ProfileError, match="default"):
        P.load_profiles(f)


def test_empty_profiles_from_guard():
    assert P.load_profiles() == {}
    with pytest.raises(P.ProfileError, match="no profile"):
        P.get_profile()
