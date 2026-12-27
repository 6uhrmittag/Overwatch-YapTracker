"""Themes in a real browser (#981): default > The Void > light > default, on Live and Settings,
on an open page and after a reload. Needs Chromium or Chrome, see test_crew_browser.py."""

import asyncio
import json
import os

import pytest

from test_crew_browser import BROWSER, App, Page, browse
from yaptracker import chat_colours, themes

pytestmark = pytest.mark.skipif(BROWSER is None, reason="no Chromium/Chrome installed")
APP = """
import sys
from nicegui import ui
from yaptracker import app, config
from yaptracker.ui import shell

config.save_setup_state("done")
shell.register_static_files()

@ui.page("/settings")
def ready():
    ui.label("up")

ui.run(shell.root, port=int(sys.argv[1]), show=False, **app.run_options(dev=False))
"""
LOOK = """(() => {
  const css = (sel, what) => { const e = document.querySelector(sel);
                               return e && getComputedStyle(e)[what] };
  const pinned = () => { const e = document.body.appendChild(document.createElement('div'));
                         e.className = 'yt-pinned';
                         const team = getComputedStyle(e).getPropertyValue('--yt-team').trim();
                         e.remove(); return team };
  return {page: css('.yt-app', 'backgroundColor'), body: css('body', 'backgroundColor'),
          card: css('.yt-card', 'backgroundColor'), text: css('.yt-h1', 'color'),
          radius: css('.yt-card', 'borderTopLeftRadius'),
          heading: css('.yt-h1', 'textTransform'),
          dark: document.body.classList.contains('body--dark'),
          primary: document.body.style.getPropertyValue('--q-primary'),
          team: getComputedStyle(document.documentElement).getPropertyValue('--yt-team').trim(),
          quasarDark: !!document.querySelector('.q-field--dark'), yapped: pinned(),
          classes: [...document.documentElement.classList].filter(c => c.startsWith('yt-')).sort()}
})()"""


def rgb(colour: str) -> str:
    return f"rgb({', '.join(str(int(colour[i : i + 2], 16)) for i in (1, 3, 5))})"


def expected(theme_id: str) -> dict:
    theme = themes.BUILT_IN[theme_id]
    c = themes.derive(theme)
    soft = theme.corners == "soft"
    return {
        "page": rgb(c["ground"]), "body": rgb(c["night"]), "card": rgb(c["panel"]),
        "text": rgb(c["text"]), "radius": "8px" if soft else "18px",
        "heading": "none" if soft else "uppercase", "dark": theme.dark, "primary": c["accent"],
        "quasarDark": theme.dark, "yapped": chat_colours.DEFAULTS["team"],
        "team": themes.chat_colour(theme, "team", chat_colours.DEFAULTS["team"]),
        "classes": ["yt-buttons-soft", "yt-corners-soft", "yt-headings-plain"] if soft else [],
    }  # fmt: skip


async def looks_like(page: Page, theme_id: str, where: str) -> None:
    want, seen = expected(theme_id), None
    for _ in range(150):
        seen = await page.js(LOOK)
        if seen == want:
            return
        await asyncio.sleep(0.1)
    raise AssertionError(f"{where} in {theme_id}: {json.dumps(seen)} instead of {want}")


def test_switching_themes_changes_the_open_page_and_the_next_one(tmp_path):
    app = App(tmp_path)
    app.script.write_text(APP, encoding="utf-8")
    url = f"http://127.0.0.1:{app.port}/"

    async def to(page: Page, view: str, there: str) -> None:
        await page.until_js(f"!!document.querySelector('[aria-label=\"{view}\"]')", 30)
        for _ in range(30):  # a click before the page is connected goes nowhere: again
            await page.click(f'[aria-label="{view}"]')
            for _ in range(20):
                if await page.js(f"!!document.querySelector('{there}')"):
                    return
                await asyncio.sleep(0.1)
        raise AssertionError(f"{view} didn't open")

    async def steps(page: Page) -> None:
        await page.call("Page.navigate", url=url)
        await to(page, "Settings", ".yt-theme")
        await looks_like(page, "yaptracker", "Settings")
        for theme_id in ("the-void", "daylight", "yaptracker"):
            name = themes.BUILT_IN[theme_id].name
            await page.js(
                "[...document.querySelectorAll('.yt-theme')]"
                f".find(e => e.innerText.includes('{name}')).click()"
            )
            await looks_like(page, theme_id, "Settings")
            await to(page, "Live", ".yt-strip")
            await looks_like(page, theme_id, "Live")
            await page.call("Page.navigate", url="about:blank")
            await page.until_js("location.href === 'about:blank'")
            await page.call("Page.navigate", url=url)  # there from the start, too
            await page.until_js("!!document.querySelector('.yt-strip')", 30)
            await looks_like(page, theme_id, "Live, loaded again")
            await to(page, "Settings", ".yt-theme")
        await a_file(page)

    async def a_file(page: Page) -> None:
        """Picked in the browser: its file filter, the upload and the import."""
        moss = themes.Theme("Moss", "#0c140e", "#5fbf77", headings="plain")
        path = themes.export(moss, tmp_path / "shared")
        root = (await page.call("DOM.getDocument"))["root"]["nodeId"]
        field = await page.call("DOM.querySelector", nodeId=root, selector=".q-uploader__input")
        await page.call("DOM.setFileInputFiles", nodeId=field["nodeId"], files=[str(path)])
        await page.until_js(
            "document.querySelector('.yt-theme.is-on')?.innerText.includes('Moss')", 30
        )
        assert await page.js("document.body.style.getPropertyValue('--q-primary')") == "#5fbf77"

    assert "PYTEST_CURRENT_TEST" in os.environ  # App.start takes it out again: no ui.run with it
    app.start()
    try:
        asyncio.run(browse(steps, tmp_path))
    finally:
        app.stop()
