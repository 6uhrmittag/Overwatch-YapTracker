"""Update now's real flow on a CI runner (#773): the setup.exe just built, served by a local HTTP
server that answers ranges like GitHub's release CDN and stalls once mid-file, downloaded by the
app's own downloader (4 parts, the watchdog), then started the way Update now starts it (silent,
/RELAUNCH /UPDATE, detached). The workflow step around it checks that YapTracker comes back as
the new version and the data folder stays as it was.

    python tools/update_flow_check.py dist/YapTracker-<version>-setup.exe <install root>

Exits 0 once the setup has been started; nonzero when the download went wrong.
"""

import hashlib
import re
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from yaptracker.update_download import Download, run_setup

RANGE = re.compile(r"bytes=(\d+)-(\d*)")


def serve(data: bytes) -> tuple[ThreadingHTTPServer, threading.Event]:
    """A server for one file at /setup.exe: ranges, and the first big answer stalls halfway."""
    over = threading.Event()
    stalled = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def log_message(self, *args: object) -> None:
            pass

        def do_GET(self) -> None:
            if self.path != "/setup.exe":
                self.send_error(404)
                return
            body, status, first = data, 200, 0
            asked = RANGE.fullmatch(self.headers.get("Range", ""))
            if asked:
                first = int(asked[1])
                last = int(asked[2]) if asked[2] else len(data) - 1
                body, status = data[first : last + 1], 206
            self.send_response(status)
            if status == 206:
                self.send_header(
                    "Content-Range", f"bytes {first}-{first + len(body) - 1}/{len(data)}"
                )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                if len(body) > 1 and not stalled.is_set():
                    stalled.set()  # once: half of it, then nothing; the watchdog must reconnect
                    self.wfile.write(body[: len(body) // 2])
                    self.wfile.flush()
                    over.wait(120)
                    return
                self.wfile.write(body)
            except OSError:
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, over


def main(setup: Path, root: Path) -> int:
    data = setup.read_bytes()
    server, over = serve(data)
    url = f"http://127.0.0.1:{server.server_address[1]}/setup.exe"
    target = Path(tempfile.gettempdir()) / "YapTracker-update" / setup.name
    download = Download(
        url,
        target,
        expect=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        stall_s=5.0,  # the server stalls once: don't wait the real 15 s for it
        allow=lambda url, redirect=False: True,  # a local server, not GitHub
    )
    download.run()
    over.set()
    server.shutdown()
    progress = download.progress()
    print(f"download: {download.state} ({download.error}), {progress.done} of {progress.total} "
          f"bytes in {progress.parts} part(s), {progress.reconnects} reconnect(s)")  # fmt: skip
    if download.state != "done" or target.read_bytes() != data:
        return 1
    if progress.reconnects < 1:
        print("the stall was never noticed: no reconnect")
        return 1
    run_setup(target, root)
    print(f"setup started for {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
