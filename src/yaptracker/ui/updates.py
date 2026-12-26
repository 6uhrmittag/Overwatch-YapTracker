"""A newer YapTracker is out (#46): the calm banner in Live, What's new, and Settings -> About."""

import re
import time
from collections.abc import Callable

from nicegui import app, background_tasks, run, ui

from yaptracker import config, paths, runtime, updates, window_start
from yaptracker.ui.components import button, switch
from yaptracker.update_download import Progress

HINT = "Asks GitHub which version is newest. Nothing else is sent."
TEST_HINT = "For testing: get every new build, not only stable releases."
HOW = "Update now downloads the new version, then YapTracker restarts. Your data stays."


def status_text() -> str:
    """One line for About: never checked, up to date, newer, or the check failed."""
    check = runtime.updates
    found = check.found if check is not None else None
    if found is None:
        on = check is not None and config.update_check()
        return "I look for a newer version once a day." if on else "The daily look is off."
    at = time.localtime(found.at)
    when = time.strftime("%H:%M" if at[:3] == time.localtime()[:3] else "%a %H:%M", at)
    if found.error:
        return f"Couldn't reach GitHub at {when} (offline?). I'll try again in a day."
    if found.newest:
        return f"{found.newest} is out, you have v{check.installed}."
    return f"Up to date (v{check.installed}), checked at {when}."


def whats_new() -> None:
    """The release notes since the installed version, in a dialog."""
    check = runtime.updates
    if check is None or check.found is None or not check.found.newest:
        return
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-whats-new"):
        with ui.element("div").classes("yt-card-body"):
            ui.label(f"What's new in {check.found.newest}").classes("yt-h2")
            ui.label(f"Since your v{check.installed}, newest first.").classes("yt-meta")
            with ui.element("ul").classes("yt-release-notes").mark("whats-new"):
                for note in check.found.notes:
                    with ui.element("li"):
                        ui.label(re.sub(r"\*\*|`", "", note))
            with ui.element("div").classes("yt-row"):
                ui.label(HOW).classes("yt-hint yt-grow")
                update_now_button()
                button("Close", dialog.close, "quiet")
    dialog.open()


def after_update_dialog(found: dict) -> None:
    """What's new since the version that ran before (#412). "Got it" means seen; offline (no
    notes) it says so and tries again at the next start."""
    notes = found.get("notes")
    if runtime.after_update is not None and runtime.after_update.get("to") == found.get("to"):
        runtime.after_update["shown"] = True  # opened from About: not again after the match
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-whats-new"):
        with ui.element("div").classes("yt-card-body").mark("after-update"):
            ui.label(f"What's new in v{found['to']}").classes("yt-h2")
            if notes:
                ui.label(f"Fresh paint! Here's what changed since v{found['from']}.").classes(
                    "yt-meta"
                )
                with ui.element("ul").classes("yt-release-notes"):
                    for note in notes:
                        with ui.element("li"):
                            ui.label(re.sub(r"\*\*|`", "", note))
            else:
                ui.label(
                    f"Updated to v{found['to']}. I couldn't reach GitHub for the list: I'll show "
                    "it at the next start."
                ).classes("yt-hint")
            with ui.element("div").classes("yt-row"):
                ui.element("div").classes("yt-grow")
                button("Got it", dialog.close, "primary").mark("after-update-ok")
    if notes:
        config.save_last_run_version(found["to"])  # shown: never again for this version
    dialog.open()


def watch_after_update() -> None:
    """The first start of a new version: What's new once, never in a match (#412)."""

    def look() -> None:
        found = runtime.after_update
        if found is None or found.get("shown"):
            return
        if runtime.matches is not None and runtime.matches.running:
            return  # after the match
        found["shown"] = True
        after_update_dialog(found)

    ui.timer(2.0, look)


def megabytes(count: float) -> str:
    return f"{count / (1024 * 1024):.1f}"


