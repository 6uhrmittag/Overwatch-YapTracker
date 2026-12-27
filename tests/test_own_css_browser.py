"""My own CSS (#981) in a real browser: its place, a saved file, what it can't do, and the check
that the menu, the status and the chat can still be seen. "Somebody else" is a server of the
test on this PC: no real request ever leaves. Needs Chromium or Chrome, see test_crew_browser.py."""

import asyncio
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from test_crew_browser import BROWSER, App, Page, browse, until
from test_themes_browser import APP, to
from yaptracker import own_css, themes
from yaptracker.ui.page_policy import POLICY

pytestmark = pytest.mark.skipif(BROWSER is None, reason="no Chromium/Chrome installed")
FAST = """
from yaptracker import own_css
from yaptracker.ui import own_css as page_side
own_css.KEEP_S = {keep}
page_side.WAITS_S = (0.5,)
"""
VIOLATIONS = """window.__blocked = [];
addEventListener('securitypolicyviolation', e => __blocked.push(e.blockedURI), true);"""
ACCENT = "getComputedStyle(document.documentElement).getPropertyValue('--yt-accent').trim()"
ASKED = "!document.querySelector('.yt-keep').classList.contains('yt-hidden')"
LOADED = "document.querySelectorAll('.yt-own-css').length"
ADD_LINE = """(() => { const line = document.createElement('div');
  line.className = 'yt-line'; line.innerText = 'hello from the payload';
  document.querySelector('.yt-lines-inner').append(line) })()"""


class Window:
    """The app on scratch data, with own CSS as config.json would have it."""

    def __init__(self, tmp_path, keep: float = 600) -> None:
        self.app = App(tmp_path)
        self.tmp_path = tmp_path
        self.app.script.write_text(APP.replace("\nui.run", FAST.format(keep=keep) + "\nui.run"),
                                   encoding="utf-8")  # fmt: skip
        self.url = f"http://127.0.0.1:{self.app.port}/"
        self.css = self.app.data / "yaptracker" / "themes" / "custom.css"

    def write(self, css: str) -> None:
        self.css.parent.mkdir(parents=True, exist_ok=True)
        self.css.write_text(css, encoding="utf-8")

    def saved(self) -> dict:
        return self.app.saved().get("own_css", {})

    def run(self, steps) -> None:
        self.app.start()
        try:
            asyncio.run(browse(steps, self.tmp_path))
        finally:
            self.app.stop()

    async def open(self, page: Page) -> None:
        await page.call("Page.navigate", url=self.url)
        await page.until_js("!!document.querySelector('.yt-strip')", 30)

    async def switch_on(self, page: Page) -> None:
        await self.open(page)
        await to(page, "Settings", ".yt-theme")
        await page.js("[...document.querySelectorAll('.yt-switch-row')]"
                      ".find(e => e.innerText.includes('My own CSS')).click()")  # fmt: skip

    async def keep(self, page: Page) -> None:
        await page.until_js(ASKED, 30)
        await page.js("document.querySelector('.yt-keep .yt-btn--primary').click()")
        await until(lambda: self.saved().get("on") is True, 30)


@contextmanager
def somebody_else():
    """Another server: what the page asked it for."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", asked
    finally:
        server.shutdown()


def test_on_after_the_theme_again_when_saved_and_off(tmp_path):
    window = Window(tmp_path)

    async def steps(page: Page) -> None:
        await window.open(page)
        assert await page.js(LOADED) == 0
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{window.url}own.css")
        window.write("html:root { --yt-accent: #123456; }")
        await window.switch_on(page)
        await page.until_js(f"{ACCENT} === '#123456'", 30)  # it beats the theme's own rule
        order = ("(() => { const all = [...document.head.children];"
                 f" return all.findIndex(e => e.id === '{themes.STYLE_ID}')"
                 " < all.findIndex(e => e.className === 'yt-own-css') })()")  # fmt: skip
        assert await page.js(order)
        window.write("html:root { --yt-accent: #654321; }")
        await page.until_js(f"{ACCENT} === '#654321'", 30)
        await page.until_js(f"{LOADED} === 1", 30)  # the old one is gone
        await window.keep(page)
        await window.open(page)  # there from the start
        assert await page.js(order) and await page.js(ACCENT) == "#654321"
        with urllib.request.urlopen(f"{window.url}own.css") as own:
            assert own.headers["Content-Type"].startswith("text/css")
            assert own.headers["X-Content-Type-Options"] == "nosniff"
        await to(page, "Settings", ".yt-theme")
        await page.js("[...document.querySelectorAll('.yt-switch-row')]"
                      ".find(e => e.innerText.includes('My own CSS')).click()")  # fmt: skip
        await page.until_js(f"{LOADED} === 0", 30)
        assert await page.js(ACCENT) == themes.DEFAULT["accent"]
        assert window.saved()["on"] is False

    window.run(steps)


def test_nothing_gets_out_of_the_file_and_nothing_comes_from_the_internet(tmp_path):
    window = Window(tmp_path)

    async def steps(page: Page) -> None:
        with somebody_else() as (there, asked):
            window.write(f"""@import url("{there}/import.css");
