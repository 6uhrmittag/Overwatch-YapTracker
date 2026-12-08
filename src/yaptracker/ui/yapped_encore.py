"""YAPPED (#705), the encore before the share picture: a roast, three awards and a haiku. With
an OpenRouter key an AI writes them after a click (what is sent stands right there, in words);
without one, or when the AI fails, it is the house version from the numbers."""

from nicegui import run, ui

from yaptracker import yapped_ai
from yaptracker.ui.components import button, switch
from yaptracker.ui.yapped_people import Extras
from yaptracker.ui.yapped_show import Slide
from yaptracker.yapped import Yapped
from yaptracker.yapped_ai import Encore, Finale

NO_KEY = "With an OpenRouter key in Settings, an AI writes this part."
# Types the roast out once a new answer is there; with "reduce motion" it just stands there.
_TYPE = (
    "(() => { const el = getHtmlElement(ID); "
    "if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return; "
    "const all = el.textContent; let n = 0; el.textContent = ''; "
    "const t = setInterval(() => { if (!el.isConnected || n >= all.length) "
    "{ el.textContent = all; clearInterval(t); return; } "
    "n += 2; el.textContent = all.slice(0, n); }, 24); })()"
)


def _encore(y: Yapped, x: Extras) -> Slide:
    finale = x.finale or Finale(yapped_ai.template(y))
    state = {"lines": True}

    def panel() -> None:
        with ui.element("div").classes("yp-encore-all"):
            box = ui.element("div").classes("yp-encore").mark("yapped-encore")
            # its own clicks: the switch and the button don't turn the slide
            below = ui.element("div").classes("yp-encore-ask").props("data-yp-own-click")
        with below:
            if finale.ask is None:
                ui.label(NO_KEY).classes("yp-encore-said").mark("yapped-encore-no-key")
                asking = None
            else:
                with ui.element("div").classes("yp-encore-sent"):
                    ui.label(yapped_ai.SENT_NUMBERS).mark("yapped-encore-sent")
                    switch("My own lines too", True, lambda on: state.update(lines=on),
                           hint=yapped_ai.SENT_LINES).mark("yapped-encore-lines")  # fmt: skip
                asking = button("Ask the AI", lambda: ask(), "primary").mark("yapped-encore-ask")
                label = next(iter(asking.default_slot.children))
            said = ui.label().classes("yp-encore-said").mark("yapped-encore-said")

        def draw(encore: Encore, typed: bool = False) -> None:
            box.clear()
            with box:
                with ui.element("div").classes("yp-encore-left"):
                    ui.label("By an AI" if encore.by_ai else "The house version").classes(
                        "yp-encore-by"
                    ).mark("yapped-encore-by")
                    roast = ui.label(encore.roast).classes("yp-encore-roast")
                    roast.mark("yapped-encore-roast")
                    with ui.element("div").classes("yp-encore-haiku"):
                        for line in encore.haiku:
                            ui.label(line)
                with ui.element("div").classes("yp-encore-awards"):
                    for n, (title, what) in enumerate(encore.awards):
                        with ui.element("div").classes("yp-award").style(f"--yp-n: {n}"):
                            ui.label("\U0001f3c6").classes("yp-award-cup")
                            with ui.element("div"):
                                ui.label(title).classes("yp-award-title")
                                ui.label(what).classes("yp-award-line")
            if asking is not None:
                label.set_text("Roll again" if encore.by_ai else "Ask the AI")
            if typed:
                ui.run_javascript(_TYPE.replace("ID", str(roast.id)))

        async def ask() -> None:
            with_lines = state["lines"]  # read before the wait
            asking.props("disabled")
            label.set_text("The AI is writing…")
            said.set_text("")
            answer = await run.io_bound(finale.ask, with_lines)
            if box.is_deleted:  # the show was closed meanwhile: the answer is kept for next time
                if isinstance(answer, Encore):
                    finale.encore = answer
                return
            asking.props(remove="disabled")
            if isinstance(answer, Encore):
                finale.encore = answer
                draw(answer, typed=True)
                for tell in finale.changed:
                    tell()
            else:
                said.set_text(answer or yapped_ai.FAILED)  # why not, in words
                draw(finale.encore)

        draw(finale.encore)

    return Slide("encore", "The jury has read it all.", kicker="The encore", mood="indigo",
                 extra=panel)  # fmt: skip


BUILDERS = {"encore": _encore}
