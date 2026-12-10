"""Reference picture for YAPPED's share card, variant B (#729, Marv and Void 2026-12-10).

Draws the layout the planning chat prototyped, with demo numbers and no player names, to
docs/ui/mockup/yapped-share-card.png. The real card (yapped_share.py) must match it.
Shapes are drawn at 2x and scaled down for smooth edges; text is drawn at 1x.
Run: python tools/mockups/yapped_share_reference.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / "src/yaptracker/ui/static/fonts"
BOW = ROOT / "src/yaptracker/data/emoji_cards/1f380.png"
OUT = ROOT / "docs/ui/mockup/yapped-share-card.png"

W, H, S = 1080, 1350, 2  # S: supersampling for shapes
NIGHT, TEXT, SOFT, ACCENT, PINK = "#0d1016", "#f2f4f8", "#c3cad8", "#ff9c2a", "#ff8fc8"
STRIP_Y, STRIP_H = 1000, 64
BOX_Y, BOX_H, GAP, BOXES = 1090, 150, 22, 4
CL, CT, CR, CB = 90, 300, W - 90, 770  # the personality card


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    if kind == "display":
        return ImageFont.truetype(str(FONTS / "barlow-condensed-800-italic-latin.woff2"), size)
    if kind == "display7":
        return ImageFont.truetype(str(FONTS / "barlow-condensed-700-italic-latin.woff2"), size)
    f = ImageFont.truetype(str(FONTS / "nunito-sans-latin.woff2"), size)
    f.set_variation_by_axes([800 if kind == "bold" else 500])
    return f


def rgba(h: str, a: float = 1.0) -> tuple[int, int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), round(a * 255))


def ground() -> Image.Image:
    """Night with a pink glow top left, orange bottom right, a little blue top right."""
    small = Image.new("RGBA", (W // 10, H // 10), rgba(NIGHT))
    px = small.load()
    for y in range(small.height):
        for x in range(small.width):
            r, g, b, _ = px[x, y]
            for gx, gy, rad, col, a in (
                (0, 0, 90, "#c0508a", 0.55),
                (108, 135, 95, ACCENT, 0.45),
                (108, 0, 50, "#5b6cff", 0.18),
            ):
                d = ((x - gx) ** 2 + (y - gy) ** 2) ** 0.5
                k = max(0.0, 1 - d / rad) * a
                cr, cg, cb, _ = rgba(col)
                r, g, b = r + (cr - r) * k, g + (cg - g) * k, b + (cb - b) * k
            px[x, y] = (round(r), round(g), round(b), 255)
    return small.resize((W, H), Image.Resampling.BICUBIC)


def shapes() -> Image.Image:
    """Every flat shape, drawn at 2x on a transparent layer."""
    layer = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def para(x, y, w, h, skew, fill):
        d.polygon(
            [
                ((x + skew) * S, y * S),
                ((x + w + skew) * S, y * S),
                ((x + w - skew) * S, (y + h) * S),
                ((x - skew) * S, (y + h) * S),
            ],
            fill=fill,
        )

    def chevron(x, y, s, fill):
        pts = [
            (x, y),
            (x + s * 0.55, y + s / 2),
            (x, y + s),
            (x + s * 0.3, y + s),
            (x + s * 0.85, y + s / 2),
            (x + s * 0.3, y),
        ]
        d.polygon([(px * S, py * S) for px, py in pts], fill=fill)

    para(W // 2 - 175, 34, 350, 56, 14, rgba(ACCENT))  # SEASON VICTORY! tag
    d.rounded_rectangle(
        (CL * S, (CT + 14) * S, CR * S, (CB + 14) * S), 44 * S, fill=rgba("#05070a")
    )
    d.rounded_rectangle((CL * S, CT * S, CR * S, CB * S), 44 * S, fill=rgba(PINK))
    para(W // 2 - 190, 806, 380, 52, 12, rgba(ACCENT))  # PLAY OF THE YEAR tag
    para(70, STRIP_Y, W - 140, STRIP_H, 14, rgba("#ffffff", 0.07))  # game stat strip
    tip = STRIP_Y + STRIP_H / 2  # chevron tips sit on the strip's centre line
    for i in range(3):
        chevron(92 + i * 22, tip - 18, 36, rgba(ACCENT, 0.9 - i * 0.25))
    bw = (W - 140 - GAP * (BOXES - 1)) // BOXES
    for i in range(BOXES):  # HUD stat boxes
        x = 70 + i * (bw + GAP)
        para(x, BOX_Y, bw, BOX_H, 10, rgba("#ffffff", 0.06))
        para(x - 6, BOX_Y + BOX_H - 6, bw * 0.45, 6, 0, rgba(ACCENT))
    return layer.resize((W, H), Image.Resampling.LANCZOS)


def ink_centred(d, cx, cy, text, f, fill):
    """Centre text on (cx, cy) by its visible glyphs, not its line box (#729)."""
    left, top, right, bottom = d.textbbox((0, 0), text, font=f)
    d.text((cx - (right - left) / 2 - left, cy - (top + bottom) / 2), text, font=f, fill=fill)


def top_centred(d, y, text, f, fill, cx=W // 2):
    d.text((cx - d.textlength(text, font=f) / 2, y), text, font=f, fill=fill)


def main() -> None:
    img = ground()
    img.alpha_composite(shapes())
    d = ImageDraw.Draw(img)
    ink_centred(d, W // 2, 34 + 28, "SEASON VICTORY!", font("display", 46), "#14161c")
    top_centred(d, 84, "YAPPED 2026", font("display", 124), TEXT)
    top_centred(d, 222, "69 days of Overwatch chat · with your crew", font("body", 32), SOFT)
    bow = Image.open(BOW).convert("RGBA").resize((170, 170), Image.Resampling.LANCZOS)
    img.alpha_composite(bow, (W // 2 - 85, CT + 30))
    top_centred(d, CT + 225, "THE UWU DIPLOMAT", font("display", 104), "#0d1016")
    top_centred(
        d, CT + 370, "Solves every fight with :3. It has never worked.", font("bold", 34), "#1a1f29"
    )
    ink_centred(d, W // 2, 806 + 26, "PLAY OF THE YEAR", font("display", 40), "#14161c")
    top_centred(d, 880, "“You came for wins, stayed for uwu”", font("display7", 50), ACCENT)
    strip = "461 MATCHES  ·  216 W / 191 L  ·  HOME MAP: KING'S ROW"
    ink_centred(d, W // 2 + 30, STRIP_Y + STRIP_H / 2, strip, font("display", 40), TEXT)
    bw = (W - 140 - GAP * (BOXES - 1)) // BOXES
    for i, (value, label) in enumerate(
        (
            ("3,503", "yaps"),
            ("uwu", "word of the year ×402"),
            ("1,355", "yappers met"),
            ("21:00", "peak yap hour"),
        )
    ):
        cx = 70 + i * (bw + GAP) + bw // 2
        top_centred(d, BOX_Y + 22, value, font("display", 70), ACCENT if i == 1 else TEXT, cx)
        lf = font("body", 22)
        if d.textlength(label, font=lf) > bw - 20:
            lf = font("body", 19)
        top_centred(d, BOX_Y + 104, label, lf, SOFT, cx)
    top_centred(d, H - 92, "YAPTRACKER", font("display", 34), "#8a93a8")
    top_centred(
        d, H - 50, "github.com/6uhrmittag/Overwatch-YapTracker", font("body", 20), "#5f6779"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
