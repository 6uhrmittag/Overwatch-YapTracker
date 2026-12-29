"""Read chat aloud (#982), step 1: the voice's download, its own process and the service that
keeps them in step. No real model and no loudspeaker here: a fake engine, the silent player, and
a local server for the download. The process is spawned, as on Windows."""

import hashlib
import io
import json
import os
import tarfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from yaptracker import config
from yaptracker.update_download import CDN
from yaptracker.voice import ahead, characters, heroes, model
from yaptracker.voice.child import PAUSE_S, VoiceChild
from yaptracker.voice.engine import GAP_S, LEAD_S, LOUDEST, TAIL_S, wav
from yaptracker.voice.model import FILES, NAME, URL, VoiceModel
from yaptracker.voice.model import allowed as real_allowed  # before conftest swaps it
from yaptracker.voice.service import BROKEN, GAVE_UP, TRY_IT, ReadAloud

WAIT_S = 60  # generous: CI runners are loaded


def wait_for(done, what: str):
    end = time.monotonic() + WAIT_S
    while time.monotonic() < end:
        found = done()
        if found:
            return found
        time.sleep(0.01)
    raise AssertionError(f"never happened: {what}")


# The download ------------------------------------------------------------------------------


def test_only_the_voices_own_url_and_githubs_cdn():
    assert not model.allowed(URL)  # conftest's stand-in: refuses everything
    assert real_allowed(URL)
    assert not real_allowed(URL.replace("https:", "http:"))
    assert not real_allowed(URL + "?x=1") and not real_allowed(URL.replace(NAME, "other"))
    assert not real_allowed("https://github.com/k2-fsa/sherpa-onnx/releases/download/x/y.tar.bz2")
    assert not real_allowed(f"https://{CDN[0]}/file")  # the CDN only as a redirect's target
    assert real_allowed(f"https://{CDN[0]}/signed?x=1", True)
    assert not real_allowed("https://example.com/voice.tar.bz2", True)
    assert not real_allowed(f"http://{CDN[1]}/signed", True)


def archive(names=FILES + ("LICENSE", "README.md"), extra=()) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:bz2") as tar:
        for name in names:
            data = f"this is {name}".encode()
            info = tarfile.TarInfo(f"{NAME}/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for info, data in extra:
            tar.addfile(info, io.BytesIO(data) if data is not None else None)
    return out.getvalue()


def test_unpacking_takes_only_the_files_it_knows(tmp_path):
    outside = tarfile.TarInfo("../../outside.txt")
    outside.size = 3
    link = tarfile.TarInfo(f"{NAME}/voice.bin.lnk")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
    packed = tmp_path / "voice.tar.bz2"
    packed.write_bytes(archive(extra=[(outside, b"bad"), (link, None)]))
    target = tmp_path / "voice" / "supertonic-3"
    model.unpack(packed, target)
    assert sorted(p.name for p in target.iterdir()) == sorted(FILES + ("LICENSE",))
    assert (target / "tts.json").read_text() == "this is tts.json"
    assert [p.name for p in target.parent.iterdir()] == ["supertonic-3"]  # no folder left over
    assert not (tmp_path / "outside.txt").exists() and model.installed(target)


def test_an_archive_with_a_file_missing_leaves_nothing(tmp_path):
    packed = tmp_path / "voice.tar.bz2"
    packed.write_bytes(archive(names=FILES[:-1]))
    target = tmp_path / "voice" / "supertonic-3"
    with pytest.raises(tarfile.TarError, match="missing"):
        model.unpack(packed, target)
    assert list(target.parent.iterdir()) == [] and not model.installed(target)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.asked.append(self.path)
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.server.data)))
        self.end_headers()
        self.wfile.write(self.server.data)


@pytest.fixture
def server():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.daemon_threads = True
    s.data, s.asked = archive(), []
    s.url = f"http://127.0.0.1:{s.server_address[1]}/voice.tar.bz2"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def a_model(server, tmp_path, sha256=None, **options) -> VoiceModel:
    digest = hashlib.sha256(server.data).hexdigest() if sha256 is None else sha256
    return VoiceModel(lambda: tmp_path / "voice", server.url, len(server.data), digest,
                      allow=lambda url, redirect=False: True, **options)  # fmt: skip


def test_the_voice_is_downloaded_checked_unpacked_and_deleted_again(server, tmp_path):
    changed = []
    voice = a_model(server, tmp_path)
    voice.on_change = lambda: changed.append(voice.state)
    assert voice.state == "missing" and not server.asked  # nothing before the click
    voice.begin()
    assert voice.wait(WAIT_S) and voice.state == "ready" and voice.problem is None
    assert changed == ["ready"]
    assert [p.name for p in (tmp_path / "voice").iterdir()] == ["supertonic-3"]  # no archive left
    assert model.size_on_disk(voice.path) > 0
    assert voice.delete() and voice.state == "missing" and not voice.path.exists()
    assert changed == ["ready", "missing"]


def test_a_file_with_another_hash_is_never_unpacked(server, tmp_path):
    voice = a_model(server, tmp_path, sha256="0" * 64)
    voice.begin()
    assert voice.wait(WAIT_S) and voice.state == "missing"
    assert voice.problem == "The download failed: the file isn't the one GitHub lists."
    assert list((tmp_path / "voice").iterdir()) == []


def test_tests_never_reach_github(tmp_path):
    voice = VoiceModel(lambda: tmp_path / "voice")  # the real URL, as the app makes it
    voice.begin()
    assert voice.wait(WAIT_S) and voice.state == "missing"
    assert voice.problem == "The download failed: the download isn't on GitHub."


# The sound ---------------------------------------------------------------------------------


def samples(sound: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(sound)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), "<i2"), file.getframerate()


