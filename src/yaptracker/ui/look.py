"""The active theme on the page (#981): there before the first paint, and changed on an open page.
A theme you are changing in Settings is a draft: only this page shows it, nothing is saved.
What a theme is and how its colours are worked out: themes.py."""

from nicegui import Client, app, ui
from starlette.responses import Response

from yaptracker import chat_colours, theme_pictures, themes


def css(theme: themes.Theme | None = None) -> str:
    """The theme's variables and the chat colours (#401), all in one <style>."""
    theme = theme or themes.active()
    return themes.css(theme) + "\n" + chat_colours.css(theme)


def serve_pictures() -> None:
    """The finished pictures (theme_pictures.py). The name changes with the content."""

    @app.get(themes.PICTURES_URL + "/{name}")
    def picture(name: str) -> Response:
        data = theme_pictures.served(name)
        if data is None:
            return Response(status_code=404)
        return Response(data, media_type="image/jpeg",
                        headers={"Cache-Control": "max-age=31536000, immutable",
                                 "X-Content-Type-Options": "nosniff"})  # fmt: skip


def on_page() -> None:
    """For a page that is being built, after theme.css."""
    theme = themes.active()
    ui.add_head_html(f'<style id="{themes.STYLE_ID}">{css(theme)}</style>')
    ui.add_head_html(f"<script>{themes.class_js(theme)}</script>")
    # this page's own setting: ui.run's was read at the start, before you changed the theme
    ui.context.client.page.dark = theme.dark
    ui.colors(primary=themes.colour("accent"), dark=themes.colour("ground"),
              dark_page=themes.colour("night"))  # fmt: skip


def refresh() -> None:
    """For the open page, after a new theme or chat colour. A draft stays."""
    page = ui.context.client
    theme = getattr(page, "yt_draft", None) or themes.active()
    page.run_javascript(themes.js(theme, css(theme)))


def try_on(theme: themes.Theme) -> None:
    """Shows a theme that isn't saved, on this page only."""
    ui.context.client.yt_draft = theme
    refresh()


def drop_draft(page: Client) -> None:
    """Back to the saved look: Cancel, or another view opens."""
    if getattr(page, "yt_draft", None) is not None:
        page.yt_draft = None
        with page:
            refresh()
