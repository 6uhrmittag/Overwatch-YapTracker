"""Update now's download (#773), against a local server that can stall, crawl and forget ranges."""

import contextlib
import hashlib
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from yaptracker.update_download import Download, _Part, allowed, clean

DATA = os.urandom(700_000)  # enough for four parts
WAIT_S = 60  # generous: CI runners are loaded


def ANYWHERE(url, redirect=False):  # the local server isn't GitHub
    return True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True  # or every answer waits ~40 ms for an ACK

    def log_message(self, *args):
        pass

    def do_GET(self):
        s = self.server
        asked = self.headers.get("Range")
        with s.lock:
            s.seen.append((self.path, asked))
            number = len(s.seen)
        if self.path == "/asset":  # like GitHub: the release's URL sends on to a signed one
            self.send_response(302)
            self.send_header("Location", "/signed")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/half":  # no ranges, no size, and it hangs up in the middle
            self.send_response(200)
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(s.data[: len(s.data) // 2])
            return
        if self.path == "/sized-half":  # says its size, then hangs up in the middle
            self.send_response(200)
            self.send_header("Content-Length", str(len(s.data)))
            self.end_headers()
            self.close_connection = True
            with contextlib.suppress(OSError):
                self.wfile.write(s.data[: len(s.data) // 2])
            return
        if self.path != "/signed":
            self.send_error(404)
            return
        data, first, status = s.data, 0, 200
        match = re.fullmatch(r"bytes=(\d+)-(\d*)", asked or "")
        probe = bool(match) and match[2] == "0"
        with s.lock:
            forget = s.forget_ranges and not probe and s.forget_ranges.pop()
        if match and s.ranges and not forget:
            first = int(match[1])
            last = int(match[2]) if match[2] else len(data) - 1
            status, data = 206, data[first : last + 1]
        self.send_response(status)
        if status == 206:
            self.send_header(
                "Content-Range", f"bytes {first}-{first + len(data) - 1}/{len(s.data)}"
            )
        if s.says_size:
            self.send_header("Content-Length", str(len(data)))
        else:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if probe:  # the stall and the crawl are for the download itself
            with contextlib.suppress(OSError):
                self.wfile.write(data)
            return
        with s.lock:
            stall = s.stalls > 0
            s.stalls -= stall
            crawl = not stall and s.crawls > 0
            s.crawls -= crawl
        try:
            if stall:  # half of it, then nothing more, the connection stays open
                self.wfile.write(data[: len(data) // 2])
                self.wfile.flush()
                s.over.wait(WAIT_S)
                return
            if crawl:  # it arrives, but far too slowly
                for at in range(0, len(data), 512):
                    self.wfile.write(data[at : at + 512])
                    self.wfile.flush()
                    if s.over.wait(0.02):
                        return
                return
            self.wfile.write(data)
        except OSError:
            pass  # the client dropped this connection: that's the point
        finally:
            s.served.append(number)


@pytest.fixture
def server():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.daemon_threads = True
    s.lock, s.over = threading.Lock(), threading.Event()
    s.data, s.seen, s.served = DATA, [], []
    s.ranges, s.says_size = True, True
    s.stalls = s.crawls = 0
    s.forget_ranges = []
    s.url = f"http://127.0.0.1:{s.server_address[1]}"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.over.set()
    s.shutdown()
    s.server_close()


def fetch(server, tmp_path, path="/asset", **options):
    options.setdefault("stall_s", 2.0)  # far above what a healthy local answer takes
    options.setdefault("stall_bytes", 1)  # only a connection that brings nothing is dropped
    options.setdefault("pause_s", 0.05)
    target = tmp_path / "YapTracker-update" / "YapTracker-1.4.0-setup.exe"
    download = Download(server.url + path, target, allow=ANYWHERE, **options)
    download.start()
    assert download.wait(WAIT_S), "the download never ended"
    return download


def same(path, data):
    return hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(data).digest()


def ranges(server):
    return [asked for path, asked in server.seen if path == "/signed"]


def test_four_parts_at_once_when_the_server_knows_ranges(server, tmp_path):
    download = fetch(server, tmp_path)

    assert download.state == "done" and download.error is None
    assert same(download.target, DATA)
    assert not download.partial.exists()
    progress = download.progress()
    assert (progress.done, progress.total, progress.parts) == (len(DATA), len(DATA), 4)
    step = len(DATA) // 4
    assert sorted(ranges(server)) == sorted(
        ["bytes=0-0"]
        + [f"bytes={i * step}-{(i + 1) * step - 1 if i < 3 else len(DATA) - 1}" for i in range(4)]
    )


def test_a_stalled_part_reconnects_and_resumes_from_its_bytes_on_disk(server, tmp_path):
    server.stalls = 1

    download = fetch(server, tmp_path)

    assert download.state == "done"
    assert same(download.target, DATA)  # byte-identical
    assert download.progress().reconnects == 1
    asked = ranges(server)
    assert len(asked) == 6  # the probe, four parts, and the stalled one again
    step = len(DATA) // 4
    resumed = [a for a in asked if int(a[6:].split("-")[0]) % step and a != "bytes=0-0"]
    assert len(resumed) == 1, asked  # from the middle of its part, not from the part's start
    # every connection started at the release's own URL again: the signed one expires
    assert sum(path == "/asset" for path, _ in server.seen) == 6


def test_a_crawling_connection_is_dropped_too(server, tmp_path):
    server.crawls = 1

    download = fetch(server, tmp_path, parts=1, stall_s=0.3, stall_bytes=10_000_000)

    assert download.state == "done"
    assert same(download.target, DATA)
    assert download.progress().reconnects >= 1


def test_the_last_try_may_crawl_as_long_as_something_arrives(server, tmp_path):
    server.data = DATA[:100_000]  # about four seconds at the server's crawl
    server.crawls = 99

    # stall_s: on a loaded runner the crawl itself can pause for seconds; this test is about
    # slowness, the stall has its own (#1005)
    download = fetch(server, tmp_path, tries=2, stall_bytes=10_000_000, stall_s=20.0)

    assert download.state == "done"  # a slow line still gets its update
    assert same(download.target, server.data)


def test_one_stream_when_the_server_knows_no_ranges(server, tmp_path):
    server.ranges = False

    download = fetch(server, tmp_path)

    assert download.state == "done"
    assert same(download.target, DATA)
    assert download.progress().parts == 1
    assert ranges(server) == ["bytes=0-0", None]


def test_one_stream_that_stalls_starts_over_when_200_answers_the_range(server, tmp_path):
    server.ranges = False
    server.stalls = 1

    download = fetch(server, tmp_path)

    assert download.state == "done"
    assert same(download.target, DATA)
    assert ranges(server) == ["bytes=0-0", None, f"bytes={len(DATA) // 2}-{len(DATA) - 1}"]


def test_a_part_starts_over_when_200_answers_its_range(server, tmp_path):
    server.forget_ranges = [True]  # one part's request gets the whole file instead

    download = fetch(server, tmp_path)

    assert download.state == "done"
    assert same(download.target, DATA)


def test_no_size_from_the_server_is_one_stream_to_the_end(server, tmp_path):
    server.ranges = server.says_size = False

    download = fetch(server, tmp_path)

    assert download.state == "done"
    assert same(download.target, DATA)
    assert download.progress().total is None


def test_a_404_is_a_clean_error_and_leaves_nothing_behind(server, tmp_path):
    download = fetch(server, tmp_path, path="/gone")

    assert download.state == "failed"
    assert download.error == "GitHub answered 404"
    assert not download.target.exists() and not download.partial.exists()
    assert len(server.seen) == 1  # no point in asking again


def test_it_gives_up_after_its_tries_and_leaves_nothing_behind(server, tmp_path):
    server.stalls = 99

    # a megabyte would count as getting somewhere; these connections bring less each
    download = fetch(server, tmp_path, parts=1, tries=3, stall_s=1.0, stall_bytes=1_000_000)

    assert download.state == "failed"
    assert download.error == "the connection is too slow"
    assert not download.target.exists() and not download.partial.exists()
    assert len(ranges(server)) == 1 + 3  # the probe and three tries in a row


def test_a_connection_that_got_somewhere_renews_the_tries(server, tmp_path):
    server.stalls = 6  # more stalls than tries, but each brings half of what's left first

    download = fetch(server, tmp_path, parts=1, tries=3, stall_s=1.0, stall_bytes=5_000)

    assert download.state == "done"
    assert same(download.target, DATA)
    assert download.progress().reconnects == 6


def test_no_connection_says_so(tmp_path):
    target = tmp_path / "setup.exe"
    download = Download("http://127.0.0.1:9/asset", target, allow=ANYWHERE, tries=2, pause_s=0.05)

    download.run()

    assert (download.state, download.error) == ("failed", "no connection")


def test_a_short_drop_is_waited_out(server, tmp_path, monkeypatch):
    target = tmp_path / "setup.exe"
    download = Download(server.url + "/asset", target, allow=ANYWHERE, parts=1, pause_s=0.05)
    opened, real = [], download._open

    def flaky(byte_range):
        opened.append(byte_range)
        if len(opened) in (2, 3, 4):  # after the probe: the network is gone for a moment
            raise ConnectionRefusedError("no route")
        return real(byte_range)

    monkeypatch.setattr(download, "_open", flaky)
    waits = []
    stop_wait = download._stop.wait
    monkeypatch.setattr(download._stop, "wait", lambda s: waits.append(s) or stop_wait(s))

    download.run()

    assert download.state == "done" and same(target, DATA)
    assert waits == [0.05, 0.1, 0.2]  # a pause before each new try, longer each time


def test_a_full_disk_says_so_and_is_not_tried_again(server, tmp_path, monkeypatch):
    import errno

    import yaptracker.update_download as module

    real = module.open if hasattr(module, "open") else open

    class Full:
        def __init__(self, file):
            self.file = file

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.file.close()

        def seek(self, at):
            return self.file.seek(at)

        def write(self, data):
            raise OSError(errno.ENOSPC, "No space left on device")

    def fake(path, mode="r", **more):
        file = real(path, mode, **more)
        return Full(file) if mode == "r+b" else file

    monkeypatch.setattr(module, "open", fake, raising=False)

    download = fetch(server, tmp_path, parts=1)

    assert (download.state, download.error) == ("failed", "the disk is full")
    assert len(ranges(server)) == 2  # the probe and one try: the line wasn't the problem
    assert not download.partial.exists()


def test_a_stream_that_ends_early_is_not_a_whole_file(server, tmp_path):
    # The server names the size only on the stream itself: still noticed, and resumed.
    sized = fetch(server, tmp_path, path="/sized-half", tries=2)
    assert sized.state == "failed" and not sized.target.exists()

    # No size from the server at all: the release list's size is what catches it.
    unsized = fetch(server, tmp_path, path="/half", expect=len(DATA))
    assert (unsized.state, unsized.error) == ("failed", "the file arrived incomplete")
    assert not unsized.target.exists()


def test_the_checksum_of_the_release_list_is_checked(server, tmp_path):
    good = fetch(server, tmp_path, sha256=hashlib.sha256(DATA).hexdigest().upper())
    assert good.state == "done"

    bad = fetch(server, tmp_path / "other", sha256=hashlib.sha256(b"else").hexdigest())
    assert (bad.state, bad.error) == ("failed", "the file isn't the one GitHub lists")
    assert not bad.target.exists()


def test_a_wrong_size_is_refused_before_anything_is_downloaded(server, tmp_path):
    download = fetch(server, tmp_path, expect=len(DATA) + 1)

    assert download.state == "failed"
    assert download.error == "the file on GitHub has an unexpected size"
    assert ranges(server) == ["bytes=0-0"]


def test_cancel_deletes_the_temp_files(server, tmp_path):
    server.stalls = 99
    target = tmp_path / "YapTracker-update" / "setup.exe"
    download = Download(server.url + "/asset", target, allow=ANYWHERE, stall_s=0.3)
    download.start()
    deadline = time.monotonic() + WAIT_S
    while download.progress().done == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert download.partial.exists()

    download.cancel()

    assert download.wait(WAIT_S)
    assert download.state == "cancelled" and download.error is None
    assert not download.target.exists() and not download.partial.exists()


def test_a_cancelled_download_never_takes_the_next_ones_file(server, tmp_path):
    server.stalls = 4  # every part of the first download hangs
    target = tmp_path / "YapTracker-update" / "YapTracker-1.4.0-setup.exe"
    first = Download(server.url + "/asset", target, allow=ANYWHERE, stall_s=3.0)
    first.start()
    deadline = time.monotonic() + WAIT_S
    while server.stalls and time.monotonic() < deadline:
        time.sleep(0.01)
    first.cancel()  # returns at once; its threads are still in their reads

    again = Download(server.url + "/asset", target, allow=ANYWHERE)  # Try again, right away
    again.run()
    assert again.state == "done"

    assert first.wait(WAIT_S) and first.state == "cancelled"
    assert same(target, DATA)  # still there after the first one cleaned up
    assert not first.partial.exists() and not again.partial.exists()


def test_only_github_and_its_release_cdn_over_https(server, tmp_path):
    ours = "github.com/6uhrmittag/Overwatch-YapTracker/releases/download/v1.4.0"
    assert allowed(f"https://{ours}/YapTracker-1.4.0-setup.exe")
    assert not allowed(f"http://{ours}/x.exe")
    assert not allowed(f"https://{ours}/../../../../../someone/else/releases/download/v1/x.exe")
    assert not allowed("https://github.com/someone/else/releases/download/v1/x.exe")
    assert not allowed(f"https://github.com.evil.example/{ours}/x.exe")
    assert not allowed(f"https://example.com/{ours}/x.exe")
    # GitHub sends a release download on to its release CDN: only as a redirect, only there
    for cdn in ("release-assets.githubusercontent.com", "objects.githubusercontent.com"):
        assert allowed(f"https://{cdn}/github-production-release-asset/x?sig=1", redirect=True)
        assert not allowed(f"https://{cdn}/x")
        assert not allowed(f"http://{cdn}/x", redirect=True)
    for anyone in ("raw.githubusercontent.com", "gist.githubusercontent.com", "example.com"):
        assert not allowed(f"https://{anyone}/someone/repo/main/x.exe", redirect=True)

    target = tmp_path / "setup.exe"
    elsewhere = Download(server.url + "/asset", target)  # the real rule: not GitHub
    elsewhere.run()
    assert (elsewhere.state, elsewhere.error) == ("failed", "the download isn't on GitHub")
    assert server.seen == []  # never asked

    # GitHub's URL may only send on to GitHub's hosts
    moved = Download(server.url + "/asset", target, allow=lambda url, redirect: not redirect)
    moved.run()
    assert (moved.state, moved.error) == ("failed", "the download was sent somewhere unexpected")
    assert [path for path, _ in server.seen] == ["/asset"]


def test_the_speed_is_that_of_the_last_three_seconds(tmp_path):
    now = [100.0]
    download = Download("https://github.com/x", tmp_path / "x", clock=lambda: now[0])
    part = _Part(0, 99_999_999)
    download._parts = [part]
    download._samples.append((now[0], 0))
    for _ in range(10):  # ten fast seconds: 1 MB a second
        now[0] += 1
        download._add(part, 1_000_000)
    assert download.progress().speed == pytest.approx(1_000_000)
    for _ in range(3):  # then a crawl: 10 kB a second
        now[0] += 1
        download._add(part, 10_000)
    assert download.progress().speed == pytest.approx(10_000)  # not the average since the start
    now[0] += 30  # and nothing at all
    assert download.progress().speed < 1_000


def test_old_downloads_are_cleaned_out_and_nothing_else(server, tmp_path):
    old, keep = tmp_path / "YapTracker-1.3.0-setup.exe", tmp_path / "YapTracker-1.4.0-setup.exe"
    rest, notes = tmp_path / "YapTracker-1.3.0-setup.exe.1a2b3c4d.part", tmp_path / "my-notes.txt"
    for file in (old, keep, rest, notes):
        file.write_bytes(b"x")
    (tmp_path / "folder").mkdir()

    clean(tmp_path, keep=keep)
    clean(tmp_path / "not there")

    assert not old.exists() and not rest.exists()
    assert keep.exists() and notes.exists() and (tmp_path / "folder").exists()

    # A download cleans up once its own file is there; one that fails deletes nothing.
    old.write_bytes(b"x")
    failed = Download(server.url + "/gone", tmp_path / "YapTracker-1.4.1-setup.exe", allow=ANYWHERE)
    failed.run()
    assert failed.state == "failed" and old.exists() and keep.exists() and notes.exists()
    done = Download(server.url + "/asset", tmp_path / "YapTracker-1.4.1-setup.exe", allow=ANYWHERE)
    done.run()
    assert done.state == "done" and not old.exists() and not keep.exists() and notes.exists()