def test_every_line_is_as_loud_and_the_volume_is_in_the_samples():
    quiet = np.sin(np.linspace(0, 60, 4410)).astype(np.float32) * 0.2
    full, rate = samples(wav(quiet, 44100, 1.0))
    assert rate == 44100 and len(full) == 4410
    assert abs(int(np.abs(full).max()) - int(LOUDEST * 32767)) <= 2
    half, _ = samples(wav(quiet, 44100, 0.5))
    assert abs(int(np.abs(half).max()) - int(LOUDEST * 32767 / 2)) <= 2
    assert not samples(wav(quiet, 44100, 0.0))[0].any()
    assert not samples(wav(np.zeros(100, np.float32), 44100, 1.0))[0].any()  # silence stays


# The process -------------------------------------------------------------------------------


class FakeEngine:
    rate = 8000

    def say(self, text, lang="en", voice=0, speed=1.1, steps=8, seed=0):
        if text == "die":
            os._exit(3)
        if text == "fail":
            raise ValueError("bad text")
        if text == "slow":
            time.sleep(6.0)  # the PC has no core for it: time goes by, no work is done
        seconds = {"long": 30.0, "four seconds": 4.0, "...": 0.0}.get(text, 0.05)
        return np.full(int(seconds * self.rate), 0.5, np.float32)


def make_engine(folder):  # module level: the spawned child imports it by name
    if "broken" in str(folder):
        raise FileNotFoundError("voice.bin")
    return FakeEngine()


def make_output():
    from yaptracker.voice.stream import SilentOutput

    return SilentOutput(seconds=30.0)


ASKED = "YAPTRACKER_TEST_ASKED"  # a file: what the fake OpenRouter was asked, a line each
ONLINE = ("inworld/inworld-tts-2-flash", "Chip")


class FakeAnswer:
    """As online.Answer: sound in pieces cut in the middle of samples."""

    rate, first_s, anew = 24000, 0.2, False

    def __init__(self, seconds):
        self.pieces = self
        self.whole = False
        self._sound = bytes(2 * int(seconds * self.rate))

    def __iter__(self):
        for at in range(0, len(self._sound), 4097):
            yield self._sound[at : at + 4097]
        self.whole = True

    def close(self):
        pass


class FakeSpeech:
    """OpenRouter for the voice's process: writes down what it was asked, and answers by the
    words."""

    def ask(self, key, model, voice, text, speed=1.1):
        from yaptracker.voice import online

        with open(os.environ[ASKED], "a", encoding="utf-8") as file:
            file.write(json.dumps([key, model, voice, text, speed]) + "\n")
        if "late" in text:
            raise online.Late("no sound within 1.5 s", True)
        if "refused" in text:
            raise online.Failed("OpenRouter didn't accept the key", False)
        return FakeAnswer(30.0 if "endless" in text else 0.2)

    def warm(self):
        pass

    def close(self):
        pass


def make_speech():
    return FakeSpeech()


@pytest.fixture
def online_child(tmp_path, heard, monkeypatch):
    """A voice's process with a fake OpenRouter; `asked()` reads what that one was asked."""
    file = tmp_path / "asked.jsonl"
    file.write_text("")
    monkeypatch.setenv(ASKED, str(file))  # the spawned process gets it with the environment
    child = VoiceChild(tmp_path / "voice", heard, heard.gone.append, make_engine, make_output,
                       make_speech=make_speech)  # fmt: skip
    child.asked = lambda: [json.loads(line) for line in file.read_text().splitlines()]
    child.start()
    yield child
    child.stop()


def online_event(heard, job):
    return next(e for e in heard.events if e[0] == "online" and e[1] == job)


class Heard:
    def __init__(self):
        self.events, self.gone = [], []

    def __call__(self, *event):
        self.events.append(event)

    def kinds(self, job=None):
        return [e[0] for e in self.events if job is None or (len(e) > 1 and e[1] == job)]


@pytest.fixture
def heard():
    return Heard()


@pytest.fixture
def child(tmp_path, heard):
    child = VoiceChild(tmp_path / "voice", heard, heard.gone.append, make_engine, make_output)
    child.start()
    yield child
    child.stop()


def say(child, text):
    return child.say(text, "en", 0, 1.1, 0.8, 8)


def test_a_line_is_made_and_played_in_another_process(child, heard):
    job = say(child, "gg")
    wait_for(lambda: "done" in heard.kinds(job), "the line was spoken")
    assert heard.events[0][0] == "ready" and child.pid not in (None, os.getpid())
    playing = next(e for e in heard.events if e[0] == "playing")
    # seconds of sound: the 0.05 s the engine made, a moment of silence before and after
    assert playing[1] == job and playing[5] == pytest.approx(0.05 + LEAD_S + TAIL_S)
    assert heard.events[-1][:3] == ("done", job, True)
    assert child.cpu_s > 0 and child.alive and heard.gone == []


def test_hush_cuts_the_line_at_once_and_forgets_the_ones_waiting(child, heard):
    long, next_one, third = say(child, "long"), say(child, "gg"), say(child, "gg")
    wait_for(lambda: "playing" in heard.kinds(long), "the long line sounds")
    # Since #986 the second line is made meanwhile and waits finished, the third behind it.
    # The moment only makes that state likely; the test holds in either order.
    time.sleep(0.5)
    started = time.monotonic()
    child.hush()
    wait_for(lambda: "skipped" in heard.kinds(third), "the waiting lines are dropped")
    wait_for(lambda: "done" in heard.kinds(long), "the cut line's end is told")
    assert [e[0] for e in heard.events if e[0] == "playing"] == ["playing"]  # only the long one
    assert time.monotonic() - started < 20  # not the 30 s the line lasts
    assert ("done", long, False) in [e[:3] for e in heard.events]
    assert heard.kinds(next_one) == ["skipped"] and "playing" not in heard.kinds(third)
    after = say(child, "gg")  # and the voice goes on with what comes after
    wait_for(lambda: "done" in heard.kinds(after), "a line after the hush")