@font-face {{ font-family: Out; src: url("{there}/font.woff2"); }}
html:root {{ --yt-accent: #123456; }}
body {{ background-image: url("{there}/picture.png"); font-family: Out, sans-serif; }}
.yt-app {{ cursor: url("{there}/cursor.png"), auto; }}
/* </style><script>window.__out = 1</script><img src=x onerror="window.__out = 1"> */
body::after {{ content: "</style><script>window.__out = 1</script>"; }}""")
            await page.call("Page.enable")
            await page.call("Page.addScriptToEvaluateOnNewDocument", source=VIOLATIONS)
            await window.switch_on(page)
            await page.until_js(f"{ACCENT} === '#123456'", 30)
            for what in ("import.css", "font.woff2", "picture.png"):
                await page.until_js(f"__blocked.some(u => u.includes('{what}'))", 30)
            await window.keep(page)
            await page.call("Page.navigate", url="about:blank")
            # a newer Chrome answers before it is there, and drops a navigation that comes too soon
            await page.until_js("location.href === 'about:blank'", 30)
            await window.open(page)  # and as a part of the page from the start
            await page.until_js("__blocked.some(u => u.includes('picture.png'))", 30)
            assert await page.js("window.__out") is None
            assert asked == []
            # the test's own server would have heard it: Python may ask it
            urllib.request.urlopen(f"{there}/hello").read()
            assert asked == ["/hello"]

    window.run(steps)


def test_the_app_works_under_the_policy(tmp_path):
    window = Window(tmp_path)

    async def steps(page: Page) -> None:
        for where in ("", "settings", "not-there", "own.css", "static/theme.css"):
            try:
                answer = urllib.request.urlopen(window.url + where)
            except urllib.error.HTTPError as error:
                answer = error
            assert answer.headers.get_all("Content-Security-Policy") == [POLICY], where
        await page.call("Page.enable")
        await page.call("Page.addScriptToEvaluateOnNewDocument", source=VIOLATIONS)
        await window.open(page)
        await page.until_js("window.socket?.io?.engine?.transport?.name === 'websocket'", 30)
        await to(page, "Sessions", ".yt-rail-item.is-active[aria-label=Sessions]")
        await to(page, "Settings", ".yt-theme")
        # a timer of Python's changes the page: the question comes and goes
        await page.js("[...document.querySelectorAll('.yt-switch-row')]"
                      ".find(e => e.innerText.includes('My own CSS')).click()")  # fmt: skip
        await page.until_js(ASKED, 30)
        assert await page.js("__blocked") == []

    window.run(steps)


def test_no_answer_switches_it_off_even_when_everything_is_hidden(tmp_path):
    window = Window(tmp_path, keep=4)
    window.write("* { display: none !important }")

    async def steps(page: Page) -> None:
        await window.switch_on(page)
        await page.until_js("getComputedStyle(document.body).display === 'none'", 30)
        await page.until_js("getComputedStyle(document.body).display !== 'none'", 60)
        assert window.saved()["on"] is False and "No answer" in window.saved()["why"]
        await page.until_js("document.body.innerText.includes('No answer in 4 seconds')", 30)

    window.run(steps)


HIDES = {
    "the menu": ".yt-rail { display: none }",
    "the status": ".yt-header .yt-pill { opacity: 0 }",
    "the chat": ".yt-card--chat .yt-feed::after"
    " { content: ''; position: absolute; inset: 0; z-index: 9; background: red }",
}


def test_css_that_hides_a_part_is_switched_off_and_harmless_css_stays(tmp_path):
    window = Window(tmp_path)
    window.write("html:root { --yt-accent: #123456; }")

    async def steps(page: Page) -> None:
        await window.switch_on(page)
        await window.keep(page)
        kept = window.saved()["css"]
        await to(page, "Sessions", ".yt-rail-item.is-active[aria-label=Sessions]")
        window.write("html:root { --yt-accent: #654321; }")
        await page.until_js(f"{ACCENT} === '#654321'", 30)
        # The menu is fine and the rest isn't on this page: still on, and not done yet
        await asyncio.sleep(4)
        assert window.saved()["on"] is True and window.saved()["css"] == kept
        await to(page, "Live", ".yt-strip")
        # no line in the chat yet, so nobody knows if one could be seen
        await asyncio.sleep(4)
        assert window.saved()["css"] == kept
        await page.js(ADD_LINE)
        await until(lambda: window.saved().get("css") != kept, 30)
        assert window.saved()["on"] is True
        for part, css in HIDES.items():
            window.write(css)
            await until(lambda: not window.saved()["on"], 40)
            assert window.saved()["why"] == f"Your own CSS hid {part}, so I switched it off."
            await page.until_js(f"{LOADED} === 0", 30)
            await to(page, "Settings", ".yt-theme")
            await page.until_js(f"document.body.innerText.includes('hid {part}')", 30)
            window.write("html:root { --yt-accent: #123456; }")
            await page.js("[...document.querySelectorAll('.yt-switch-row')]"
                          ".find(e => e.innerText.includes('My own CSS')).click()")  # fmt: skip
            await window.keep(page)
            await to(page, "Live", ".yt-strip")

    window.run(steps)


def test_after_an_update_it_is_looked_at_and_an_open_dialog_is_not_blamed(tmp_path):
    """What's new opens over everything at the same moment."""
    window = Window(tmp_path)
    window.write("html:root { --yt-accent: #123456; }")
    script = window.app.script
    dialog = """
from nicegui import ui
real = shell.root
def root():
    real()
    with ui.dialog(value=True) as box, ui.card():
        ui.button("Got it", on_click=box.close).classes("got-it")
shell.root = root
config.save_own_css({"on": True, "version": "0.0.1", "css": own_css.css().version})
"""
    script.write_text(script.read_text(encoding="utf-8").replace("\nui.run", dialog + "\nui.run"),
                      encoding="utf-8")  # fmt: skip

    async def steps(page: Page) -> None:
        await window.open(page)
        await page.until_js("!!document.querySelector('.got-it')", 30)
        until_then = time.time() + 5
        while time.time() < until_then:
            assert window.saved()["on"] is True and window.saved()["version"] == "0.0.1"
            await asyncio.sleep(0.2)
        await page.js(ADD_LINE)
        await page.click(".got-it")
        await until(lambda: window.saved()["version"] == own_css.__version__, 30)
        assert window.saved()["on"] is True

    window.run(steps)


def test_after_an_update_that_hides_a_part_it_is_off(tmp_path):
    window = Window(tmp_path)
    window.write(HIDES["the chat"])
    script = window.app.script
    before = 'config.save_own_css({"on": True, "version": "0.0.1", "css": own_css.css().version})'
    script.write_text(script.read_text(encoding="utf-8")
                      .replace("\nui.run", f"\n{before}\nui.run"), encoding="utf-8")  # fmt: skip

    async def steps(page: Page) -> None:
        await window.open(page)
        await until(lambda: window.saved()["on"] is False, 40)
        assert "the chat" in window.saved()["why"]
        await page.until_js(f"{LOADED} === 0", 30)

    window.run(steps)


SETTLED = {
    "the menu": ".yt-rail-item { transform: scale(0); }",  # it has a transition
    "the chat": "* { animation: none !important; } .yt-card--chat { opacity: 0; }",  # it pops in
}


@pytest.mark.parametrize("part", SETTLED)
def test_a_transition_or_the_pop_in_never_hides_what_the_css_did(tmp_path, part):
    window = Window(tmp_path)
    window.write("html:root { --yt-accent: #123456; }")

    async def steps(page: Page) -> None:
        await window.switch_on(page)
        await window.keep(page)
        await window.open(page)
        await page.js(ADD_LINE)
        window.write(SETTLED[part])
        await until(lambda: not window.saved()["on"], 40)
        assert window.saved()["why"] == f"Your own CSS hid {part}, so I switched it off."

    window.run(steps)


def test_css_that_hides_only_the_lines_is_found_once_there_is_one(tmp_path):
    window = Window(tmp_path)
    window.write("html:root { --yt-accent: #123456; }")

    async def steps(page: Page) -> None:
        await window.switch_on(page)
        await window.keep(page)
        await to(page, "Live", ".yt-strip")
        window.write("html:root { --yt-accent: #654321; } .yt-line { display: none }")
        await page.until_js(f"{ACCENT} === '#654321'", 30)
        await asyncio.sleep(4)
        assert window.saved()["on"] is True
        await page.js(ADD_LINE)
        await until(lambda: not window.saved()["on"], 40)
        assert "the chat" in window.saved()["why"]

    window.run(steps)


def test_looking_leaves_the_page_and_its_animations_as_they_were(tmp_path):
    """Something covers all of it, so it is looked at with and without the CSS, again and again.
    Not while the window is hidden."""
    window = Window(tmp_path)
    window.write("html:root { --yt-accent: #123456; }"
                 " .yt-logo { animation: turn 3s linear infinite }"
                 " @keyframes turn { to { transform: rotate(360deg) } }")  # fmt: skip

    async def steps(page: Page) -> None:
        await window.switch_on(page)
        await window.keep(page)
        await to(page, "Live", ".yt-strip")
        await page.js("""(() => { const e = document.createElement('div'); e.id = 'cover';
            e.style = 'position:fixed;inset:0;z-index:9999'; document.body.append(e);
            const set = Object.getOwnPropertyDescriptor(StyleSheet.prototype, 'disabled').set;
            window.__looks = 0;
            Object.defineProperty(StyleSheet.prototype, 'disabled', {configurable: true,
                set(v) { if (v) __looks++; set.call(this, v) }}); })()""")
        window.write(window.css.read_text(encoding="utf-8") + " /* again */")
        await page.until_js("window.__looks >= 3", 60)
        assert await page.js("document.querySelector('.yt-logo').getAnimations()"
                             ".some(a => a.playState === 'running')")  # fmt: skip
        hide = ("Object.defineProperty(document, 'hidden', {configurable: true, get: () => %s});"
                " document.dispatchEvent(new Event('visibilitychange')); __looks")  # fmt: skip
        await page.js(hide % "true")
        await asyncio.sleep(3)  # one that was on its way ends
        before = await page.js("window.__looks")
        await asyncio.sleep(4)
        assert await page.js("window.__looks") == before
        await page.js(hide % "false")
        await page.until_js(f"window.__looks > {before}", 30)
        assert window.saved()["on"] is True

    window.run(steps)


def test_a_see_through_layer_and_no_clicks_hide_nothing(tmp_path):
    """Nothing is hidden by a faint layer over the page or by `pointer-events: none`."""
    window = Window(tmp_path)
    window.write("html:root { --yt-accent: #123456; }")

    async def steps(page: Page) -> None:
        await window.switch_on(page)
        await window.keep(page)
        kept = window.saved()["css"]
        await to(page, "Live", ".yt-strip")
        await page.js(ADD_LINE)
        window.write("html:root { --yt-accent: #654321; }"
                     " .yt-card--chat, .yt-line, .yt-header, .yt-rail { pointer-events: none }"
                     " .yt-app::after { content: ''; position: fixed; inset: 0; z-index: 99;"
                     " background: linear-gradient(rgba(255, 0, 0, .1), rgba(0, 0, 255, .1)) }"
                     " .yt-main::after { content: ''; position: fixed; inset: 0; z-index: 99;"
                     " background: rgba(0, 0, 0, .15) }")  # fmt: skip
        await page.until_js(f"{ACCENT} === '#654321'", 30)
        # all of it was seen: the new file is saved as fine
        await until(lambda: window.saved().get("css") not in (None, kept), 40)
        assert window.saved()["on"] is True

    window.run(steps)


def test_css_that_hides_an_open_dialog_is_switched_off(tmp_path):
    """What's new opens right after an update, over everything: the parts below can't be looked
    at, but the dialog itself has to be seen."""
    window = Window(tmp_path)
    window.write("html:root { --yt-accent: #123456; }")

    async def steps(page: Page) -> None:
        await window.switch_on(page)
        await window.keep(page)
        await to(page, "Live", ".yt-strip")
        await page.js("""(() => { const e = document.createElement('div'); e.className = 'q-dialog';
            e.innerHTML = '<div class="q-card" style="position:fixed;inset:0;z-index:9999;' +
                'background:#222">What is new</div>'; document.body.append(e); })()""")
        window.write("html:root { --yt-accent: #654321; } body > * { opacity: 0 }")
        await until(lambda: not window.saved()["on"], 40)
        assert window.saved()["why"] == "Your own CSS hid the dialog, so I switched it off."

    window.run(steps)
