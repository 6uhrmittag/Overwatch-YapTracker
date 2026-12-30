import pytest


@pytest.fixture(autouse=True)
def _isolated_data_dir(monkeypatch, tmp_path):
    """No test may read or write the real data folder (config, logs, database)."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    from yaptracker import config

    config.forget()  # config.json is kept in memory (#451); each test starts from its own file


@pytest.fixture(autouse=True)
def _tiktok_names_hidden(monkeypatch):
    """Every test starts like the app does: no names in the TikTok Lab's videos (#1110)."""
    from yaptracker.tiktok_lab import _state

    monkeypatch.setattr(_state, "_names", ["hidden"])


@pytest.fixture(autouse=True)
def _no_openrouter_model_list(monkeypatch):
    """No test asks OpenRouter for its model list (#584): it's offline here."""
    from yaptracker import ai_models

    def offline():
        raise OSError("no network in tests")

    monkeypatch.setattr(ai_models, "fetch_list", offline)


@pytest.fixture(autouse=True)
def _no_yapped_thread(monkeypatch):
    """No test's Live or Settings works out a real year in the background (#705): the banner
    would depend on the calendar. Tests of YAPPED's way in put their own Ready there."""
    from yaptracker.ui import yapped_entry
    from yaptracker.yapped import Quotes, Yapped
    from yaptracker.yapped_ready import Ready

    monkeypatch.setattr(
        yapped_entry, "ready", Ready(lambda db, year: (Yapped(year=year), Quotes()))
    )


@pytest.fixture(autouse=True)
def _no_openrouter_for_yapped(monkeypatch):
    """No test sends a year to OpenRouter (#705): the AI encore's own tests pass a fake sender."""
    from yaptracker import ai_translate

    def offline(req, timeout):
        raise OSError("no network in tests")

    monkeypatch.setattr(ai_translate, "_open", offline)


@pytest.fixture(autouse=True)
def _fresh_silly_lab(monkeypatch):
    """Every test starts with the Silly Lab's own AI memory empty (#902); its requests go through
    ai_translate._open, which is offline above."""
    from yaptracker.silly import _ai, _lab

    fresh = _ai.LabAI()
    monkeypatch.setattr(_ai, "lab_ai", fresh)
    monkeypatch.setattr(_lab, "lab_ai", fresh)


@pytest.fixture
def rig(monkeypatch):
    """A made-up evening for the Silly Lab's tests (#902), see silly_rig.py."""
    from silly_rig import Rig

    made = Rig(monkeypatch)
    yield made
    made.store.close()


@pytest.fixture(autouse=True)
def _no_voice_download(monkeypatch):
    """No test downloads the voice (#982): 129 MB from GitHub. Its own tests pass a local
    server's `allow`; everything else is refused before a connection is made."""
    from yaptracker.voice import model

    monkeypatch.setattr(model, "allowed", lambda url, redirect=False: False)


@pytest.fixture(autouse=True)
def _no_online_voice(monkeypatch):
    """No test asks OpenRouter for a voice (#1032): its own tests pass a fake connection."""
    from yaptracker.voice import online

    def refuse(timeout):
        raise AssertionError("a test tried to reach OpenRouter for a voice")

    monkeypatch.setattr(online, "connect", refuse)


@pytest.fixture
def midday(monkeypatch):
    """The clock stands at about 13:00 of today and runs on from there: a made-up evening of
    an hour or two never straddles the 05:00 cut between two days, whenever CI runs (#1067)."""
    import time
    from datetime import datetime

    real = time.time
    shift = datetime.now().replace(hour=13, minute=0, second=0).timestamp() - real()
    monkeypatch.setattr(time, "time", lambda: real() + shift)