def test_the_next_line_is_made_while_this_one_still_sounds(child, heard):
    """#986: making a line takes about as long as a short line lasts."""
    first, second = say(child, "four seconds"), say(child, "gg")
    wait_for(lambda: "done" in heard.kinds(second), "both lines were spoken")
    playing = {e[1]: e for e in heard.events if e[0] == "playing"}
    assert playing[second][2] < 3.0  # s from asked to the start of making: not after the 4 s
    kinds = [(e[0], e[1]) for e in heard.events if e[0] in ("playing", "done")]
    assert kinds == [("playing", first), ("done", first), ("playing", second), ("done", second)]
    assert heard.events[-1][3] > 0  # its memory, for the log


def test_a_line_that_took_too_long_to_make_is_dropped(tmp_path, heard):
    """#998: beside a match a line took 40 s to make and was read half a minute late."""
    child = VoiceChild(tmp_path / "voice", heard, heard.gone.append, make_engine, make_output,
                       late_s=3.0)  # fmt: skip
    child.start()
    try:
        slow = say(child, "slow")
        wait_for(lambda: "skipped" in heard.kinds(slow), "the slow line is dropped")
        fine = say(child, "gg")
        wait_for(lambda: "done" in heard.kinds(fine), "the line after it")
        assert [e[2] for e in heard.events if e[:2] == ("skipped", slow)] == ["too late"]
        assert "playing" not in heard.kinds(slow)
    finally:
        child.stop()


def test_nothing_to_say_and_a_failed_line_are_skipped_not_fatal(child, heard):
    empty, failed, fine = say(child, "..."), say(child, "fail"), say(child, "gg")
    wait_for(lambda: "done" in heard.kinds(fine), "the line after them")
    assert [e[2] for e in heard.events if e[:2] == ("skipped", empty)] == ["nothing to say"]
    assert "ValueError" in next(e[2] for e in heard.events if e[:2] == ("skipped", failed))


def test_a_process_that_dies_is_said_once_and_a_stopped_one_never(child, heard, tmp_path):
    say(child, "die")
    wait_for(lambda: heard.gone, "the parent hears that it died")
    assert heard.gone == ["exit code 3"] and not child.alive
    quiet = Heard()
    second = VoiceChild(tmp_path / "voice", quiet, quiet.gone.append, make_engine, make_output)
    second.start()
    wait_for(lambda: quiet.kinds() == ["ready"], "the second one is up")
    process = second._process
    second.stop()
    wait_for(lambda: not process.is_alive(), "the stopped process is gone")
    time.sleep(0.2)
    assert quiet.gone == [] and say(second, "gg") is None


def test_stop_ends_the_process_in_the_middle_of_a_line(child, heard):
    long = say(child, "long")
    wait_for(lambda: "playing" in heard.kinds(long), "the long line sounds")
    process = child._process
    child.stop()
    wait_for(lambda: not process.is_alive(), "the process ends, not the 30 s line")


def test_a_model_that_cant_be_loaded_is_said(tmp_path, heard):
    child = VoiceChild(tmp_path / "broken", heard, heard.gone.append, make_engine, make_output)
    child.start()
    try:
        wait_for(lambda: heard.events, "an answer")
        assert heard.events[0] == ("broken", "FileNotFoundError: voice.bin")
    finally:
        child.stop()


# The service -------------------------------------------------------------------------------


class FakeChild:
    made: list = []

    def __init__(self, folder):
        self.folder, self.said, self.hushed, self.stopped, self.cpu_s = folder, [], 0, False, 0.0
        self.pid, self.fail = 4711, False
        FakeChild.made.append(self)

    def start(self):
        if FakeChild.cant_start:
            raise OSError("CreateProcess failed")

    def say(self, *line):
        self.said.append(line)
        return len(self.said)

    def hush(self):
        self.hushed += 1

    def ahead(self, *plan):
        self.said.append(("ahead", *plan))

    def key(self, key):
        self.keys = [*getattr(self, "keys", []), key]

    def rest(self, yes):
        self.said.append(("rest", yes))

    def stop(self):
        self.stopped = True


@pytest.fixture
def service(tmp_path):
    FakeChild.made, FakeChild.cant_start = [], False
    voice = VoiceModel(lambda: tmp_path / "voice")
    return ReadAloud(voice, FakeChild)


def put_voice_on_disk(service):
    service.model.path.mkdir(parents=True)
    for name in FILES:
        (service.model.path / name).write_text("x")


def test_off_means_no_process_and_on_needs_the_voice_on_disk(service):
    service.sync()
    assert not service.running and FakeChild.made == []  # off by default
    service.switch(True)
    assert config.read_aloud() and FakeChild.made == []  # on, but no voice yet
    put_voice_on_disk(service)
    service.model.on_change()  # as the download says when it's unpacked
    assert service.running and len(FakeChild.made) == 1
    assert FakeChild.made[0].folder == service.model.path
    service.switch(False)
    assert not service.running and FakeChild.made[0].stopped and not config.read_aloud()


def test_a_process_that_dies_is_started_once_more_then_the_switch_goes_off(service):
    put_voice_on_disk(service)
    service.switch(True)
    first = FakeChild.made[0]
    first.on_gone("exit code 1")
    assert service.running and len(FakeChild.made) == 2 and service.problem is None
    first.on_gone("exit code 1")  # the old one again: nothing to do with the new one
    assert len(FakeChild.made) == 2 and service.running
    FakeChild.made[1].on_gone("exit code 1")
    assert not service.running and not config.read_aloud() and service.problem == GAVE_UP
    service.switch(True)  # the user's click: a fresh start, with one restart again
    assert service.running and service.problem is None
    FakeChild.made[2].on_gone("exit code 1")
    assert service.running and len(FakeChild.made) == 4


def test_a_voice_that_cant_load_or_start_switches_off_with_the_reason(service):
    put_voice_on_disk(service)
    service.switch(True)
    FakeChild.made[0].on_event("broken", "FileNotFoundError: voice.bin")
    assert not service.running and not config.read_aloud() and service.problem == BROKEN
    assert FakeChild.made[0].stopped
    FakeChild.cant_start = True
    service.switch(True)
    assert not service.running and not config.read_aloud() and "couldn't start" in service.problem