def bar_texts(progress: Progress, reconnecting: bool) -> tuple[str, str, float]:
    """The download bar's words (#773), as the old update.ps1 bar said them: what's going on, the
    numbers (speed: the last few seconds), and how full the bar is (0..1)."""
    speed = f"{megabytes(progress.speed)} MB/s"
    if not progress.total:
        return ("Slow line, reconnecting" if reconnecting else "Pushing the payload",
                f"{megabytes(progress.done)} MB so far · {speed}", 0.0)  # fmt: skip
    share = min(1.0, progress.done / progress.total)
    if reconnecting:
        what = "Slow line, reconnecting"
    elif share >= 1:
        what = "Payload delivered."
    else:
        what = "OVERTIME! Push!" if share >= 0.9 else "Pushing the payload"
    numbers = (f"{int(share * 100)}% · {megabytes(progress.done)} / "
               f"{megabytes(progress.total)} MB · {speed}")  # fmt: skip
    return what, numbers, share


def said_text(state: str, problem: str | None, before: str | None = None) -> str:
    """The line under Update now, per state: short and plain. `before`: the last update didn't
    go through (said until the next click)."""
    if state == "downloading":
        return "YapTracker keeps reading chat meanwhile."
    if state == "ready":
        return "Ready. YapTracker closes for a moment and comes back."
    if state == "failed":
        return f"{problem or 'Download failed.'} YapTracker stays as it is."
    if state == "installing":
        return "GG. YapTracker closes now and is back in a minute."
    return before or ""


def start_setup() -> str | None:
    """Run the downloaded setup; None when it started (the caller quits YapTracker next), else
    what to say. The notes it already has are kept for the new version's first start (#412)."""
    check, updater = runtime.updates, runtime.updater
    if check is None or updater is None:
        return "Couldn't start the update. YapTracker stays as it is."
    if check.found is not None and check.found.notes:
        updates.save_notes(paths.data_dir() / "whats_new.json", check.installed, check.newest,
                           check.found.notes)  # fmt: skip
    try:
        updater.install()
    except Exception as error:
        return said_text("failed", updater.problem or f"Couldn't start the update: {error}.")
    return None


def update_now_button() -> Callable[[], None]:
    """Update now (#773): downloads the new setup.exe right here, with a bar and Cancel, while
    chat reading goes on; then the setup runs and YapTracker restarts. Whenever you click it
    (#416); in a match the restart waits for one more click. Off with the reason where it can't
    run. Every button shows the same download. Returns its refresh."""
    with ui.element("div").classes("yt-update-now"):
        b = button("Update now", lambda: go(), "primary").mark("update-now")
        with ui.element("div").classes("yt-update-bar yt-hidden").mark("update-bar") as bar:
            what = ui.label().classes("yt-update-what").mark("update-what")
            with ui.element("div").classes("yt-meter"):
                fill = ui.element("div").classes("yt-meter-fill")
            numbers = ui.label().classes("yt-meta").mark("update-numbers")
            button("Cancel", lambda: cancel(), "quiet").mark("update-cancel")
        restart = button("Restart to update", lambda: install(), "primary").mark("update-restart")
        again = button("Try again", lambda: go(), "secondary").mark("update-again")
        said = ui.label().classes("yt-hint").mark("update-now-said")
    restart.classes(add="yt-hidden")
    again.classes(add="yt-hidden")

    shown: dict = {"why": None, "state": None, "reconnects": 0, "until": 0.0}

    def show(element: ui.element, on: bool) -> None:
        element.classes(add="" if on else "yt-hidden", remove="yt-hidden" if on else "")

    def refresh() -> None:
        why = updates.cannot_update_now()
        if why != shown["why"]:
            shown["why"] = why
            if why:
                b.props(f'disabled title="{why}"')
            else:
                b.props(remove="disabled title")
        updater = runtime.updater
        state = updater.state if updater is not None else "idle"
        if state == "downloading":
            progress = updater.progress()
            if progress.reconnects > shown["reconnects"]:  # say it for a few seconds
                shown["until"] = time.monotonic() + 4
            shown["reconnects"] = progress.reconnects
            text, figures, share = bar_texts(progress, time.monotonic() < shown["until"])
            what.set_text(text)
            numbers.set_text(figures)
            fill.style(f"width: {share * 100:.1f}%")
        if state == "ready":
            in_match = runtime.matches is not None and runtime.matches.running
            if updater.restart_by_itself(in_match):
                install()
                state = updater.state
        if state == shown["state"]:
            return
        shown["state"] = state
        show(b, state == "idle")
        show(bar, state == "downloading")
        show(restart, state == "ready")
        show(again, state == "failed")
        if updater is None:
            said.set_text("")
        else:
            said.set_text(said_text(state, updater.problem, updater.before))

    def go() -> None:
        if runtime.updater is None or updates.cannot_update_now():
            return
        shown["reconnects"], shown["until"] = 0, 0.0
        runtime.updater.begin()
        refresh()

    def cancel() -> None:
        if runtime.updater is not None:
            runtime.updater.cancel()
        refresh()

    def install() -> None:
        problem = start_setup()
        if problem:  # nothing started: YapTracker keeps running
            said.set_text(problem)
        else:
            window_start.quitting("for an update")  # its window ending is no error (#898)
            ui.timer(1.5, quit_app, once=True)
            refresh()

    refresh()
    ui.timer(0.5, refresh)
    return refresh


