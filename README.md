# YapTracker 🗨️

**Remember who you played Overwatch with — and what they said.**

YapTracker reads Overwatch's text chat from the screen, keeps a local log of every message, and lets you keep notes and a verdict on the people you meet. When someone you already know writes in chat, YapTracker shows you who they are, when you last played together, and what you wrote about them — so you can say hi.

![YapTracker's Live view: chat streaming in, and a "Look who's back!" card for a player met before](https://raw.githubusercontent.com/6uhrmittag/Overwatch-YapTracker/screenshots/readme-live.png)

> 🤖 **Disclaimer:** This project's code is 100% written by AI and driven by human ideas (plus a worrying number of Overwatch matches). Without AI it simply wouldn't exist — so take it or leave it. 💛

## What it is (and isn't)

- ✅ Chat log, player notes, verdicts, "Look who's back!" cards, "Who's that?" lookup, search, sessions with transcripts, exports, yap snaps
- ✅ 100% local: no account, no cloud, no telemetry
- ✅ Screen capture only (like OBS): no game memory access, no injection, no input to the game, no overlay on the game
- ❌ Not a stats or match tracker — use [OverLooker](https://overlooker.app/) for that

## Quick start

1. In Overwatch: text chat switched on. **Borderless Windowed** (Options → Video → Display mode) is recommended; Fullscreen works too, as long as YapTracker gets a picture (setup tells you if it doesn't).
2. Install with the command under [Install & update](#install--update). Answer **Y** to "Start YapTracker with Windows?": from then on it waits quietly until Overwatch starts.
3. On first start, the setup walks you through three steps: it finds Overwatch, you drag a box around the chat, and you add your own name and your crew (the people you queue with).
4. Play. Chat appears in **Live**; when someone you've met before writes in chat, their card pops up. Nothing needs a key press: Live says whether you're in a match, the match is over, or you're between matches, and a new match starts by itself at hero select.
5. Afterwards: **Yappers** for verdicts and notes, **Sessions** for the evening match by match, **Search** for that one line.

**Competitive costs your game nothing:** in ranked, YapTracker reads the chat **after the match**, and faces from it pop up then as "Look who was there!". Other matches are read live. Both are in **Settings → Reading**, with a third way, **Live, light**, that reads live at almost no cost.

Everything else the app explains where you need it. This README is the only written guide.

## Install & update

Requirements: Windows 10/11, text chat on. Overwatch in Borderless Windowed is recommended; Fullscreen works when Windows hands over a picture (see Known limits).

**Install:** download `YapTracker-<version>-setup.exe` from the [newest release](https://github.com/6uhrmittag/Overwatch-YapTracker/releases/latest) and double-click it. No admin rights needed. It asks whether YapTracker should start with Windows, puts it in the Start menu (and once on your desktop) and starts it. (Until v1.4.0 is out, the setup.exe comes only with test versions: take it from the newest pre-release on the [Releases page](https://github.com/6uhrmittag/Overwatch-YapTracker/releases).)

**Update:** YapTracker looks for a new version once a day. When one is out, **Update now** (in Live, or Settings → About) downloads it right in the app, with a bar and a Cancel button, while it keeps reading chat. Then YapTracker restarts with the new version and shows what's new since the one you had. In a match it waits for your click on **Restart to update**. Running a newer setup.exe yourself works too.

The app goes to `%LOCALAPPDATA%\YapTracker\app` and is replaced on every update. Your data in `%LOCALAPPDATA%\YapTracker\data` is never touched. YapTracker opens where you left it (screen, place, size, maximised), also after an update; **Settings → About → Reset window position** brings it back if it's ever out of reach. It shows up in the **Start menu** (kept up to date on every update) and gets a **desktop icon** the first time (delete it and it stays gone).

Installed with the old PowerShell script? Click **Update now** once more: that last run brings you onto the setup.exe way, nothing else to do.

### Uninstall

**Windows Settings → Apps → YapTracker → Uninstall.** It closes YapTracker and removes the app, its shortcuts and "Start with Windows". Then it asks whether to delete your data too: **No (the default) keeps it** in `%LOCALAPPDATA%\YapTracker\data`, in case you come back. Want a copy before you delete it? In YapTracker, **Settings → Your data → Back up now**, then **Open data folder** and copy the `backups` folder somewhere else: Yes deletes the whole data folder, backups included.

### Updates: stable or test versions

Stable releases (v1.0.0, v1.1.0, ...) are builds that already ran through a real evening. Every change in between is a test version (a pre-release, e.g. v1.1.0-pre.512). By default YapTracker sticks to stable releases; to get every new build, switch on **Settings → About → Get test versions**. Until the first stable release is out, every build counts.

### "Windows protected your PC" / Defender warnings

YapTracker isn't code-signed (a certificate costs money every year), so Windows doesn't know the file yet. When you run the setup.exe (or YapTracker the first time), SmartScreen may say **Windows protected your PC**: click **More info → Run anyway**. Defender occasionally flags apps packed with PyInstaller as suspicious, too. If you'd rather check before allowing it: the code is all here, and every release is built by [GitHub Actions](.github/workflows/ci.yml) from the commit it names, not on anyone's PC.

**If Defender removed YapTracker.exe** (YapTracker won't start, the file is gone from `%LOCALAPPDATA%\YapTracker\app`):

1. **Windows Security → Virus & threat protection → Protection history**, open the YapTracker entry, then **Actions → Allow on device**.
2. So it doesn't happen again: **Virus & threat protection settings → Manage settings → Exclusions → Add an exclusion → Folder**, and pick `%LOCALAPPDATA%\YapTracker\app`.
3. Reinstall (your data stays): run the newest setup.exe from the [Releases page](https://github.com/6uhrmittag/Overwatch-YapTracker/releases) again; it puts a missing `YapTracker.exe` back. On test versions, take the newest pre-release.

## Calibration

The setup asks you once to drag a box around the chat. Be generous: a bit too big is fine, too small misses long lines. "What I can read" next to it shows what YapTracker reads in that box, live.

![Drawing the chat box in the setup (demo picture, made-up names)](https://raw.githubusercontent.com/6uhrmittag/Overwatch-YapTracker/screenshots/readme-calibrate.png)

The box is kept as a share of the window, so it works at any resolution with the same aspect ratio. If Overwatch runs at a new size, Live shows a short hint; **Settings → Chat box → Calibrate** redraws it in a few seconds. Do it while Overwatch runs with chat visible (press Enter in the game if it faded).

## Hotkeys

None by default: capture, matches and sessions run by themselves, and every action has a button. If you want one of these without switching windows, set it in **Settings → Hotkeys**. They then work anywhere in Windows, also in Overwatch.

| Action | What it does |
|---|---|
| Who's that? | YapTracker to the front, ready to type a name in **Who's that?** |
| Pause / resume | Pause; resumes by itself at the next match |
| Start / end match | Only if YapTracker missed a hero select or a result screen |
| Save the last 20 s | Keep the last 20 s of chat as a debug sample |

Click **Change**, press the keys; **Clear** takes a hotkey away again. Any keyboard layout works (QWERTZ, Dvorak…): the letter you press is the one saved and shown. If another app already has a combo, Settings says so next to it.

## Your data

Everything lives in `%LOCALAPPDATA%\YapTracker\data` (**Settings → Your data → Open data folder**):

- `yaptracker.db`: the chat log, your yappers and notes (SQLite)
- `backups\`: a copy of the database every day (never during a match) and before every update of its format; the last 7 days plus one per week for 4 weeks
- `lines\`: the picture of every chat line, so emoji and icons OCR can't spell are kept (switch off in Settings if disk space is tight)
- `video-art\`: optional, your own `logo.png` (and `logo-dark.png` for light backgrounds) and `heroes\<hero>.png` for videos; YapTracker ships none and never sends them anywhere
- `debug\`: chat moments YapTracker found hard, kept 14 days and 1 GB at most, to make reading better later (switch off in Settings)
- `logs\`: what the app did, for when something goes wrong

**Restoring a backup:** close YapTracker, copy the backup over `yaptracker.db` (keep the old file somewhere first, just in case), start YapTracker again.

**Exports:** **Settings → Export** writes your yappers as `players.md` and `players.json`, or everything (sessions, matches, messages, players, gaps) as one documented JSON file plus Markdown, optionally with anonymized names. The format is described in [`docs/export-format.md`](docs/export-format.md), with an example from a made-up evening in [`examples/export/`](examples/export/).

## Privacy

Chat logs, line pictures and debug samples contain other players' names and messages. They are stored only on your PC and never uploaded anywhere. YapTracker goes online only for these:

- **Updates:** once a day YapTracker asks GitHub for its list of releases, to tell you when a new version is out (never during a match). When you click **Update now**, it downloads the new setup.exe from GitHub. Nothing else is sent. Settings → About → **Check for updates once a day** switches the daily look off.
- **Translate chat (off unless you switch it on):** with your own free DeepL API key (Settings → Translate chat), the text of a line you translate is sent to DeepL (`api-free.deepl.com`). With **Translate automatically** (on once Translate chat is on), so is the text of every line other players type, unless a check on your PC is sure it's in a language you read (Settings → I read): DeepL decides what's foreign, and a line it calls English or German shows no translation and isn't sent again. Your own and your crew's lines are never sent to be translated. Settings shows how many of the month's free characters are used (DeepL is asked for its count with your key and nothing else), and near the limit lines stop being sent by themselves. To help with slang, the text of up to 5 lines said just before it in the same match goes along as context (DeepL reads it but doesn't translate or charge it); game lines like "… started playing Overwatch" never do. A line that's only gamer shorthand (gg, ez, xD…) isn't sent at all. Only that text goes out, never a name, a line picture or an id. The key stays in `config.json` in your data folder. DeepL's own terms apply to what you send them.
- **AI translation (off unless you choose it):** instead of DeepL, an AI model via OpenRouter can translate (Settings → Translate chat → AI), with your own OpenRouter key. It gets exactly what DeepL would: the text of the lines and of up to 5 lines before them, never a name, a picture or an id. Only providers that keep nothing (OpenRouter's zero-data-retention routing, no data collection, and not Google Vertex, which keeps prompts its filters flag) are asked. The default model is Claude Haiku 5.5, with DeepSeek V4 Flash stepping in when it's busy. Settings lists only models that keep nothing; for that it fetches OpenRouter's public model list once a day while AI is on (no key, nothing of yours sent, never during a match). A monthly limit in US dollars (Settings, default $1) stops it; what it cost this month is shown there and kept in `ai_spend.json` in your data folder. If the AI can't answer (offline, slow, the limit), DeepL steps in when you have a DeepL key too. OpenRouter's and the model provider's terms apply.
- **AI correction (on once you have set an OpenRouter key):** a chat line the reader is unsure about is read once more by an AI model via OpenRouter (Settings → Reading → AI correction switches it off). What goes out is the **picture of that one chat row** as YapTracker keeps it: its icon, the name and the text, so a player's name is in it. Nothing else from the screen and nothing from your data. It happens after the line is stored and shown, only for doubtful lines, at most 300 a night, with the same routing (providers that keep nothing) and the same monthly limit. The reader's own reading is kept, and an edit by hand always wins. Without a key nothing is sent.
- **The experiments' AI (each off unless you switch it on):** some experimental features under Settings → Experimental, and the video ideas of the TikTok Lab, can ask an AI model via OpenRouter for a few words, with your key, the same routing and the same monthly limit, at most 30 requests a night for all of them. Each switch says what it sends: numbers, the map, the mode, the result, and some of your own typed lines and your crew's, never one with a name YapTracker knows in it. One of them, the Slug diary, also sends up to 6 typed lines of other players of that match, under nicknames the app makes up, never their names. Without a key each shows its house version.
- **YAPPED's AI encore (only when you click "Ask the AI"):** with your OpenRouter key, the last part of YAPPED can be written by an AI: a roast, three awards and a haiku. One request per click, with the same routing (providers that keep nothing) and the same monthly limit. What goes out stands on the slide before you click: your year's numbers and top words, and, if you leave that switch on, some of your own typed lines and your crew's. Never a name and never another player's line; a line with a name YapTracker knows in it stays on your PC (a nickname nobody ever had as a name can't be recognised). Without a key the house version shows and nothing is sent.
- **Read chat aloud (off unless you switch it on):** the voice is a 129 MB download from GitHub (`k2-fsa/sherpa-onnx`'s releases), started by your click, and it runs on your PC: no chat text leaves it. **Online voices (off unless you choose them):** under Settings → Read chat aloud → Voices → Online, a line is spoken by a voice from OpenRouter instead, with your own OpenRouter key. Then the name of who speaks ("Noodle says") and the words of the line are sent, other players' names and lines included, already spelled out for a voice, so one voice says both. A BattleTag in a line goes out as the name only ("Noodle#12345" is sent and spoken as "Noodle"), and an @handle as "a handle"; your PC's voice says them the same way, and your chat log keeps the full line. Never a picture or an id, and never a flagged line or a callout. Only providers that keep nothing are asked (the same routing as the AI translation), only two fixed models (Inworld TTS 2 Flash and Voxtral Mini TTS, none of Google's), and it counts into the same monthly limit. When no sound comes within 1.5 seconds, or the limit is reached, your PC's voice speaks the name and the line. A yapper with a voice picked on their profile is always spoken by your PC.

Nothing else is sent. Yap snaps can hide names with one switch, and exports can anonymize them.

## Known limits

- **Tested at** 2560×1440 and 3840×2160, the latter with Windows HDR on, on Windows 11 with an NVIDIA card. Other 16:9 sizes scale along; other aspect ratios need a calibration.
- **Windows 10** (and Windows 11 before 24H2) can't hand YapTracker just 2 frames a second; it would copy every frame the game draws. So there YapTracker copies only the chat box from the screen, twice a second (once a second while the chat doesn't change). Each copy makes the game wait a moment for the screen, so on Windows 10 YapTracker can cost the game up to about 10 fps. It also reads what's on screen: while another window covers the chat box, YapTracker doesn't read it (Live says so) and goes on once it's free. **Settings → About** says which way your PC reads.
- **Windows 10 / older CPUs:** if you notice stutter, use **After the match** (Settings → Reading; already the default for Competitive) for all matches. Between matches YapTracker can use about 20–25 % of one core while you're in the menus.
- **A black picture from the game window** (e.g. the game on the other graphics card): when it stays black (about 20 seconds; the game's own black start doesn't count), YapTracker reads the screen Overwatch is on instead, the same way, and says so quietly next to the fps in Live. It tries the window again at every match start and every few minutes between matches. **Fullscreen** often works like Borderless Windowed. If Windows gives only black there (window and screen), setup and Live say so in words: then switch to Borderless Windowed.
- **Languages:** English and German chat are measured (umlauts and ß included). Other languages aren't tested; chat in other scripts (Cyrillic, Korean…) may come out wrong.
- **Emoji and game icons** show as `◇` in the text; the callout icons YapTracker knows show as their emoji (👍 ➕ 📍 ⏪). Click a line to see its picture.
- **Lines can be missed** when chat scrolls or fades faster than it's read (it's read every 1.5 s), e.g. a burst of many lines at once, or a very bright background behind the chat.
- **Group chat** gets its own channel once YapTracker has seen the `[Group]` chat box open once; until then those lines say "Chat".
- **Matches** start at hero select and end at VICTORY / DEFEAT. If one is missed, a quiet gap starts the next one; **Start match** / **End match** fixes the rest. Pressing it twice, or before a long queue, leaves no empty match.
- **Reading after the match** keeps the match's chat in memory until it's over, then reads it in a minute or so. Quit YapTracker before that and it reads the chat at the next start (within 2 days). A crash loses it; Sessions then shows that time as not recorded.
- **Live, light** (Windows OCR) misses some lines and letters during the match. Once the game is idle, YapTracker reads the match again with the best reader and fixes them.
- **Unknown queue:** if hero select couldn't be read (glare, or YapTracker started mid-match), the match is read the lighter of your two settings.
- **Only who writes in chat:** players who never chat aren't logged (type their name in **Who's that?** to add them). No match stats, no full lobbies.
- **CPU:** reading chat costs about 16–18 % of one core over a 1440p recording, and an estimated 25 % at 4K. It always reads on the CPU, never on your graphics card: that's the game's. On Windows 11 it costs no measurable FPS; for Windows 10 see above.
- **Can't find the window?** Start YapTracker again: the running window comes to the screen your mouse is on. If your screens changed since last time (one moved, unplugged or switched off), YapTracker opens on the main screen.
- Windows only.

## License

MIT. Do whatever you like with it. Bundled fonts and libraries keep their own licenses, see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

YapTracker is a fan project. It is not affiliated with or endorsed by Blizzard Entertainment; Overwatch is their trademark.

## Development

Built with Claude Code — see [`CLAUDE.md`](CLAUDE.md) for the project brief, rules and scope, and the pinned 🗺️ Roadmap issue for progress.