def test_try_it_stops_what_sounds_and_uses_the_settings(service):
    assert service.try_it(3) is False  # off: nothing speaks
    put_voice_on_disk(service)
    config.save_read_aloud_volume(40)
    config.save_read_aloud_speed(1.3)
    service.switch(True)
    child = FakeChild.made[0]
    child.on_event("ready", 1.2, 300.0, 1.0)
    assert service.ready and service.try_it(3)
    assert child.hushed == 1 and child.said == [(TRY_IT, "en", 3, 1.3, 0.4, 6, None, 0)]
    heard = []
    service.listeners.append(lambda *event: heard.append(event))
    child.on_event("playing", 1, 0.0, 0.9, 0.8, 3.1)
    child.on_event("done", 1, True, 310.0, 2.0)
    assert [e[0] for e in heard] == ["playing", "done"]


def test_delete_ends_the_process_before_the_files_go(service):
    put_voice_on_disk(service)
    service.switch(True)
    child = FakeChild.made[0]
    assert service.delete_voice()
    assert child.stopped and not service.running and service.model.state == "missing"
    assert config.read_aloud()  # the switch is the user's: a new download speaks again


def test_a_voice_that_cant_be_deleted_goes_on_speaking(service, monkeypatch):
    """Review: the process was ended first, and a failed delete left the voice silent."""
    from pathlib import Path

    put_voice_on_disk(service)
    service.switch(True)

    def held(self, target):
        raise PermissionError("a file is in use")

    monkeypatch.setattr(Path, "rename", held)
    assert not service.delete_voice()
    assert service.model.state == "ready" and "couldn't be deleted" in service.model.problem
    assert service.running and len(FakeChild.made) == 2  # a new process: it speaks again


def test_the_voices_cpu_never_slows_the_chat_reader(monkeypatch):
    """Review: the reader reads less often when "the app" is above its CPU goal."""
    from yaptracker import cpu_parts

    before = cpu_parts.app_cpu()
    monkeypatch.setattr(cpu_parts, "others", lambda: 1000.0)
    assert cpu_parts.app_cpu() - before < 500  # what the reader gates on: without the voice
    assert cpu_parts.whole_cpu() - before >= 1000  # the once-a-minute line: with it


def test_the_settings_keep_to_what_makes_sense():
    assert not config.read_aloud()
    assert config.read_aloud_voices() == (0, 1, 3, 5, 6, 8, 9)  # Marv's picks
    config.save_read_aloud_voices({2, 9})
    assert config.read_aloud_voices() == (2, 9)
    config.save_read_aloud_voices(set())  # never none
    assert config.read_aloud_voices() == (0, 1, 3, 5, 6, 8, 9)
    assert config.read_aloud_volume() == 80 and config.read_aloud_speed() == 1.1
    config.save_read_aloud_volume(250)
    config.save_read_aloud_speed(7.0)
    assert config.read_aloud_volume() == 100 and config.read_aloud_speed() == 1.1


def test_every_line_says_when_it_really_ended_and_why_it_was_cut(child, heard):
    """#1078: "done" comes when the sound output is done with the line's last sample, with
    how long it sounded, why it was cut and the pause before it."""
    whole = say(child, "gg")
    wait_for(lambda: "done" in heard.kinds(whole), "the line was spoken")
    kind, job, ended_whole, mb, sound_s, why, pause_s, cpu = next(
        e for e in heard.events if e[0] == "done")  # fmt: skip
    assert (job, ended_whole, why, pause_s) == (whole, True, "", 0.0)  # the first: no pause
    assert sound_s > 0.05 and mb > 0 and cpu > 0
    long = say(child, "long")
    wait_for(lambda: "playing" in heard.kinds(long), "the long line sounds")
    child.hush()
    wait_for(lambda: "done" in heard.kinds(long), "the cut line's end is told")
    cut = next(e for e in heard.events if e[0] == "done" and e[1] == long)
    assert cut[2] is False and cut[5] == "hushed" and cut[4] < 20  # not its 30 s


def test_a_pause_between_two_lines_longer_when_another_person_speaks(tmp_path):
    """#1078: only what is missing of the pause is waited for, only right after a line, and a
    hush ends it. A line after a quiet moment starts at once."""
    from yaptracker.voice import child as process
    from yaptracker.voice.engine import LEAD_S

    server = process._Server(None, None, tmp_path, make_engine, make_output)
    made = process._Made(bytes(2000), 8000, LEAD_S, 0.3)

    def pause(who, sound=made, ago=0.0, by=7, tail=0.0):
        server._ended, server._ended_who = time.monotonic() - ago, by
        server._ended_tail = tail
        return server._pause(server._round, who, sound)

    assert pause(7, ago=5.0) == (0.0, False)  # a quiet moment: at once, the output asleep
    server._ended = None
    assert server._pause(server._round, 7, made) == (0.0, False)  # the very first line
    same, awake = pause(7)
    assert awake and process.SAME_PAUSE_S - 0.01 <= same < process.PAUSE_S
    other, _ = pause(8)
    assert process.PAUSE_S - 0.01 <= other < 5.0
    unknown, _ = pause(0, by=0)  # nobody known (Try it): never "the same person"
    assert unknown >= process.PAUSE_S - 0.01
    counted, _ = pause(8, tail=0.1)  # the silence the line before ended in counts
    assert process.PAUSE_S - 0.1 - 0.01 <= counted < other + 0.2
    asleep, awake = pause(8, ago=process.AWAKE_S + 0.1)  # past the pause: nothing to wait
    assert asleep < 0.1 and not awake
    server._round += 1  # a hush
    began = time.monotonic()
    server._ended, server._ended_who, server._ended_tail = time.monotonic() + 30, 7, 0.0
    server._pause(server._round - 1, 8, made)
    assert time.monotonic() - began < 5.0


