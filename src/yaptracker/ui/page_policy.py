"""What the window may load (#981): only from YapTracker itself, never from the internet. The
browser enforces it, so it holds for your own CSS (own_css.py) whatever is written in there.
The app's own few requests (updates, translation) are made by Python and aren't touched."""

from nicegui import app
from starlette.datastructures import MutableHeaders

# NiceGUI needs inline scripts and styles and eval. 'self' covers its websocket, too. `data:` and
# `blob:` hold their content themselves, e.g. a clip's preview.
POLICY = "; ".join(
    (
        "default-src 'self' data: blob:",
        "script-src 'self' 'unsafe-inline' 'unsafe-eval'",
        "style-src 'self' 'unsafe-inline' data:",
        "img-src 'self' data: blob:",
        "media-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    )
)


class PagePolicy:
    """The header on every answer: whichever page it is, it has the policy."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        async def with_policy(message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Content-Security-Policy"] = POLICY
            await send(message)

        await self.app(scope, receive, with_policy if scope["type"] == "http" else send)


def install() -> None:
    if not any(each.cls is PagePolicy for each in app.user_middleware):
        app.add_middleware(PagePolicy)
