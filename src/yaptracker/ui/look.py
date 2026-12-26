"""The active theme on the page (#981): there before the first paint, and changed on an open page.
What a theme is and how its colours are worked out: themes.py."""

from nicegui import ui

from yaptracker import chat_colours, themes


def css() -> str:
    """The theme's variables and the chat colours (#401), all in one <style>."""
    return themes.css(themes.active()) + "\n" + chat_colours.css()


def on_page() -> None:
    """For a page that is being built, after theme.css."""
    theme = themes.active()
    ui.add_head_html(f'<style id="{themes.STYLE_ID}">{css()}</style>')
    ui.add_head_html(f"<script>{themes.class_js(theme)}</script>")
    # this page's own setting: ui.run's was read at the start, before you changed the theme
    ui.context.client.page.dark = theme.dark
    ui.colors(primary=themes.colour("accent"), dark=themes.colour("ground"),
              dark_page=themes.colour("night"))  # fmt: skip


def refresh() -> None:
    """For the open page, after a new theme or chat colour."""
    ui.run_javascript(themes.js(themes.active(), css()))