def test_lines_made_here_and_online_lines_come_out_one_after_the_other(online_child, heard):
    """#1078: one sound thread and one output for both kinds: a line begins after the one
    before it ended, whatever made it."""
    online_child.key("sk-test")
    jobs = []
    for index in range(10):
        by = ONLINE if index % 2 else None
        jobs.append(online_child.say(f"line number {index} of ten", "en", 0, 1.1, 0.8, 8, by,
                                     index % 3 + 1))  # fmt: skip
    wait_for(lambda: "done" in heard.kinds(jobs[-1]), "all ten were spoken")
    order = [(e[0], e[1]) for e in heard.events if e[0] in ("playing", "done")]
    assert order == [pair for job in jobs for pair in (("playing", job), ("done", job))]
    assert all(e[2] for e in heard.events if e[0] == "done")  # each one whole
    # The same person going on, made here or online: the short pause. The output of these
    # tests ends a sound at once, so what was waited is the whole pause.
    same = online_child.say("and once more", "en", 0, 1.1, 0.8, 8, ONLINE, 7)
    wait_for(lambda: "done" in heard.kinds(same), "a line by somebody new")
    again = online_child.say("the same person goes on", "en", 0, 1.1, 0.8, 8, ONLINE, 7)
    wait_for(lambda: "done" in heard.kinds(again), "the same person's next line")
    done = {e[1]: e for e in heard.events if e[0] == "done"}
    assert done[again][6] < PAUSE_S - 0.1  # an online line knows who speaks as well


def test_the_same_words_by_the_same_voice_are_made_once(child, heard):
    """#1024: "good game" comes every match; the second time its sound is there already."""
    first = child.say("good game", "en", 3, 1.1, 0.8, 8)
    again = child.say("Good game!", "en", 3, 1.1, 0.5, 8)  # other case, sign and volume
    other = child.say("good game", "en", 4, 1.1, 0.8, 8)  # another voice: another sound
    wait_for(lambda: "done" in heard.kinds(other), "all three were spoken")
    playing = {e[1]: e for e in heard.events if e[0] == "playing"}
    assert [playing[job][6] for job in (first, again, other)] == [(0, 1), (1, 1), (0, 1)]
    assert playing[again][5] == playing[first][5]  # the same sound


def test_sounds_kept_are_the_newest_and_never_the_long_ones():
    from yaptracker.voice.cache import Sounds, key_of

    assert key_of("GG  wp!", "EN", 3, 1.1, 8) == key_of("gg wp", "en", 3, 1.1, 8)
    assert key_of("gg?", "en", 3, 1.1, 8) != key_of("gg", "en", 3, 1.1, 8)  # a question
    assert key_of("gg", "en", 3, 1.1, 8) != key_of("gg", "en", 3, 1.3, 8)  # another speed
    assert key_of("in Maßen", "de", 3, 1.1, 8) != key_of("in Massen", "de", 3, 1.1, 8)
    sounds = Sounds(rate=100, kept_s=3.0, longest_s=1.5)
    one, two = np.full(100, 0.5, np.float32), np.full(100, -0.25, np.float32)
    sounds.put("a", one)
    sounds.put("b", two)
    sounds.put("long", np.zeros(200, np.float32))  # too long to come again
    sounds.put("nothing", np.zeros(0, np.float32))
    assert len(sounds) == 2 and sounds.get("long") is None
    assert np.allclose(sounds.get("a"), one, atol=1e-4)  # used: "b" is the oldest now
    sounds.put("c", one)
    sounds.put("d", one)
    assert sounds.get("b") is None and sounds.get("a") is not None and len(sounds) == 3
    sounds.put("loud", np.array([0.5, -2.0, 1.0], np.float32))  # brought down, not clipped
    assert np.allclose(sounds.get("loud"), [0.25, -1.0, 0.5], atol=1e-4)


def test_the_name_is_a_sound_of_its_own_before_the_line(child, heard):
    """#1028: "Noodle says" + "good game" are two sounds, so "good game" is kept for everybody."""

    def spoken(text):
        job = child.say(text, "en", 3, 1.1, 0.8, 8)
        wait_for(lambda: "done" in heard.kinds(job), f"{text} was spoken")
        return next(e for e in heard.events if e[0] == "playing" and e[1] == job)

    # A name nobody said yet: one sound with the line, as before, so the line isn't later for
    # it. The name alone is made right after, while nobody waits.
    line = "good game everyone"
    assert spoken(("Noodle says", line))[6] == (0, 1)
    plain = spoken(line)
    assert plain[6] == (0, 1)  # the line alone was never made
    wait_for(lambda: spoken(("Noodle says", line))[6] == (2, 2), "name and line are kept")
    again = spoken(("Noodle says", line))
    assert again[5] > plain[5]  # the name and a gap in front
    nothing = child.say(("Noodle says", "..."), "en", 3, 1.1, 0.8, 8)  # a name before nothing
    wait_for(lambda: "skipped" in heard.kinds(nothing), "a name alone is not spoken")
    assert heard.kinds(nothing) == ["skipped"]  # the name never began to sound (#1035)


def test_a_short_line_is_never_one_sound_with_its_name(child, heard):
    """#1037: "hii" right after a new speaker's name was squeezed away in one sound."""
    job = child.say(("Pickle says", "hii"), "en", 3, 1.1, 0.8, 6)
    wait_for(lambda: "done" in heard.kinds(job), "the line was spoken")
    playing = next(e for e in heard.events if e[0] == "playing" and e[1] == job)
    assert playing[6] == (0, 2)  # two sounds, both made now
    assert playing[5] == pytest.approx(0.05 + GAP_S + 0.05 + LEAD_S + TAIL_S)
    again = child.say("hii", "en", 3, 1.1, 0.8, 6)  # and the word alone is kept for everybody
    wait_for(lambda: "done" in heard.kinds(again), "the word was spoken")
    assert next(e for e in heard.events if e[0] == "playing" and e[1] == again)[6] == (1, 1)