def quit_app() -> None:
    """Like closing the window: everything shuts down cleanly (the smoke test does the same)."""
    if app.native.main_window is not None:
        app.native.main_window.destroy()


def update_banner() -> Callable[[], None]:
    """Live's banner while a newer version is out; returns its refresh. "Later" hides it until
    an even newer one shows up."""
    later = {"tag": None}
    with ui.element("div").classes("yt-banner yt-banner--calm yt-hidden").mark("update") as box:
        text = ui.label().classes("yt-grow")
        button("What's new", whats_new, "quiet").mark("update-notes")
        button("Later", lambda: hide(), "quiet").mark("update-later")
        update_now_button()

    def hide() -> None:
        later["tag"] = runtime.updates.newest if runtime.updates else None
        box.classes(add="yt-hidden")

    def refresh() -> None:
        newest = runtime.updates.newest if runtime.updates is not None else None
        if newest and newest != later["tag"]:
            text.set_text(f"YapTracker {newest} is out.")
            box.classes(remove="yt-hidden")
        else:
            box.classes(add="yt-hidden")

    return refresh


def update_section() -> None:
    """Settings -> About: what the last check found, Check now, and the daily switch."""
    status = ui.label(status_text()).classes("yt-meta").mark("update-status")
    with ui.element("div").classes("yt-row yt-wrap"):
        check_now = button("Check now", lambda: ask()).mark("update-check")
        with ui.element("div").classes("yt-row") as newer:
            button("What's new", whats_new, "quiet").mark("update-about-notes")
            update_now_button()
        this = runtime.updates and updates.notes_for(
            runtime.updates.installed, paths.data_dir() / "whats_new.json"
        )
        if this:  # what came with this version, again (#412)
            button(f"What changed in v{this['to']}", lambda: after_update_dialog(this),
                   "quiet").mark("update-this-version")  # fmt: skip
    newer.set_visibility(bool(runtime.updates and runtime.updates.newest))
    switch("Check for updates once a day", config.update_check(), config.save_update_check,
           hint=HINT).mark("update-switch")  # fmt: skip
    switch("Get test versions (pre-releases)", config.test_versions(), lambda on: test(on),
           hint=TEST_HINT).mark("test-versions-switch")  # (#454)  # fmt: skip

    def test(on: bool) -> None:
        config.save_test_versions(on)
        background_tasks.create(ask())  # what's newest changes with it

    async def ask() -> None:
        if runtime.updates is None:
            return
        check_now.props("loading")
        await run.io_bound(runtime.updates.check)
        check_now.props(remove="loading")
        status.set_text(status_text())
        newer.set_visibility(bool(runtime.updates.newest))
