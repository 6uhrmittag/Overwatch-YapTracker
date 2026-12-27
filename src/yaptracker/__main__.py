"""Command line entry point: `python -m yaptracker` and the packaged YapTracker.exe."""

import argparse
import contextlib
import json
import logging
import multiprocessing
import multiprocessing.spawn
import sys
from datetime import datetime

from yaptracker import __version__, logs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yaptracker", description="Overwatch chat & player memory"
    )
    parser.add_argument("--version", action="version", version=f"YapTracker {__version__}")
    parser.add_argument(
        "--dev",
        action="store_true",
        help="browser mode on http://localhost:8080 instead of the native window",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="open the window, exit 0 once the page has loaded (used by CI)",
    )
    parser.add_argument(
        "--background",
        action="store_true",
        help="start minimised and wait for Overwatch (used by Start with Windows)",
    )
    parser.add_argument(
        "--autostart",
        choices=["on", "off"],
        help="answer to the setup's first-install question 'Start with Windows?'",
    )
    parser.add_argument(
        "--no-css",
        action="store_true",
        help="switch 'My own CSS' off, for a window you can't use any more; close YapTracker first",
    )
    return parser


def reader_has_its_own_process(dev: bool) -> bool:
    """As app.py decides it (#563): not in --dev, not with "ocr_own_process": false. Read here
    with plain json: the config module pulls in the image stack, and a second start mustn't
    touch (or rename) the running one's config."""
    if dev:
        return False
    try:
        from yaptracker import paths

        with open(paths.config_file(), encoding="utf-8") as file:
            return json.load(file).get("ocr_own_process", True) is not False
    except (OSError, ValueError, AttributeError):  # none yet, or unreadable: the default
        return True


def main(argv: list[str] | None = None) -> None:
    logs.setup()  # also catches stdout/stderr: the windowed exe has no console
    from yaptracker import priority

    # The game goes first (#187): below normal priority for the main process, further down.
    # In the exe a child process (the window, the chat reader's OCR) starts right here and never
    # gets past freeze_support(). Neither is lowered here: the OCR's lowers itself when it
    # serves (ocr/child.py), and the window's starts at normal priority and is lowered by the
    # main process once its page is up (#896, priority.window). Telling the two apart here
    # would go by a variable the main process sets only while it starts the OCR's (a window
    # started in that moment would lower itself for good).
    if multiprocessing.spawn.is_forking(sys.argv):
        with contextlib.suppress(Exception):  # a line for its log, never in its way
            print(f"{datetime.now():%Y-%m-%d %H:%M:%S} process starts at: {priority.own_state()}")
    multiprocessing.freeze_support()
    args = build_parser().parse_args(argv)  # --version ends here: instant
    # The main process is in efficiency mode only when it reads the chat itself (#563): with
    # the reader in its own process it needs little CPU, but on time.
    priority.lower_process(efficiency=not reader_has_its_own_process(args.dev))
    if sys.platform == "win32" and not (args.dev or args.smoke_test):
        from yaptracker import single_instance

        if not single_instance.acquire():
            # Asked first (#878): it may have no window, or a hung one that the bringing to
            # the front then waits for.
            asked = single_instance.ask_for_window()
            front = single_instance.bring_running_to_front()
            logging.getLogger(__name__).info(
                "second start: YapTracker already runs; its window %s, %s",
                "came to the front" if front else "wasn't found",
                "asked it for its window" if asked else "it doesn't listen (an older version)",
            )
            if args.no_css:
                logging.getLogger(__name__).warning(
                    "--no-css did nothing: close YapTracker first, then start it with --no-css"
                )
            return
    # Imported here so `--version` stays instant and works without the UI stack.
    from yaptracker import app

    app.run(
        dev=args.dev,
        smoke_test=args.smoke_test,
        background=args.background,
        autostart=None if args.autostart is None else args.autostart == "on",
        no_css=args.no_css,
    )


if __name__ == "__main__":
    main()