def test_a_name_made_before_sounds_while_its_line_is_made(child, heard):
    """#1035: "Noodle says" is there, the line isn't: the name starts at once, the line follows."""

    def spoken(text):
        job = child.say(text, "en", 3, 1.1, 0.8, 8)
        wait_for(lambda: {"done", "skipped"} & set(heard.kinds(job)), f"{text} is through")
        return job, [e for e in heard.events if len(e) > 1 and e[1] == job]

    spoken("Noodle says")  # the name's sound is kept, and how long a line takes is known
    job, events = spoken(("Noodle says", "a line nobody said before"))
    assert [e[0] for e in events] == ["playing", "joined", "done"]
    assert events[0][6] == (1, 2, "name first") and events[0][3] == 0.0  # nothing made yet
    assert events[1][5] == pytest.approx(0.05 + TAIL_S)  # the line alone, no lead before it
    assert spoken(("Noodle says", "a line nobody said before"))[1][0][6] == (2, 2)  # kept now
    job, events = spoken(("Noodle says", "fail"))  # the name sounded, the line never came
    assert [e[0] for e in events] == ["playing", "skipped"] and "bad text" in events[1][2]
    assert [e[0] for e in spoken("gg")[1]] == ["playing", "done"]  # the voice goes on
    # A hush while the line after a name is still made: silence at once, nothing waits for it.
    slow = child.say(("Noodle says", "slow"), "en", 3, 1.1, 0.8, 8)  # 6 s to make
    wait_for(lambda: "playing" in heard.kinds(slow), "the name sounds")
    time.sleep(0.3)  # the name (0.05 s) is over, its line is still made
    started = time.monotonic()
    child.hush()
    wait_for(lambda: "skipped" in heard.kinds(slow), "the line is given up")
    assert time.monotonic() - started < 2.0 and "joined" not in heard.kinds(slow)


def test_the_silence_around_a_sound_is_cut_and_parts_are_joined():
    from yaptracker.voice.engine import EDGE_S, GAP_S, joined, trimmed

    rate = 1000
    word = np.concatenate([np.zeros(300), np.full(200, 0.4), np.zeros(300)]).astype(np.float32)
    cut = trimmed(word, rate)
    assert len(cut) == 200 + 2 * int(EDGE_S * rate) and cut.max() == pytest.approx(1.0)
    assert len(trimmed(np.zeros(500, np.float32), rate)) == 0  # nothing in it
    assert len(trimmed(word * 0.01, rate)) == 0  # a faint hum is no speech: never made loud
    assert len(trimmed(word[:0], rate)) == 0
    both = joined([cut, cut], rate)
    silence = sum(int(seconds * rate) for seconds in (LEAD_S, GAP_S, TAIL_S))
    assert len(both) == 2 * len(cut) + silence
    assert len(joined([], rate)) == 0 and len(joined([cut[:0]], rate)) == 0


def test_common_phrases_are_made_ahead_outside_a_match_and_kept_on_disk(tmp_path, heard):
    """#1030: "good game" is ready from the first match on, for every ticked voice."""
    ready = tmp_path / "ready"
    ready.mkdir()
    (ready / "0123.npy").write_bytes(b"of a voice that is no longer ticked")
    items = [("good game", "en", 3), ("good game", "en", 5), ("...", "en", 3)]

    def aheads():
        return [e for e in heard.events if e[0] == "ahead"]

    child = VoiceChild(tmp_path / "voice", heard, heard.gone.append, make_engine, make_output)
    child.start()
    try:
        child.ahead(ready, items, 1.1, 8)
        wait_for(lambda: aheads(), "the list was read")
        assert aheads()[0][1:4] == (0, 0, 3) and not (ready / "0123.npy").exists()
        time.sleep(1.5)  # a match runs (the start): nothing is made
        assert len(aheads()) == 1 and list(ready.glob("*.npy")) == []
        child.rest(False)
        wait_for(lambda: len(aheads()) == 2, "the list is through")
        assert aheads()[1][1:4] == (2, 2, 2)  # "..." has nothing to say: not waited for
        assert len(list(ready.glob("*.npy"))) == 2 and list(ready.glob("*.part")) == []
        job = child.say("Good game!", "en", 5, 1.1, 0.8, 8)
        wait_for(lambda: "done" in heard.kinds(job), "the line was spoken")
        assert next(e for e in heard.events if e[0] == "playing")[6] == (1, 1)  # made before
    finally:
        child.stop()
    heard.events.clear()
    again = VoiceChild(tmp_path / "voice", heard, heard.gone.append, make_engine, make_output)
    again.start()
    try:  # the next evening, in a match: read from disk, nothing to make
        again.ahead(ready, items[:2], 1.1, 8)
        wait_for(lambda: aheads(), "the list was read")
        assert aheads()[0][1:4] == (0, 2, 2)
        # Another speed and back (#1030 review): the files of the first list are swept by the
        # second, and the third must write them again, though the sounds are still in memory.
        again.ahead(ready, items[:2], 1.3, 8)
        again.rest(False)
        wait_for(lambda: len(aheads()) == 3, "the list at another speed is through")
        again.ahead(ready, items[:2], 1.1, 8)
        wait_for(lambda: len(aheads()) >= 4 and aheads()[-1][2] == 2, "back at the first speed")
        files = sorted(f.name for f in ready.glob("*.npy"))
        assert len(files) == 2
        (ready / files[0]).write_bytes(b"")  # a power cut left an empty file
    finally:
        again.stop()
    heard.events.clear()
    third = VoiceChild(tmp_path / "voice", heard, heard.gone.append, make_engine, make_output)
    third.start()
    try:  # the empty file is no reason to give up: that sound is made anew
        third.ahead(ready, items[:2], 1.1, 8)
        third.rest(False)
        wait_for(lambda: len(aheads()) == 2, "the broken one was made again")
        assert aheads()[0][1:4] == (0, 1, 2) and aheads()[1][1:4] == (1, 2, 2)
        assert all(f.stat().st_size > 0 for f in ready.glob("*.npy"))
        # a new speaker says a phrase that is ready: only the name is made, joined to it
        job = third.say(("Noodle says", "good game"), "en", 3, 1.1, 0.8, 8)
        wait_for(lambda: "done" in heard.kinds(job), "the line was spoken")
        assert next(e for e in heard.events if e[0] == "playing")[6] == (1, 2)
    finally:
        third.stop()


