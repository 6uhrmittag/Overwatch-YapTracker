"""The done screen of a clip (#792): a heading and exactly three big buttons.
With several parts (#812) part buttons come first; the three buttons act on the chosen part."""

from nicegui import ui

from yaptracker import clip_kit
from yaptracker.clip_kit import Kit
from yaptracker.ui.components import button, set_button_label

AI_LABEL = "TikTok asks for its AI label when a voice sounds real. Switch it on when posting."


def done_screen(kit: Kit) -> None:
    """Built inside the current container (the dialog around it closes with Esc)."""
    videos = kit.videos
    many = len(kit.parts) > 1
    chosen = {"n": 0}
    ui.label(f"Your clip is ready: {len(videos)} parts" if many else "Your clip is ready").classes(
        "yt-h2"
    )
    items: list[ui.element] = []

    def choose(n: int) -> None:
        chosen["n"] = n
        for i, item in enumerate(items):
            item.classes(add="is-active") if i == n else item.classes(remove="is-active")
            item.props('aria-pressed="true"' if i == n else 'aria-pressed="false"')
        set_button_label(copy_button, "Copy caption")

    if many:
        with ui.element("div").classes("yt-seg yt-seg--wrap yt-clip-parts").mark("clip-parts"):
            for n in range(len(videos)):
                item = ui.element("button").classes("yt-seg-item").props('type="button"')
                item.mark(f"clip-part-{n + 1}")
                with item:
                    ui.label(f"Part {n + 1}")
                item.on("click", lambda n=n: choose(n))
                items.append(item)
        ui.label("Post them in order. Each part has its own caption.").classes("yt-meta")
    with ui.element("div").classes("yt-clip-done"):

        def copy() -> None:
            ui.clipboard.write(videos[chosen["n"]].caption)
            set_button_label(copy_button, "Copied")

        def show() -> None:
            if not clip_kit.show_file(videos[chosen["n"]].video):
                set_button_label(show_button, str(kit.folder))

        copy_button = button("Copy caption", copy, "primary").mark("clip-copy")
        button("Open TikTok", lambda: clip_kit.open_tiktok(), "secondary").mark("clip-tiktok")
        show_button = button("Show file", show, "secondary").mark("clip-show")
    if kit.voiced:  # a clip with a voice (#1133); the TikTok Lab says it for its own videos
        ui.label(AI_LABEL).classes("yt-hint").mark("clip-ai-label")
    if many:
        choose(0)
