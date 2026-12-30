# YapTracker UI guide

**Every UI issue follows this file.** If something here is unclear, pick the
option that matches the mockups in `docs/ui/mockup/` and note it under
"Decisions I made".

Mockup sources (HTML with inline styles — read them for exact values):

| File | Screen |
|---|---|
| `docs/ui/mockup/Live.dc.html` | Live view during a match, with familiar-face cards (now: the strip above the chat, #518; the card is its popover) |
| `docs/ui/mockup/Profile.dc.html` | Player profile: verdict stickers, yap-o-meter, notes, their yaps |
| `docs/ui/mockup/Setup.dc.html` | First start: draw the chat box |
| `docs/ui/mockup/Kit.dc.html` | Colours, type, buttons, stickers, voice |

(They're design-canvas files: `<x-dc>`, `{{holes}}` and `<sc-for>` are canvas
syntax. Translate the markup and inline styles to NiceGUI; don't try to run them.)

---

## The one rule

> **Silly lives in words, colours and motion. The layout stays boring.**

Structure is predictable: icon rail on the left, one content area, cards.
The fun is in the copy, the stickers, the tilt and the bounce — never in
unexpected layouts, hidden controls or clever navigation.

## Simple

- **Live is the only screen needed during play.** Everything else is for
  between matches.
- **Queue test:** every action takes < 10 seconds and ≤ 2 clicks.
- **Glanceable:** body text ≥ 15 px, names ≥ 16 px bold. It sits on a second monitor and is
  read out of the corner of an eye; what must be noticed is loud by colour and motion, never by
  size or by moving other things (#518).
- **No settings needed after first start.** The setup wizard (Setup mockup)
  handles calibration; defaults for everything else.
- **Hotkeys are shown next to the buttons they trigger** (keycap chips).
- **Works from 720 px wide; tested at half of a 1920 screen** (next to OverLooker, #226). Never a
  horizontal scrollbar: below 1100 px Live is one column (newest familiar face on top), text cuts
  with an ellipsis or wraps as whole words.

## Self-explaining

There is no user guide: the app *is* the guide, plus a short README quick start.
So every screen has to answer "what is this and what do I do?" on its own.

- **Every empty view says what will appear and when.** "Play a match and the
  people who yap will show up here." Never a blank card.
- **Every setting has a one-line hint** underneath: what it changes and when
  you'd touch it. If you can't write the hint, the setting probably shouldn't exist.
- **Every state is visible.** Listening, paused, waiting for Overwatch, recording
  lost: always shown in words on Live, never only as a colour or an icon.
- **Errors say what to do next,** not what broke. "Overwatch isn't in borderless
  windowed — switch it in Video settings" beats "Capture failed".
- **Nothing is only reachable by hotkey.** Every hotkey has a visible button
  (with its keycap chip).
- **Icons in the rail and icon-only buttons have a tooltip** with the plain word.
- **Switches stack, one per row, each with its own hint right under it** (Marv, #397). Never a
  row of several switches side by side with one shared hint below: you can't tell which hint
  belongs to which switch.
- **No feature needs a manual.** If a PR needs a paragraph of explanation for the
  user, the UI isn't done yet: add a hint, better copy, or a sensible default.

### Writing (#649)

Marv and Void read hints in a queue or a respawn, in their second language. Every text has
to be understood in **one quick read**.

1. **One idea per sentence.** At most ~12 words per sentence, 2-3 sentences per hint.
2. **What it does first**, details after. The first sentence alone must be enough.
3. **No semicolons, no parentheses in the middle of a sentence**, no "X as the Y of that Z".
4. **Plain words.** "reading" not "OCR", "picture" not "crop", "text" not "string". Tech
   terms only in the log and the README's known limits.
5. **Simple English** a B1 reader gets: common words, active voice, no idioms.
6. The silly voice stays in **labels and headings** (Bestie, yappers, "Look who's back!").
   Hints are calm and clear.
7. **Numbers as digits**: "1 cent", "3 s".

If a hint needs more than 3 short sentences, the setting is too complicated: fix the setting,
not the text. `tests/test_hint_texts.py` checks every Settings hint (semicolons, sentence length,
sentence count, tech words) with a small allowlist, each entry with its reason.

## Colours

| Token | Hex | Use |
|---|---|---|
| `night` | `#0d1016` | Window chrome, icon rail |
| `ground` | `#12151c` | Page background |
| `panel` | `#1a1f29` | Cards, sections |
| `panel-raised` | `#1f2530` | Familiar-face cards |
| `panel-inset` | `#151a22` | Quotes, message bubbles inside cards |
| `line` | `#252b38` | Card borders |
| `line-strong` | `#343c4d` | Inputs, secondary buttons |
| `text` | `#f2f4f8` | Main text |
| `text-soft` | `#c3cad8` | Secondary text on panels |
| `muted` | `#9aa3b5` | Meta info, labels |
| `faint` | `#6f788c` | Timestamps, hints |
| `accent` | `#ff9c2a` | "Payload orange": active nav, primary buttons, banners |
| `accent-shadow` | `#b86a10` | Hard shadow under orange elements |
| `ok` | `#7ce38b` | Listening, saved |
| `danger` | `#ff5c66` | Nope, errors |
| `panel-hover` | `#2a303d` | Chips on a raised panel, hovered |
| `on-accent` | `#12151c` | Text and icons on `accent` (`new-yaps-ink` `#1a1205`: on Live's "new yaps" button) |
| `accent-text` | `#ff9c2a` | Words and icons in the accent colour |
| `accent-light` | `#ffb45a` | The meter's second stripe |
| `ok-ground`, `ok-line` | `#1c2a22`, `#2f5a3a` | Behind and around `ok`: Listening, Saved, Victory |
| `danger-ground` | `#2b1214` | Behind `danger`: Defeat, a Nope's chip |
| `banner`, `banner-line`, `banner-text` | `#2e2210`, `#5c4216`, `#ffd08a` | Orange banners, Paused, "incomplete" |
| `shadow` | `#0b0d12` | Hard shadow under buttons and cards |
| `shadow-soft`, `shadow-strong` | black at 35 %, 45 % | Under switches and the Saved bar, under stickers |
| `keycap`, `knob` | `#262d3a`, `#f2f4f8` | Keycap chip, a switch's knob |
| `glyph`, `glyph-ink` | `#2a2236`, `#e7a6ff` | The chip for an icon in a chat line |
| `hit` | `rgba(255,155,45,.28)` | A search hit in a line |
| `verdict-<v>`, `verdict-<v>-ink` | see Verdict stickers | Fill and ink of each verdict |

**No fixed colours in UI code (#981).** Use `var(--yt-<token>)`, for a tint
`color-mix(in srgb, var(--yt-accent) 16%, transparent)`. A new token goes into the first `:root`
block of `theme.css` and into `themes.py`, written out (never as another variable).
`tests/test_theme_colours.py` checks both. YAPPED looks the same under every theme: `.yt-pinned` on
its stage and its banner sets every token back to these values, and `chat_colours.css` the chat colours
to the user's own. Snaps,
clips and receipts are drawn as pictures and never see a theme.

**Themes** (Settings → Theme, #981, `themes.py`). A theme is a few choices, never CSS: a base colour,
an accent, dark or light, corners, buttons and headings, plus single colours if it wants. YapTracker
works out every token above from them and makes text readable (main text 4.5:1, the rest 3:1).
Layout, sizes and words never change. Built in: YapTracker (exactly the table above), The Void
(by @VoidCrowned) and Daylight (light). So check a new screen in all three. `accent` is for fills and
borders, `accent-text` for words and icons: on light cards the two can differ. Your own chat colours
beat a theme's; YAPPED and the pictures use yours or Overwatch's, never a theme's.

A theme can have a background picture, and Settings → Theme → New theme or Edit makes one
(`theme_editor.py`: what you change shows at once on this page only, Save keeps it, Cancel or another
view drops it). The picture is our own copy (`theme_pictures.py`); blur, brightness, contrast and
saturation are worked into it **once**, and the window shows a plain image. The game runs next to it:
no `backdrop-filter`, no CSS blur, no animation on it (`tests/test_theme_pictures.py`). Only the cards
and the rail are see-through; dialogs, menus, tooltips and the Saved bar stay solid. So inside the
window never use `--yt-panel*` or `--yt-night` as ink or to cover something up. The page colour covers a
picture as much as text needs to be readable, and the editor says so.

**My own CSS** (Settings → Experimental, #981, `own_css.py`): `data/themes/custom.css` after the theme,
never part of one. The `--yt-*` variables are a promise to its users: an old one keeps its name, a new
one goes into [`themes.md`](themes.md), too. The check that nothing is hidden looks for the rail's Live
and Settings, Live's status and the chat (`PARTS` in `ui/own_css.py`): change them together.
The whole window only loads from YapTracker itself (`ui/page_policy.py`), so never link a font, a picture
or a script from outside.

**Chat channels** (defaults; **configurable** in Settings → Chat colours, #401): Team `#00c1ff` ·
Match `#fd8d00` · Group `#7ce38b` · System `#8a93a6` grey (italic; Marv: yellow is too bright as a
default) · unrecognised "Chat" `muted` grey. Channel colour goes on the channel label and the speaker
name; message text stays `text`. System lines have no speaker, so their whole text takes the system
colour (italic).

## Verdict stickers

Stored values stay `friend / fun / neutral / avoid`. The UI says:

| Stored | Label | Fill | Ink | Icon | Tilt |
|---|---|---|---|---|---|
| `friend` | **Bestie** | `#ffc83d` | `#2a1d00` | heart | −5° |
| `fun` | **Fun** | `#b98cff` | `#1d0b3a` | star | +3° |
| `neutral` | **Meh** | `#7d8699` | `#12151c` | flat face | −2° |
| `avoid` | **Nope** | `#ff5c66` | `#2b0508` | no-entry | +4° |

Pill shape, 2 px ink-coloured border, uppercase 800 weight, hard shadow
`0 3px 0 rgba(0,0,0,.45)`, always slightly tilted. Icons are inline SVG —
**no emoji anywhere in the UI** (they render inconsistently in WebView2): buttons, headings,
stickers and the nav stay emoji-free. **Chat content is the exception** (Marv, 2026-11-24, #121):
emoji inside what people said show, in Windows' own colour emoji font (`--yt-chat-font`),
and an Overwatch icon YapTracker knows shows as its emoji (`glyphs.EMOJI`). The other exception
is the Silly Lab's own tiles (#901, below).

## Type

- **Display:** Barlow Condensed 800 italic, uppercase — headings, player names,
  banners ("LOOK WHO'S BACK!"). Google Fonts, open license; bundle the font files
  with the app (no network at runtime).
- **Body:** Nunito Sans 400/600/700/800 — chat, notes, buttons, everything read.
- Tabular numbers everywhere (`font-variant-numeric: tabular-nums`).
- Never Blizzard's fonts, logos, hero art or icons.

## Shapes & motion

- Radius: 12–14 px for buttons/inputs, 16–20 px for cards, pills for stickers.
  Variables: `--yt-radius-card` 18, `-tile` 16, `-control` 14, `-field` 12, `-row` 10 px.
- A theme's other choices are classes on `<html>` (#981): `yt-corners-soft`, `yt-buttons-soft` (flat)
  and `yt-headings-plain`. No class = the look described here.
- **Arcade buttons:** ≥ 44 px tall, hard bottom shadow (`0 4px 0 accent-shadow`
  for primary, `0 3px 0 #0b0d12` for secondary). Pressed: shadow gone, moved
  down 3 px.
- App logo: orange rounded square tilted −6°, speech bubble icon.
- Motion is short and snappy (≤ 450 ms): cards pop in with a small overshoot,
  the "Listening" dot pulses, the calibration box has marching ants.
  Respect `prefers-reduced-motion`.

## Components (see mockups)

- **Icon rail:** 76 px wide, 52 px targets, active item = orange filled
  rounded square. Items: Live · Yappers · Sessions · Search · Settings (bottom).
  A Silly Lab feature may add one item of its own between Search and the spacer while it is
  switched on (#970, e.g. the slug's diary); the icon is drawn like the others, never an emoji.
  The TikTok Lab adds one item, "TikTok", while one of its ideas is on (#1064).
  Clicking the **current** tab does nothing on its main view, and from a sub-page (profile,
  transcript, calibration) goes back to the tab's main view, with no opening animation (#404).
- **Status pill:** Listening (green, pulsing) · Paused (orange) · Waiting for
  Overwatch (muted). While listening it names the match (#268): *In a match*
  (map · mode · time) · *Match over* (result, for the 90 s of post-match chat) ·
  *Between matches* ("the next match starts by itself at hero select"). The chat
  card says *Last match* after the result, until the next one starts.
- **Chat line:** time · channel · speaker (bold, channel colour) · text. Known
  players get a 3 px underline in their verdict colour and a faint gold row tint (transcripts),
  and in Live and transcripts a **name mark** (#519) in front of the name: a 16 px round mini
  sticker with the verdict's icon and colour (Bestie heart, Fun star, Meh face, Nope sign), or a
  hollow ring for "met before, no verdict". System lines about a known player get it too ("[x]
  started playing", at the end of "You endorsed x!"). Strangers, you and your crew get none.
  Inline, smaller than the line: the line height never changes. A click opens the familiar-face
  card as a popover.
- **"Look who's back!" strip** (the loudest thing in the app, #518): one slim strip right
  above the chat, always the same height, so the chat never moves. Loudest means **colour and
  motion, not size**: an orange "LOOK WHO'S BACK!" label and a chip per familiar face, newest
  first: name · verdict sticker · "last seen …" · first words of the notes; a new chip slides
  in with one orange pulse (none with reduced motion). More than three → a "+N" chip. Empty, it
  says "Familiar faces show up here." Nope players get a red chip in the same strip. Narrow
  window: name + sticker only. No "Got it": chips stay for the match and clear themselves when
  the next one starts; nothing in a match needs a click. **Hovering a chip** (after ~300 ms, so
  moving across the strip doesn't flash) shows a tooltip above it: "Last seen …" and their last
  3 typed lines from earlier matches, newest first, one row each cut with "…", each with its day
  (#740); no callouts, nothing from this match. None: "No earlier lines."
- **Familiar-face card:** the full card, opened from a chip as a popover (Esc or a click outside
  closes it): orange banner "LOOK WHO'S BACK!", name, verdict sticker, "Last seen … · N matches
  together · N yaps", first line of notes as a quote, the same last 3 lines as the chip's
  tooltip (#740), *Open profile*. Nope players: a compact card with a red border, the lines too.
- **Saved bar** (#220): "Saved · name: sticker · Undo" at the bottom for a few seconds. After a
  Nope with a line to show, one quiet button more, *Anyway…* (#747). Only its click opens a card
  in the bar: "Anyway. This also happened:", one line from a Fun or Bestie yapper with its small
  facts, *Another*, *Close*. No other words: nothing that sums up the evening or gives advice.
  An open card stays until Close or the next Saved message; Undo goes after its few seconds
  all the same.
- **Keycap chip:** small dark rounded label, e.g. `Ctrl Alt F`. Only shown when the user set that hotkey: none are set by default (#328).
- **Yap-o-meter:** striped orange bar, levels *Silent type · Casual yapper ·
  Certified yapper · Yap lord* (by yaps per match, thresholds are a detail).

## Vocabulary

| In the UI | In code / DB |
|---|---|
| yap(s) | chat message(s) |
| yapper(s) | player(s) |
| Yappers (nav) | Players view |
| verdict stickers Bestie/Fun/Meh/Nope | `friend/fun/neutral/avoid` |
| "Look who's back!" | familiar-face card |
| "Who's that?" | quick lookup |

**Never "typing".** Overwatch shows no typing indicator for other players; YapTracker only sees
lines that were **sent** and appear in the chat box. Say "writes in chat", "a new line", "chat" -
never "types"/"is typing". The only typing YapTracker knows is your own unsent input field (#254).

## Voice

Short, warm, a little cheeky. Never mean about players, never blames the user.

| Situation | Copy |
|---|---|
| No chat yet | No yaps yet. Suspiciously quiet lobby. |
| Listening, no new chat | Ears open. No new yaps right now. |
| Game not running | Waiting for Overwatch. I'll be right here. |
| Paused | Ears covered. Nothing is being saved. |
| Lookup, no match | Never met them. Want to add them? |
| Notes saved | Saved (with check icon) |
| Calibration hint | Be generous — a bit too big is fine. |

## Silly Lab (Settings → Experimental, #901)

Small experimental features, each one module in `src/yaptracker/silly/` with its own switch.
How to write one: the docstring of `silly/__init__.py`.

- **Off by default, off means off:** no timer, thread, network or CSS of its own.
- **One lab area** in Live's right column, with its own scrollbar. The chat, the "Look who's
  back!" strip and the layout never move, also with everything on.
- **Sleepy tiles (#935):** a tile with nothing to show and nothing to press says so
  (`lab.sleep(True, waiting line)`) and becomes one thin row below the awake ones. It wakes at
  once and lies down after 8 s, so nothing jumps while somebody reads.
- **Surprise me every evening (#936):** off by default. The evening's first match swaps its last 3
  picks for 3 new ones; what was switched on or off by hand stays that way.
- **At a glance.** In a match: one big thing, no click needed. Longer things wait for the queue.
- **Kaomoji and emoji are allowed inside the lab's tiles** (font `--yt-chat-font`), the second
  exception to "no emoji" after chat content. Not in Settings, buttons or anywhere else.
- Nothing moves while nothing happens: CSS `transform`/`opacity` once per event, never
  `infinite`, none with `prefers-reduced-motion`. No sound. No Blizzard art.
  (The one place with sound in the app is **Read chat aloud**, #982: its own switch in Settings,
  off by default, a Mute always in reach. Nothing else makes a sound.)
- **The six rules of #753 hold here:** never comment on a bad match, never count hate, never
  guess how the user feels, the same after a win and a loss, never judge a player by itself,
  never tell the user to change.
- Titles may be silly. Hints stay plain and short, and an AI feature's hint says what is sent.
  Only the Slug diary may send other players' typed lines, without names (#972, CLAUDE.md).
- **A tab of its own (#970):** a feature may bring one (`page=Page(label, icon, render)`), for
  things to read in one go, like the slug's whole diary. It is in the menu only while the
  feature is on, comes and goes without a restart, and says in words when it is empty. Switched
  off or crashed while open: Live opens.

## TikTok Lab (Settings → TikTok Lab, #1064)

Experimental videos YapTracker makes by itself from an evening, each idea one module in
`src/yaptracker/tiktok_lab/` with its own switch. How to write one: the docstring of
`tiktok_lab/__init__.py`.

- **Off by default, off means off:** no timer, thread, process or menu entry. The "TikTok" tab
  is in the menu only while an idea is on. "Draft after the evening" is one more switch.
- **The tab:** pick an evening (tonight or an older one), a card per idea, *Preview* makes a
  draft and plays it **with sound**, *Another one* takes other lines, *Make the video* copies it
  to the Videos folder and shows the done screen every clip has. At most 3 choices in view
  (Sound, and an idea's own); the rest under *More*.
- **Never while Overwatch runs:** nothing is drawn and no voice is made. A click then says
  "Ready after the game." and waits.
- **Drafts** live in the data folder (`tiktok-lab/drafts`, the last 10). A draft made by itself
  shows as a small count on the tab, never as a popup.
- **What a video may show** is decided in one place (`tiktok_lab/_night.py`): own and crew lines
  as "me" and "my duo", other players' as "somebody", never a name, never a flagged or deleted
  line, a Nope player's line, a note or a sticker, never a result. One test checks every idea.
- **Everything spoken is on screen.** A video with a voice shows "AI voice" in its footer,
  always (the voice model's license asks for it), and the done screen reminds of TikTok's own
  AI label. Only the PC's voices, no online voices. No voice downloaded: music and text only.
- **The slug acts** (#1116) when the user has short AI clips of her in `video-art/slug` in the
  data folder: their own files, never bundled or downloaded, and playing them sends nothing. One
  to three play, each for a sentence of hers it fits by its words, never for a line she quotes.
  The words stay on the paper above her. "She acts" under *More* switches it off; without clips
  the switch is off and greyed out, and its hint says where they go. No clip plays: the video is
  the drawn one, as before.
- A video with such a clip shows "AI video" in its footer ("AI video and voice" with a voice),
  its caption ends with the line that says how the clips were made, and the done screen reminds
  of TikTok's AI label with or without a voice.
- 1080x1920, 30 fps, inside `clip.SAFE`, 8 to 25 s, the first frame already shows the hook and
  has Overwatch in it. Music and effects are made by the app (`video_sound.py`): no sound files.
- The six rules of #753 hold, as in the Silly Lab. The app never posts or uploads.

## Every UI PR

Includes a screenshot of the changed screen in the PR body. Compare against
the mockup before opening the PR, and check the **Self-explaining** rules above:
empty state, hints, visible state, no hotkey-only actions.