def test_the_service_has_phrases_made_only_outside_a_match(tmp_path):
    from yaptracker.voice import ahead

    FakeChild.made, FakeChild.cant_start = [], False
    match = {"runs": True}
    service = ReadAloud(VoiceModel(lambda: tmp_path / "voice"), FakeChild, lambda: match["runs"])
    put_voice_on_disk(service)
    service.switch(True)
    child = FakeChild.made[0]
    service.tick()
    assert child.said == []  # the model isn't loaded yet
    child.on_event("ready", 1.0, 300.0, 0.5)
    service.tick()
    service.tick()
    plan, rest = child.said
    assert plan[:2] == ("ahead", tmp_path / "voice" / "ready") and rest == ("rest", True)
    voices = config.read_aloud_voices()
    assert plan[2] == ahead.phrases(voices) and ("good game", "en", voices[0]) in plan[2]
    assert len(plan[2]) == len(set(plan[2])) and all(words for words, _, _ in plan[2])
    match["runs"] = False
    service.tick()
    assert child.said[2:] == []  # the match just ended: its last lines go first
    service._calm = 0.0  # a minute later
    service.tick()
    assert child.said[2:] == [("rest", False)]
    config.save_read_aloud_voices(voices[:2])  # another choice of voices: a new list
    service.tick()
    assert child.said[3][0] == "ahead" and len(child.said[3][2]) < len(plan[2])
    (tmp_path / "voice" / "ready").mkdir()
    assert service.delete_voice() and not (tmp_path / "voice" / "ready").exists()


def test_the_common_phrases_are_made_ahead_for_a_heros_characters_too(service):
    put_voice_on_disk(service)
    service.switch(True)
    child = FakeChild.made[0]
    child.on_event("ready", 1.0, 300.0, 0.5)
    assert not config.read_aloud_hero()  # off by default
    service.tick()
    assert {voice for _, _, voice in child.said[0][2]} == set(config.read_aloud_voices())
    config.save_read_aloud_hero(True)
    service.tick()
    plan = next(said for said in child.said[1:] if said[0] == "ahead")
    assert {voice for _, _, voice in plan[2]} == {*config.read_aloud_voices(), *characters.IDS}
    assert plan[2] == ahead.phrases((*config.read_aloud_voices(), *heroes.USED))


# Online voices (#1032, #1052) --------------------------------------------------------------


def test_an_online_line_and_its_name_are_one_request_in_one_voice(online_child, heard):
    """#1077 (Marv, 2026-12-29: names may go online): "Noodle says" and the line go out as
    one text, so one voice says both, and nothing of it is made by the PC's voice."""
    online_child.key("sk-test")
    words = "this is quite a long line of chat for everybody"
    sent = f"Noodle says: {words}"
    job = online_child.say(("Noodle says", words), "en", 0, 1.1, 0.8, 8, ONLINE)
    wait_for(lambda: "done" in heard.kinds(job), "the online line was spoken")
    assert online_child.asked() == [["sk-test", *ONLINE, sent, 1.1]]
    # billed with its name
    assert online_event(heard, job) == ("online", job, "asked", "", True, len(sent), *ONLINE,
                                        0.2, False)  # fmt: skip
    assert heard.kinds(job) == ["online", "playing", "done"]
    playing = next(e for e in heard.events if e[0] == "playing" and e[1] == job)
    assert playing[6] == (0, 1, "online")
    assert ("done", job, True) in [e[:3] for e in heard.events]
    again = online_child.say(("Noodle says", words), "en", 0, 1.1, 0.8, 8, ONLINE)
    alone = online_child.say(words, "en", 0, 1.1, 0.8, 8, ONLINE)
    wait_for(lambda: "done" in heard.kinds(alone), "the line without its name")
    assert online_event(heard, again)[2] == "kept"  # kept with its name
    playing = next(e for e in heard.events if e[0] == "playing" and e[1] == again)
    assert playing[5] == pytest.approx(0.2)  # the answer's sound and no name made here before it
    assert online_event(heard, alone)[2] == "asked"  # without it, it is another sound


def test_an_online_line_said_again_costs_nothing(online_child, heard):
    online_child.key("sk-test")
    first = online_child.say("good game", "en", 0, 1.1, 0.8, 8, ONLINE)
    wait_for(lambda: "done" in heard.kinds(first), "the first time")
    again = online_child.say("Good  Game!!", "en", 3, 1.1, 0.5, 8, ONLINE)  # another volume
    other = online_child.say("good game", "en", 0, 1.1, 0.8, 8, (ONLINE[0], "Pixie"))
    wait_for(lambda: "done" in heard.kinds(other), "the other voice")
    assert online_event(heard, first)[2] == "asked"
    assert online_event(heard, again)[2:5] == ("online", again, "kept", "", False)[2:]
    assert online_event(heard, other)[2] == "asked"  # kept for its model and voice
    assert [asked[2:4] for asked in online_child.asked()] == [["Chip", "good game"],
                                                              ["Pixie", "good game"]]  # fmt: skip


def test_the_pcs_voice_speaks_when_the_online_voice_cant(online_child, heard):
    no_key = online_child.say("no key yet", "en", 0, 1.1, 0.8, 8, ONLINE)
    wait_for(lambda: "done" in heard.kinds(no_key), "a line without a key")
    assert online_child.asked() == []  # nothing went out
    assert online_event(heard, no_key)[2:5] == ("failed", "no OpenRouter key", False)
    online_child.key("sk-test")
    late = online_child.say(("Noodle says", "a late line"), "en", 0, 1.1, 0.8, 8, ONLINE)
    refused = online_child.say("a refused line", "en", 0, 1.1, 0.8, 8, ONLINE)
    unknown = online_child.say("an unknown voice", "en", 0, 1.1, 0.8, 8, ("google/x", "Kore"))
    wait_for(lambda: "done" in heard.kinds(unknown), "all of them were spoken here")
    assert online_event(heard, late)[2:5] == ("failed", "no sound within 1.5 s", True)  # billed
    assert online_event(heard, refused)[2:5] == ("failed", "OpenRouter didn't accept the key",
                                                 False)  # fmt: skip
    assert online_event(heard, unknown)[2:5] == ("failed", "not a voice the app offers", False)
    for job in (no_key, late, refused, unknown):  # each one made and played by the PC's voice
        playing = next(e for e in heard.events if e[0] == "playing" and e[1] == job)
        assert "online" not in playing[6] and ("done", job, True) in [e[:3] for e in heard.events]
    assert [asked[3] for asked in online_child.asked()] == ["Noodle says: a late line",
                                                            "a refused line"]  # fmt: skip
    online_child.key("")  # switched off: nothing goes out any more
    off = online_child.say("after the switch", "en", 0, 1.1, 0.8, 8, ONLINE)
    wait_for(lambda: "done" in heard.kinds(off), "a line after the key was taken away")
    assert len(online_child.asked()) == 2


