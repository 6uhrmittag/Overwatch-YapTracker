# Themes and your own CSS

Two ways to change how YapTracker looks (#981):

- **A theme** is a few choices: colours, shapes, a picture. You can share it. Settings → Theme.
- **Your own CSS** is a file on your own PC. It is experimental. Settings → Experimental.

Yap snaps, clips, receipts and YAPPED keep their own look.

## The theme file

A `.yaptheme` is a zip with `theme.json` and, if the theme has one, its picture. YapTracker also takes
the text of a `theme.json` alone.

```json
{
  "yaptracker_theme": 1,
  "name": "Moss",
  "author": "",
  "mode": "dark",
  "base": "#0c140e",
  "accent": "#5fbf77",
  "picture": { "blur": 0, "brightness": 100, "contrast": 100, "saturation": 100 },
  "panel_opacity": 100,
  "corners": "arcade",
  "buttons": "arcade",
  "headings": "arcade",
  "colours": {},
  "chat": {}
}
```

| Key | Value | Without it |
|---|---|---|
| `yaptracker_theme` | `1`, the version of this format | It isn't a theme |
| `base`, `accent` | A colour like `#7a6be8` | It isn't taken |
| `name`, `author` | Plain text, 40 characters | "Imported theme", nobody |
| `mode` | `dark` or `light` | `dark` |
| `corners`, `buttons` | `arcade` or `soft` | `arcade` |
| `headings` | `arcade` or `plain` | `arcade` |
| `panel_opacity` | 0 to 100 | 100 |
| `picture` | `blur` 0 to 50. `brightness`, `contrast`, `saturation` 0 to 200 | 0, and 100 each |
| `colours` | Single colours, by their name below without `--yt-` | Worked out |
| `chat` | `team`, `match`, `group`, `system`, `chat` | The usual ones |

- Every colour is written like `#7a6be8`. A number outside its range goes to the nearest end.
- Colours that are missing are worked out from `base`, `accent` and `mode`, and kept readable.
- The main text has to be readable on the cards, or the theme isn't taken.
- Your own chat colours beat a theme's.
- A key YapTracker doesn't know is left out. So is every other file in the zip. **A theme never has
  CSS, scripts, links or fonts.**
- `theme.json` can have 64 KB, the whole file 20 MB.

### The picture

- `picture.png`, `picture.jpg` or `picture.webp` in the zip. One picture, never a link.
- 15 MB, 40 million pixels and 16,000 pixels a side are the most.
- YapTracker keeps its own copy of the pixels, never the file itself.
- Blur and the other sliders are worked in once, when you save. They cost nothing during a match.
- The page and the panels cover more of the picture when the text needs that.

### Other imports

- **The Void** (Spicetify): the text its settings export. Its picture is a link, so it isn't loaded.
  Pick the file yourself.
- **Spicetify's `color.ini`**: every scheme with a `main` colour is a look, 24 at most. With more than
  one, you pick. `button` is the accent. `card`, `text`, `subtext` and `notification-error` are used
  where they can be read.

## Your own CSS

1. Switch on Settings → Experimental → **My own CSS**.
2. Answer **Keep this look?** with Keep. No answer in 15 seconds switches it off.
3. Edit `custom.css`. **Open its folder** shows it:
   `%LOCALAPPDATA%\YapTracker\data\themes\custom.css`. Save it, and the window follows in a second or two.

- It comes after the theme. The theme's own rule is `html:root`, so write yours that way, too:

  ```css
  html:root {
    --yt-accent: #7a6be8;
    --yt-radius-card: 6px;
  }
  ```

- **The variables below stay. Class names like `.yt-card` can change with any update.**
- **Nothing from the internet loads**: no fonts, no pictures, no `@import`. The window's policy forbids
  it, whatever is in the file. Put a picture or a font in as a `data:` address.
- The file is UTF-8 text, 256 KB at most.
- It is only for your own PC. Themes you export don't have it. Themes you import can't bring it.

### When you can't see something any more

- After an update and after every change of the file, YapTracker checks that the menu, the status and
  the chat can still be seen. If your CSS hides one, it goes off and Settings says so.
- It checks the status and the chat while Live is open, and the chat once it has a line. It never
  checks during a match, but after it.
- An open dialog has to be seen, too. A see-through layer over the window and `pointer-events: none`
  are fine.
- It can't catch everything, for example text in the colour of its background.
  **Empty `custom.css` and save it**: the look goes at once.
- Or start YapTracker with `--no-css`, also while it runs. Your own CSS is then off until you switch
  it on: `%LOCALAPPDATA%\YapTracker\app\YapTracker.exe --no-css`

## Variables that stay

`tests/test_own_css.py` checks that this list is complete. The usual values are in
[`ui.md`](ui.md) → Colours.

| Variable | Where |
|---|---|
| `--yt-night` | Behind everything, and the icon rail |
| `--yt-ground` | The page |
| `--yt-panel` | Cards |
| `--yt-panel-raised` | Cards on cards, the Saved bar |
| `--yt-panel-inset` | Fields |
| `--yt-panel-hover` | Chips, hovered |
| `--yt-line` | Thin lines |
| `--yt-line-strong` | Lines around buttons and fields |
| `--yt-text` | Main text |
| `--yt-text-soft` | Softer text |
| `--yt-muted` | Small text, icons |
| `--yt-faint` | Hints, times |
| `--yt-accent` | Fills and borders: buttons, the active tab |
| `--yt-accent-text` | Words and icons in the accent colour |
| `--yt-accent-light` | The second stripe of a meter |
| `--yt-accent-shadow` | The hard shadow under accent buttons |
| `--yt-on-accent` | Text on the accent |
| `--yt-new-yaps-ink` | Text on Live's "New yaps" button |
| `--yt-ok`, `--yt-ok-ground`, `--yt-ok-line` | Listening and Saved: words, behind, around |
| `--yt-danger`, `--yt-danger-ground` | Errors and Nope: words, behind |
| `--yt-banner`, `--yt-banner-line`, `--yt-banner-text` | Banners: behind, around, words |
| `--yt-shadow`, `--yt-shadow-soft`, `--yt-shadow-strong` | Under buttons and cards, switches, stickers |
| `--yt-keycap` | A hotkey's chip |
| `--yt-knob` | A switch's knob |
| `--yt-glyph`, `--yt-glyph-ink` | The chip for an icon in a chat line |
| `--yt-hit` | A search hit |
| `--yt-verdict-friend`, `--yt-verdict-friend-ink` | Bestie: fill and ink |
| `--yt-verdict-fun`, `--yt-verdict-fun-ink` | Fun |
| `--yt-verdict-neutral`, `--yt-verdict-neutral-ink` | Meh |
| `--yt-verdict-avoid`, `--yt-verdict-avoid-ink` | Nope |
| `--yt-team`, `--yt-match`, `--yt-group`, `--yt-system`, `--yt-chat` | The chat channels |
| `--yt-radius-card`, `--yt-radius-tile`, `--yt-radius-control`, `--yt-radius-field`, `--yt-radius-row` | Round corners, big to small |

A theme with a picture makes `night`, `panel`, `panel-raised` and `panel-inset` see-through inside the
window. To change those four there, write `html:root .yt-app { ... }`.