def test_hush_cuts_an_online_line_at_once(online_child, heard):
    online_child.key("sk-test")
    long = online_child.say("an endless online line", "en", 0, 1.1, 0.8, 8, ONLINE)
    waiting = online_child.say("the next one", "en", 0, 1.1, 0.8, 8, ONLINE)
    wait_for(lambda: "playing" in heard.kinds(long), "the long line sounds")
    started = time.monotonic()
    online_child.hush()
    wait_for(lambda: "done" in heard.kinds(long), "the cut line's end is told")
    wait_for(lambda: "skipped" in heard.kinds(waiting), "the waiting line is dropped")
    assert time.monotonic() - started < 20  # not the 30 s the line lasts
    assert ("done", long, False) in [e[:3] for e in heard.events]
    assert "playing" not in heard.kinds(waiting)
    after = online_child.say("and on it goes", "en", 0, 1.1, 0.8, 8, ONLINE)
    wait_for(lambda: "done" in heard.kinds(after), "a line after the hush")
    assert ("done", after, True) in [e[:3] for e in heard.events]


def test_a_name_without_a_line_never_goes_out_as_the_line(online_child, heard):
    """The process is the last gate: the line is taken by its place, not as "the last part
    that isn't empty" (the review's finding)."""
    online_child.key("sk-test")
    for words in (("Noodle says", ""), ("Noodle says", "   "), ""):
        job = online_child.say(words, "en", 0, 1.1, 0.8, 8, ONLINE)
        wait_for(lambda job=job: {"done", "skipped", "failed"} & set(heard.kinds(job)),
                 "the line without words was dealt with")  # fmt: skip
        assert online_event(heard, job)[2:5] == ("failed", "no line to speak", False)
    assert online_child.asked() == []


def test_the_first_online_line_of_a_new_process_finds_its_key(service):
    """The key goes down the pipe before the line, not only with the next tick: a line handed
    over while the model loads would fail with "no key" and count as a failure."""
    put_voice_on_disk(service)
    config.save_openrouter_key("sk-mine")
    config.save_read_aloud_online(True)
    service.switch(True)
    child = FakeChild.made[0]  # not ready yet, and no tick so far
    seen = []
    child.key = lambda key: seen.append(("key", key))
    say = child.say
    child.say = lambda *line: (seen.append(("say", line[0])), say(*line))[1]
    assert service.say("gg", "en", 2, online=ONLINE)
    assert seen == [("key", "sk-mine"), ("say", "gg")]
    service.say("wp", "en", 2, online=ONLINE)
    child.on_event("ready", 1.0, 300.0, 0.5)
    service.tick()
    assert [kind for kind, _ in seen] == ["key", "say", "say"]  # told once


def test_the_key_goes_to_the_process_only_while_online_voices_are_on(service):
    put_voice_on_disk(service)
    service.switch(True)
    child = FakeChild.made[0]
    child.on_event("ready", 1.0, 300.0, 0.5)
    config.save_openrouter_key("sk-mine")
    service.tick()
    assert not hasattr(child, "keys")  # a key alone: online voices are off
    config.save_read_aloud_online(True)
    service.tick()
    service.tick()
    assert child.keys == ["sk-mine"]  # once
    config.save_openrouter_key("sk-other")
    service.tick()
    config.save_read_aloud_online(False)
    service.tick()
    assert child.keys == ["sk-mine", "sk-other", ""]
    job = service.say("gg", "en", 2, "Noodle says", online=ONLINE)
    assert child.said[-1] == (("Noodle says", "gg"), "en", 2, 1.1, 0.8, 6, ONLINE, 0) and job


def test_three_online_lines_in_a_row_without_sound_pause_the_online_voices(service, caplog):
    put_voice_on_disk(service)
    service.switch(True)
    child = FakeChild.made[0]
    child.on_event("ready", 1.0, 300.0, 0.5)
    heard = []
    service.listeners.append(lambda *event: heard.append(event))

    def failed(job, why="no sound within 1.5 s", sent=True):
        child.on_event("online", job, "failed", why, sent, 9, *ONLINE, 0.0, False)

    with caplog.at_level("INFO"):
        failed(1)
        failed(2)
        child.on_event("online", 3, "asked", "", True, 9, *ONLINE, 0.31, False)  # one got through
        failed(4)
        failed(5)
        assert service.online_ok() and service.online_note == ""
        failed(6, "OpenRouter answered 500")
    assert not service.online_ok() and "5 minutes" in service.online_note
    assert service.online_trouble == "OpenRouter answered 500"
    service.say("gg", "en", 2, online=ONLINE)
    assert child.said[-1][-2] is None  # the PC's voice speaks it
    assert "line 3 online (Inworld Chip): first sound after 0.31 s on the kept connection" in (
        caplog.text)  # fmt: skip
    assert "line 6 not online (Inworld Chip): OpenRouter answered 500" in caplog.text
    assert "3 online lines in a row without sound" in caplog.text
    assert [event[0] for event in heard].count("online") == 6  # listeners hear every one
    service._online_again = 0.0  # five minutes later
    service.say("gg", "en", 2, online=ONLINE)
    assert child.said[-1][-2] == ONLINE and service.online_note == ""
