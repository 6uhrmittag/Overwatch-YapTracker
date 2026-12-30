# YapTracker — Overwatch chat & player memory

Repo: https://github.com/6uhrmittag/Overwatch-YapTracker (public)
Handover brief for Claude Code. You are starting cold; everything you need is here.

---

## Why this exists

Marv and his duo partner Void (Void uses they/them) play Overwatch together after work and
have a lot of fun with people in text chat. They want to **remember who they played with, what
those people said, and what they thought of them** — so they can greet them next
time ("hey, you're the Lúcio from Tuesday!").

YapTracker reads Overwatch's chat box from the screen (OCR), logs every message
locally, and lets them keep notes and verdicts on players. That's it.

Match stats and full lobby rosters are **not** our job — OverLooker (a separate,
already-installed tracker) covers those.

---

## How we work — read this before writing any code

This project **must ship**. The user's history: projects reach 90% and stall.
The rules below exist to prevent exactly that. They override your instincts.

### The user is playing while you work
Marv codes on this *during* Overwatch sessions. You work while a match runs
(~10 min); he reviews while the queue searches (~1–3 min). If nothing usable
appears quickly, the session is lost and so is momentum.

1. **Match-sized increments.** Every unit of work is one GitHub issue → one PR
   with **one visible outcome**, reviewable in under 2 minutes. Aim for
   ≤ ~300 changed lines. If an issue is bigger, split it before starting.
2. **Always deliver something.** Keep 3–5 small, ready issues in the current
   milestone at all times, so there is always a next quick win.
3. **Don't block on the user.** Don't ask mid-task. Make the reasonable call,
   note it in the PR under "Decisions I made", and continue. Only stop to ask
   for irreversible choices (data model changes once real data exists, deleting
   things). Batch questions into one message/comment.
4. **Don't compete with the game.** No heavy local work while the user plays:
   no local release builds, no model downloads, no benchmarks. CI builds.

### The one-hour rule (blocker protocol)
Interesting problems are the biggest risk. **Timebox every problem to 45 minutes
of effort.** When the timebox runs out:
1. Open (or update) an issue labelled `blocker` with what you tried and found.
2. Switch to the pre-decided fallback from the table below.
3. Move on. Do not return to the original approach in this milestone.

| Risk | Plan A | Fallback 1 | Fallback 2 |
|---|---|---|---|
| Screen capture | WGC **window** capture of `Overwatch.exe` (`windows-capture`) | WGC **monitor** capture + crop | `mss` (GDI) screenshot of the monitor |
| OCR quality | RapidOCR (ONNX, CPU) | Windows.Media.Ocr via `winsdk` | Ship with a "fix text" edit button; PaddleOCR GPU goes to `parked` |
| Native window / packaging | NiceGUI `native=True` + PyInstaller | NiceGUI as local server, opened in an Edge app window (`msedge --app=http://127.0.0.1:<port>`) | Plain browser tab |
| Channel detection (team/match/group) | Parse `[Team]`/`[Match]` prefix + prefix colour | Prefix text only | Store `channel = unknown`, still log the line |
| Duplicate lines | Fuzzy line matching (rapidfuzz) with neighbour context | Exact-match dedup within a 30 s window | Keep duplicates, hide via "collapse repeats" toggle |
| Match detection | Hero-select `ASSEMBLE YOUR TEAM` (start) + VICTORY/DEFEAT/POTG/endorse screen OCR (end) | Time gap (90 s after end, 5 min general) | `Ctrl+Alt+M` hotkey only |
| Speaker → player matching | Fuzzy match against known players + aliases | Exact case-insensitive match | Create new player; manual merge button |

### GitHub is the source of truth
The repo is already set up: milestones M0–M5, labels, the full v1 backlog as
issues, `parked` ideas, and a pinned **🗺️ Roadmap** issue. Use the `gh` CLI.
Don't recreate any of it; `tools/github-setup/` is only the record of how it was
made.

The planning chat also edits issues directly (as 6uhrmittag): filing, comments, ticks, Roadmap.
Re-read an issue right before you edit its body, so neither side overwrites the other's ticks.
Comments from the planning chat end with _(planning chat)_.

**Picking the next thing to do:**
1. Open milestone = the lowest-numbered one that still has open issues. Never
   work ahead into a later milestone while the current one has open issues
   (except `human` issues you're waiting on — work around those).
2. In that milestone, skip issues labelled `human`, `parked` or `needs-decision`
   and issues whose "Blocked by" issue is still open.
3. Prefer `priority`, then `quick-win`, then the lowest issue number.
4. Comment "Starting" on the issue, work on a branch `issue-<N>-<slug>`, open a
   PR that `Closes #N`.
5. **Push and merge yourself, unattended (hard rule).** Before you push, review the branch's
   diff and fix what it finds, so CI runs once per PR:
   - docs-only PRs (`*.md`, `docs/**`): no review
   - `/code-review high` only for capture, threads/concurrency, storage migrations/schema and the
     update/release pipeline, and for any PR over ~400 changed lines
   - everything else (reader, dedup, parser, UI, translation included): `/code-review low`
     (Marv, 2026-11-23, #592)

   Always type the level: a bare `/code-review` reuses the level typed last, so after a `low`
   PR it would review capture or a migration at `low` too.

   Fix every high-confidence finding before pushing; anything bigger becomes a `bug` issue in the
   current milestone. Note the review level and result in the PR under "Decisions I made".
   Then push the branch, open the PR, and once CI is
   green (and the closing checklist below is done), squash-merge it with
   `gh pr merge <PR> --squash --delete-branch`.
   Don't hand the merge back to Marv and don't wait for his review: he reviews the
   pre-release. Never force-push, and never `git reset --hard` (or otherwise throw away work)
   without asking Marv first.
6. **Don't idle while CI runs; up to two lanes.** While a PR waits for CI (about 3.5 min, about 7
   when it touches the installer; measured 2026-12-27, #1008), start the next issue on a fresh
   branch from `main`. Wait with **one** `gh pr checks <PR> --watch` (or
   `gh run watch`) in the background, never a `sleep` loop (#1008). A PR builds and tests the
   setup.exe only when it touches the installer, the updater, the build or the CI files (the
   `changes` job in `ci.yml`); `main` always does. You may run **two issues at once**, each in its own
   worktree, if they touch different files (check with `git diff --name-only`); never two PRs
   touching the same file at once (#592). Each lane merges as soon as its own CI is green.
   Before merging, check whether `main` moved under the PR into its own files (#494):
   `b=$(git merge-base HEAD origin/main); comm -12 <(git diff --name-only $b HEAD | sort) <(git diff --name-only $b origin/main | sort)`.
   Nothing printed: squash-merge right away, no new CI run (`main`'s own push CI still runs on
   the result; a red `main` stops the pre-release). Shared files (or `main` moved under the
   second lane): merge `origin/main` into the branch (never rebase), push, and wait for its CI
   to go green again.
   Once a lane's PR is merged, remove its worktree (`git worktree remove <path>`; never `--force`
   over uncommitted changes) (#1008).
7. **Effort:** routine steps (changelog, checklists, closing comments) need no deep thinking;
   keep reasoning short there and save it for the code (#592).

**Closing an issue — required, every time (Marv tracks progress in the issues):**
1. **Before merging**, go through the issue's "Done when" checklist and **tick every
   box that is really done** (edit the issue body: `- [ ]` → `- [x]`). **Re-read the issue
   right before ticking** (boxes get added while you work), and tick **box by box against what
   the PR did**: replace each box by its own text, never every `- [ ]` in the body at once
   (#640: two boxes added before work started were ticked but never built).
2. Post a **closing comment** on the issue: what was built (1–3 lines), the PR link,
   and for every box that is *not* ticked: why, and where it went — a new issue
   (`#N`), a `blocker`, or "dropped, because …". No silent leftovers.
3. Copy the checklist into the PR body ("Done when" section of the template) with the
   same ticks, so the review and the issue agree.
4. An issue with unticked boxes and no explanation must not be closed. If a merge
   closed it anyway, reopen it and fix the checklist first.
5. The PR's **"What you can see now"** bullets are the release notes (#239): short,
   user-visible, in the app's voice. Put the same bullets in `changes/<issue>.md` under
   `### <title> (#<issue>)` (#494, `changes/README.md`); never edit `CHANGELOG.md` in a PR, the
   pre-release job adds them there under the date. Nothing user-visible: one `- Behind the scenes: ...` bullet.
   The one exception: the `NEXT_VERSION` bump PR after a stable release adds the next
   `## v1.x: on the way to v1.x.0` heading to `CHANGELOG.md` by hand (#536).

**Labels:**
| Label | Meaning |
|---|---|
| `blocker` | Timebox hit; fallback in use. Explains what was tried |
| `bug` | Something that worked is broken |
| `human` | Only Marv/Void can do this (screenshots, play-testing) — don't start it |
| `needs-decision` | Waiting on Marv; put all open questions in one comment |
| `parked` | Good idea, not v1. Never implement without Marv's explicit OK |
| `priority` | Marv asked for this explicitly — do it first as soon as it's unblocked |
| `quick-win` | Fits in one match (~10 min of review-ready work) |
| `spike` | Research with a hard 45 min timebox; outcome = a line in `docs/decisions.md` |
| `ci` | Build, release, update pipeline |
| `ux` | Look & feel polish |
| `area:*` | capture · ocr · parser · storage · players · ui |

- New ideas (yours or Marv's) → new issue with label `parked`, no milestone.
- Bugs found mid-work → new `bug` issue in the current milestone; don't
  silently widen the PR.
- Keep `docs/decisions.md` short: one line per decision or dead end, with issue link.
- When a milestone's **code** issues are all closed: make sure a pre-release exists,
  move any remaining `human` issues to the next milestone (comment why), close the
  milestone, bump `MILESTONE` in `ci.yml` (after v1.0.0: `NEXT_VERSION`, in a PR that merges only
  **after** Marv's stable release is published: earlier, its note says "vX is out" too soon and a
  v(X+1)-pre build is offered before the stable it follows, #536), update the
  Roadmap — and **keep going** with the next milestone. Don't stop at milestone boundaries just because a `human` issue
  is open; only stop when every remaining issue is blocked on Marv.

**PR template** (`.github/pull_request_template.md`):
```
## What you can see now
- (1–3 bullets, user-visible)

## Done when (copied from the issue, same ticks)
- [x] …
- [ ] … → not done because … / moved to #

## Screenshot
(UI changes: screenshot, compared against docs/ui/mockup)

## Test it in 60 seconds
1. Download the artifact / latest pre-release (or Update now in the app, with Get test versions on)
2. ...

## Decisions I made
- ...

Closes #
```

### Which model for what
Marv, 2026-11-22:
- The main session runs on Opus (Marv sets it with `/model`). Don't ask him to switch.
- Delegate to a subagent and pass its model per task:
  - `fable`: open-ended investigations where the cause is unknown (capture drops, OCR misreads,
    performance profiling, a bug that survived one fix). Hand it the issue + evidence; it reports
    findings and a fix plan, the main session (or an `opus` agent) implements.
  - `sonnet`: docs-only, small UI tweaks, quick-wins with a clear spec, test-only changes.
  - `opus` (or inherit): everything else, incl. migrations, threads, update/release pipeline.
- Say in the PR under "Decisions I made" which model did the work.

---

## Scope

### v1 — the finish line
1. Capture the chat region, OCR it, dedup, store locally.
2. **Live** view: chat streaming in, and a **familiar-face card** whenever a
   known player speaks (name, verdict, last met, their notes). This is the
   heart of the app — it's what makes greeting people possible.
3. **Quick lookup**: search box with fuzzy name search. Covers players who
   didn't chat (the user reads a name off the scoreboard and types it in).
4. **Players**: verdict (`friend` / `fun` / `neutral` / `avoid`), free-text
   notes (autosave), first/last met, every message they sent, alias list,
   manual "add player" and "merge players".
5. **Sessions**: chat grouped by play session and by match — matches detected
   automatically from the screen (hero-select screen, VICTORY/DEFEAT screen,
   time gap), `Ctrl+Alt+M` as manual override — transcript view.
6. **Search** across all chat (SQLite FTS5).
7. **Settings**: chat-region calibration on a screenshot, OCR engine switch,
   sample rate, hotkeys, data folder, backup button.
8. Every chat line's **picture is kept**, so emoji/icons are never lost (#120).
9. **Open data export**: everything (sessions, matches, messages, players, metadata)
   as documented JSON + Markdown, optional anonymized names (#69; players-only #31).
10. **Yap snaps**: select chat messages → pretty PNG with style presets, colours,
   fonts and a hide-names toggle (#64, #65).

### Not in v1 — already filed as `parked` issues, ignore them
Video/recording import · Overwolf game events · reading OverLooker's files ·
Tab-scoreboard OCR / full rosters · tags · review queue · PaddleOCR GPU ·
installer · tray icon · statistics/charts ·
sharing notes between Marv's and Void's PCs (Void runs their own instance;
match export/import between instances is v2).

Anything new the user or you think of → a `parked` issue. Moving an issue from
`parked` into a milestone requires the user saying so explicitly.

---

## Milestones

Each milestone should fit in one or two evenings and ends with a working
pre-release.

**M0 — Skeleton & pipeline** *(first, before any OCR)*
- Repo scaffold, `pyproject.toml`, ruff, pytest, `.gitignore` (incl. `fixtures/private/`)
- App opens a dark window with the left nav rail and empty views
- GitHub Actions: tests on every PR; Windows PyInstaller build on every PR
  (uploaded as artifact); on push to `main` → GitHub **pre-release**
  `v0.<milestone>.<run_number>` with the zipped app
- `tools/update.ps1`: downloads the latest (pre-)release, replaces the app
  folder, never touches the data folder
- `human` issues: collect screenshots, check Overwatch chat settings

**M1 — Read a screenshot**
- Chat-region calibration on a screenshot (drag a rectangle)
- OCR + line parsing on a screenshot file → parsed lines shown in the UI
- Accuracy check against private fixtures; pick the OCR engine (timeboxed!)

**M2 — Live chat log** *(first moment of real value)*
- Live capture → change detection → OCR → dedup → SQLite
- **Zero-touch** (`priority`): YapTracker starts with Windows and waits (#45),
  capture starts/stops with Overwatch, matches and sessions are detected
  automatically, pause auto-resumes at the next match.
- **Me & my crew** (#74): own names and the crew (Void) are known — never greeted
  as familiar faces, own lines shown as "you".
- **Capture health** (#75): orange banner when recording stops, automatic restart,
  and *gap records* — lost time spans are stored and shown, never silent holes.
- First-start wizard (#76): find Overwatch → chat box → who are you.
  Marv *will* forget to press keys — a normal evening must need none.
- Live view streaming messages; pause hotkey

**M3 — Remember people**
- Players view, notes, verdicts, merge, manual add
- Familiar-face card in Live view; quick lookup with hotkey
- Spicy yaps (#77): flag possibly bad messages (Overwatch `[Report]` + manual), heads-up
  when those players return — never an automatic verdict

**M4 — Browse**
- Sessions/matches with transcripts, full-text search, full open-data export
- Yap snaps: selected messages → shareable PNG (styles last; parkable if tight)

**M5 — v1.0**
- Acceptance session (see Definition of done), README, `v1.0.0` stable release,
  close the milestone. Then stop.

---

## Release policy

Marv, 2026-10-16 (#454):
- Stable releases: v1.0.0, then one per closed milestone (v1.1.0 ...), plus patch releases
  (v1.0.1) for bad bugs.
- Every merge to main still builds a pre-release, named v<next minor>.0-pre.<run>
  (e.g. v1.1.0-pre.512). Before v1.0.0 they stay `v0.<MILESTONE>.<run>`; after it, set
  `NEXT_VERSION` in `ci.yml`.
- A stable release = promoting a tested pre-release (milestone closed + one real evening on it with
  nothing new). Since #514 (Marv, 2026-11-07): a **stamped rebuild** of the tested pre-release's commit,
  the stable version in `_version.py`, full CI on it; refused if the code differs (only tests, docs and
  CHANGELOG may), no "Same build as" line (workflow "Promote pre-release to stable"). No release branches.
- The app gets stable releases by default; test versions (pre-releases) only with
  Settings → About → "Get test versions".
- You never publish a stable release on your own: promoting is Marv's call (one line from him is enough).

---

## Hard guardrails

Overwatch uses Blizzard's anti-cheat. YapTracker must look, from the game's point
of view, like OBS or the Snipping Tool.

- **Screen capture only.** Never read game memory, inject DLLs, hook
  DirectX/Present, or attach a debugger.
- **No input to the game.** Never send keystrokes/clicks to the Overwatch window.
  Global hotkeys registered by our app (`RegisterHotKey`) are fine.
- **No overlay on the game.** The UI is its own window (second monitor or alt-tab).
- **Local-only.** No telemetry, no cloud, no uploads. Only network calls allowed:
  the app's **update check** (#46: once a day,
  on by default, switchable; only `api.github.com/repos/6uhrmittag/Overwatch-YapTracker/releases`).
  Since #773 (Marv, 2026-12-20): **Update now** downloads the new release's setup.exe inside the app
  (`update_download.py`), only on the user's click and only from
  `github.com/6uhrmittag/Overwatch-YapTracker/releases/download/...` and GitHub's release CDN it
  redirects to. Nothing is sent but the requests.
  Built exception (#263, v1.1): **optional** chat translation via DeepL API Free
  (`api-free.deepl.com/v2/translate`, `translate.py`) with the user's own key (only in local
  `config.json`), off by default, sending only the text of a line to translate: never names,
  pictures or ids. Tests use a fake client; no real DeepL calls in tests or CI.
  Since #567: auto-translate sends every line from others that isn't clearly in a language the
  user reads (DeepL's detection decides), and `api-free.deepl.com/v2/usage` is asked (key only, no
  chat data, at most every 10 min while Translate chat is on) for the month's character count.
  Built exception (#568, v1.3): **optional AI translation via OpenRouter**
  (`openrouter.ai/api/v1/chat/completions`, `ai_translate.py`) with the user's own key (only in
  local `config.json`), off by default (Settings → Translate chat → DeepL / AI). The same data as
  DeepL and nothing more: the text of the lines to translate plus the text of up to 5 lines before
  as context; never names, pictures or ids, and a system row OCR glued onto a line (it has names)
  is cut first (`auto_translate.outgoing`). Live is allowed (only a network call, no CPU/GPU work
  here). Only zero-data-retention providers that don't collect data
  (`provider: {zdr: true, data_collection: deny}`), and never endpoints with Google's "Safety
  Retention" (`ignore: ["google-vertex"]`, the only provider with them, #583); a monthly spend cap
  in US dollars stops it in words (spend kept in `data/ai_spend.json`); on error, timeout or cap
  DeepL takes over when its key is set. Tests use a fake client; no real OpenRouter calls in tests or CI.
  Since #584 Settings lists only models with such an endpoint, from OpenRouter's public
  `openrouter.ai/api/v1/endpoints/zdr` (`ai_models.py`): one GET, no key, no chat data, only while
  the AI engine is on and a key is set, never during a match, at most once a day, cached in
  `data/ai_models.json`; offline: a built-in short list. Tests block it (`conftest.py`).
  Built exception (#637, Marv 2026-11-26): **AI correction** (`ai_correct.py`) sends the
  **picture of a doubtful chat line** to a vision model through OpenRouter, with the same key
  and the same routing (zero data retention, no data collection, no Google Vertex). Two rules of
  the bridge changed for it: **names may go along in the picture** (one chat row as #120 keeps it:
  icon, name, text; nothing else from the screen, no DB data), and it runs **live, behind
  storing**: the line is stored and shown first, the correction comes once the line has
  stopped changing (about 4 s, #685); capture and
  reader never wait for the network. **On by default once an OpenRouter key is set**, switchable
  in Settings; without a key nothing changes. Only lines a trigger calls doubtful, a per-evening
  limit (300 lines) and the shared monthly spend cap. Never a silent overwrite: the OCR reading
  stays in `original_text`, a hand edit always wins. Default `anthropic/claude-haiku-5.5`,
  fallback `anthropic/claude-sonnet-5.5` (the #637 spike). Tests use a fake client.
  Built exception (#705, Marv 2026-12-08): **YAPPED's AI encore** (`yapped_ai.py`): one request
  through OpenRouter (same key, routing, monthly cap and spend file) when the user clicks for it
  in YAPPED, never by itself; the answer is kept for the year (`data/yapped_ai.json`), "roll
  again" makes one more. What goes out: the year's numbers and name-free top words (picked one by
  one in `facts`), and, if the user leaves that on, some of their **own typed lines and their
  crew's**, labelled "you"/"crew". Never a name, never another player's line, and no line with a
  known name in it (`names_nobody`; a nickname nobody ever had as a name can't be known). Without a key or on any error the template finale shows. Tests use
  a fake sender (`conftest.py` blocks the real one).
  Built exception (#902, Marv 2026-12-25): the **Silly Lab's AI** (`silly/_ai.py`): small jobs of
  experimental features through OpenRouter (same key, routing, monthly cap and spend file, model
  `anthropic/claude-haiku-5.5`), each feature off by default with its own switch, whose hint says
  what is sent. What goes out: numbers, map, mode, result, and the user's **own typed lines and
  their crew's**, never one with a known name in it. Never another player's line or name
  (`request` refuses anything else). At most 30 requests an evening for all of them together;
  nothing ever waits for an answer, and without a key or on any error a feature shows its house
  version. Tests use a fake sender.
  One exception inside it (#972, Marv 2026-12-26, "it's an experimental feature" and "this chat
  is considered public anyway"): the **Slug diary** also sends up to 6 typed lines of **other
  players** of that match (3 until #988, Marv the same day: "adding names or lines you should and
  can"), under nicknames the app gives ("a loud one"): never their names, no line with a known
  name in it, no flagged or deleted line, and none about the result or how somebody played
  (`slug.calm`). Only the features in `_ai.WHOLE_CHAT` may (`OtherLine`, made by
  `Lab.chat_lines`); every other lab feature is refused as before.
  The **TikTok Lab's ideas** (#1064, Marv 2026-12-29) use the same door and nothing more
  (`tiktok_lab/`, jobs named `tiktok.<idea>`): the same key, routing, cap, checks and the 30
  requests an evening shared with the Silly Lab. Only numbers, map, mode and the user's own and
  their crew's typed lines go out, never another player's line (none of them is in
  `_ai.WHOLE_CHAT`), though a video may *show* such a line as "somebody". Since #1110 (Marv,
  2026-12-30: "add an option to show player names. it makes it way more realistic", "swap
  player names for the hero character names") the TikTok tab has a choice **Names**: Hidden
  (the default), Player names (as they stand in chat, without a BattleTag's number) or Hero
  names (the hero somebody was on, where the app knows it). A name then stands only over a
  line in the picture (`Line.label`, `Night.labels`): never in the hook, the caption, the
  folder or file name or in what a voice says, never in what goes to an AI, and never a Nope
  player (also not under a misread of their name), a flagged or a deleted line. The choice
  is never saved (Hidden at every start, like Hide names of the clips, #789), and a draft
  the app makes by itself after the evening never has a name in it. Since #1109 a video can open on the user's **own logo** from `data\video-art`, as
  YAPPED's does (#852): the app still never bundles or downloads one. The slug's acts (#1116)
  are the user's own clips in `data\video-art\slug`, never bundled or downloaded, and playing
  them sends nothing. Each idea's hint says
  what is sent, and each has a house version without a key. Videos use only the PC's voice:
  no online voice (#1032) in a video until those providers' terms for publishing are checked.
  That holds for the TikTok Lab's videos. The **Voice** switch of a yap clip (#1133) uses the
  voices of Settings, Read chat aloud, online ones too (#1135, Marv 2026-12-30: "use the same
  voice as set in the settings. if set to online, use online"; his call, the providers' terms
  for publishing are still unread). With Voices set to Online a clip sends, through the door
  of #1032 (same key, routing, models, monthly cap and spend file), only the text of each line
  with names hidden as the clip hides them (the whole line, also where a long bubble is cut
  short), spelled out for the voice: never a name in front, a picture or an id, never a
  flagged line or a callout. A line without an answer is the PC's voice's; the
  clip says "AI voice" in its footer either way.
  The app never posts or uploads a video.
  Built exception (#982, Marv 2026-12-26): the **voice model download** for Read chat aloud
  (`voice/model.py`): only on the user's click in Settings, only
  `https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2`
  and GitHub's release CDN it redirects to; 128,774,318 bytes, SHA-256
  `82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427`, checked before unpacking
  into the data folder. Nothing is sent but the request. The voice itself runs on the PC
  (`voice/`, its own process): no chat text leaves the PC for this voice (online voices are their
  own exception, next). Tests block the download (`conftest.py`) and use a fake engine and a
  fake player.
  Built exception (#1032, Marv 2026-12-28): **online voices** for Read chat aloud
  (`openrouter.ai/api/v1/audio/speech`), with the user's own OpenRouter key, off by default
  (Settings → Read chat aloud → Voices: On this PC / Online). What goes out: the name of who
  speaks ("Noodle says") and the text of the line to be spoken, as one request, already spelled
  out for the voice (`voice/words.py`), other players' names and lines included, also lines with
  a known name in them (Marv, 2026-12-29, #1077: **names may go online**, so one voice says name
  and line; until then names and lines with a known name in them stayed on the PC). What
  identifies an account is left out of the text for every voice, the PC's too (#1096, Marv
  2026-12-30, `words.no_account`): a BattleTag goes out as its name only ("Noodle#12345" is
  "Noodle"), an @handle as "a handle", in the line, in the name in front and in a translation;
  the stored line keeps it. Never pictures or ids, never a flagged line or a callout. Same routing as the AI
  translation (`zdr: true`, `data_collection: "deny"`, `ignore: ["google-vertex"]`), the shared
  monthly cap and spend file. Only a fixed list of models, none of Google's:
  `inworld/inworld-tts-2-flash` and `mistralai/voxtral-mini-tts-3-1`. Checked 2026-12-28 with
  requests that had to be refused (#1036): `zdr`, `only` and `ignore` are applied to speech
  requests (a model without a no-retention endpoint answers 404); for `data_collection` alone
  there was nothing to test it against, so `zdr` is what the rule stands on. No answer in time,
  no key, an error or the cap: the PC's voice speaks the name and the line. Tests use a fake client; no real
  calls in tests or CI.
  Decided for later: the rest of the **OpenRouter bridge** (#326, parked). The app must work
  identically without it.
- **The repo is public.** Never commit screenshots or real chat logs — they
  contain other players' names. Real samples live in `fixtures/private/`
  (gitignored). Committed test fixtures are OCR-output JSON with names replaced.
  When a player's name is also an ordinary word and trips the private-names check,
  issue/PR/CHANGELOG text says 'a common word', never the word itself.
- **App and data are separate.** App in `%LOCALAPPDATA%\YapTracker\app`, data in
  `%LOCALAPPDATA%\YapTracker\data`. Back up the DB automatically before any
  schema migration.

---

## Environment

| | |
|---|---|
| OS | Windows 10/11 (PowerShell 5.1 + 7) |
| GPU | RTX 4090 **plus** AMD Ryzen iGPU (hybrid) |
| Monitors | Multi-monitor; YapTracker usually on the second screen |
| Game | Overwatch 2 via Battle.net, **borderless windowed** recommended; Fullscreen works when the picture isn't black (#598) |
| User | Experienced IT person, confident "hacking together" coder; wants a finished tool |

Hybrid GPU: DXGI Desktop Duplication (dxcam) often returns black frames when
adapters differ — that's why capture uses WGC. Don't suggest disabling the iGPU.

---

## Stack (decided — don't re-litigate)

- Python 3.12
- UI: **NiceGUI** in native mode (pywebview/WebView2), dark theme
- Capture: `windows-capture` (WGC)
- OCR: `rapidocr-onnxruntime`; Windows OCR via `winsdk` as fallback
- Text matching: `rapidfuzz`
- Storage: SQLite, WAL mode, FTS5
- Hotkeys: `RegisterHotKey` via a small ctypes wrapper
- Build: PyInstaller (one-folder) in GitHub Actions `windows-latest`

**Dev environment:** Claude Code runs in **WSL (Ubuntu)**; the app runs on
**Windows**. So:
- Clone inside the WSL filesystem (Marv: `~/workspace/Overwatch-YapTracker`), never under `/mnt/c` (slow, file-watch issues).
- Everything except capture, hotkeys and packaging is developed and tested in WSL.
- **Quick UI review without a build:** `python -m yaptracker --dev` runs NiceGUI in
  browser mode on `0.0.0.0:8080` with fake data (replay frames + a seeded demo DB).
  Marv opens `http://localhost:8080` in his Windows browser (WSL forwards localhost)
  and reviews during a queue. Mention the command in every UI PR.
- Windows-only parts (WGC capture, `RegisterHotKey`, window focus, PyInstaller)
  are behind interfaces with fakes for WSL, and verified via the CI Windows build /
  pre-release on Marv's PC. Never try to run them in WSL.
- `.ps1` files: ASCII only (Windows PowerShell 5.1 misreads UTF-8 without BOM),
  CRLF via `.gitattributes`.
- No heavy I/O straight on `/mnt/c` (e.g. backing up the live DB, bulk copies of debug frames):
  copy the files into the WSL filesystem first and work on the copy (a live-DB backup over
  `/mnt/c` failed with an I/O error).
- Disk (#1008): the WSL disk is a file on C: that grows by itself, so the real limit is the free
  space on C: (`df -h /mnt/c`), not `df /`. Look there before anything over about 5 GB and leave
  at least 100 GB free; otherwise ask Marv. Deleting files in WSL doesn't give the space back to
  Windows. Never resize or compact the WSL disk.
- An agent's worktree gets only `.env` and `fixtures/private/ocr-seq/` (`.worktreeinclude`; the
  real-names test needs them), not all of `fixtures/private/` (about 21 GB). A tool that needs
  the other private samples reads them from the main checkout, like `private()` in
  `tools/ocr_train/common.py`. Five older ones don't yet (`umlaut_check`, `fps_check`,
  `cpu_replay`, `signals_cost`, `extract_frames`): run those from the main checkout (#1013).
- Snap Chromium can't write to `/tmp`: point browser screenshots/tests at a folder under `$HOME`
  or the session scratchpad.

**Testability rule:** everything except capture must run and be tested on
Linux too. Put capture behind a `FrameSource` interface with a
`ReplayFrameSource` that feeds saved frames — that powers tests, CI and
development without the game running.

**Checks before pushing** (bugs that review/CI kept catching late, /insights 2026-11-26):
- New CSS variable, helper or module-level name: `grep` for it first (collisions, shadowing).
- Async/network code: read the inputs (e.g. the target language, settings) **before** the
  await/network wait, not after it.
- Tests never depend on tight timing (CI runners are loaded): poll/wait for the condition with a
  generous timeout instead of a fixed sleep.
- PowerShell test harnesses must work in Windows PowerShell 5.1 (piping a JSON array unrolls it:
  use `-InputObject` / `,@(...)`).
- A "faster"/"lower latency"/"less CPU" option ships only after measuring it beats the default;
  put the numbers in the PR.
- Review agents never `git checkout`/`switch`/`stash` in the shared checkout (they read with
  `git show origin/<branch>:<path>` or `gh pr diff`); check `git branch --show-current` before
  committing after an agent ran.
- Push only on pytest's own exit code (`pytest -q ... && git push`), never behind a pipe such as
  `| tail`, which hides a failure.
- Test runs (#1008). While working: only the tests of the touched code, with `-n 4` unless it's a
  single quick test. **One** full run (`pytest -n auto`) before the push, not after every fix;
  after a failure, only the failed tests again (`--lf`). One pytest run at a time across lanes
  and agents: they share the PC's cores, and Marv's game.
- No new Python packages without Marv's OK (app size, supply chain): look for a way without one,
  else ask him in one batched question.

---

## Pipeline

```
FrameSource (WGC, ~2 fps, chat ROI only)
  → change detector (skip identical frames; cheap diff/hash)
  → OCR (lines with boxes + confidence)
  → parser (channel, speaker, text; system lines → channel=system)
  → dedup (fuzzy vs recent lines, neighbour context; keep best reading)
  → player matcher (fuzzy vs players + aliases)
  → store (SQLite) → UI updates
```

**Chat line formats — verified on real 2560×1440 screenshots (details: #13):**

| Kind | Leading icon | Shape |
|---|---|---|
| Match chat | ◆ diamond (orange) | `[Name]: text` |
| Team chat | team icon (green = friendly colour) | `[Name]: text` |
| Team comms wheel | team icon | `Name (Hero): text` · `… to you: text` · `… to Other (Hero): text` · `Name (Hero) wants to stop the robot!` |
| System | ⓘ (yellow) | `[Name] started playing Overwatch.` · `You have joined a group!` · `You endorsed Name!` |
| Group chat | not seen yet | — |

- Brackets wrap the **name**, not the channel; channel = icon + colour.
  `[Match] …` only appears as the input prompt of an open chat box — ignore it.
- Colours are user settings → sample at calibration, never hardcode.
- Long messages wrap onto an indented line without icon → join them.
- Default chat region at 2560×1440: x 55–670, y 510–905 (see #10).
- There is **no** chat duration/opacity setting; chat fades → 2 fps sampling (a line stays ~9 s and is
  read every 1.5–3 s anyway, so 2 frames a second still see it 15+ times; Marv, 2026-10-11, #115).
- Strip trailing `[Report]` links; drop the half-cut top line of a scrolled chat.
- **Never silently drop emoji or game icons** (e.g. a ❤️ in match chat): mark them as `◇` in
  the text and keep the picture of every line (#120). Real emoji recognition comes later (#121).
- Match end: the centre `VICTORY!` / `DEFEAT` banner (outcome), fallbacks `PLAY OF THE GAME` / summary screens.
  The `[ATHENA]` subtitle is deliberately **not** read (optional setting, costly) — see decisions (#94).

---

## Data model

```sql
schema_version (version)
sessions       (id, started_at, ended_at)
matches        (id, session_id, started_at, ended_at, outcome NULL,
                map NULL, mode NULL,
                source)   -- 'heroselect' | 'endscreen' | 'gap' | 'hotkey'
players        (id, display_name, verdict NULL, notes TEXT, first_seen, last_seen)
               -- voice_pick NULL: picked on the profile for Read chat aloud (#982): 0-9 a plain
               -- voice, from 10 on a character (#1045); NULL: picks itself. `voice` is its
               -- old column (0-9 only), no longer used
player_aliases (player_id, alias)
chat_messages  (id, match_id, ts, channel, speaker_raw, player_id NULL,
                hero NULL, text, ocr_confidence, has_glyphs,
                flagged NULL,   -- flagged: 'overwatch' ([Report]) | 'manual'; hero from comms wheel
                translation NULL, translation_from NULL, translation_to NULL,
                translation_note NULL)
               -- DeepL's (#470): from = its language code ('ES'), to = 'EN'/'DE'; a new text drops it
               -- from == to: the AI's plain version of slang, note = its word note (#665)
               -- has_glyphs: line had emoji/icons (◇); picture at data/lines/<yyyy-mm>/<id>.webp (lossless, #120)
capture_gaps   (id, started_at, ended_at, reason)
               -- 'crash' | 'no_frames' | 'paused' | 'window_lost' | 'app_not_running'
chat_fts       -- FTS5 over chat_messages(text, speaker_raw, translation)
```

---

## GUI

**The design is decided: [`docs/ui.md`](docs/ui.md) + the mockups in
`docs/ui/mockup/`.** Read both before any UI work and match them — colours,
fonts, stickers, wording. The app must look good from the very first window
(#3); a plain default NiceGUI look is not acceptable, even temporarily.

In short: simple layout, Overwatch energy, slightly silly.
- **Silly lives in words, colours and motion. The layout stays boring.**
- Dark "night" ground, **payload orange** accent, chunky arcade buttons, cards
- Barlow Condensed 800 italic uppercase for headings/names, Nunito Sans for text
  (bundled with the app, no network at runtime)
- Verdicts are tilted stickers: Bestie · Fun · Meh · Nope
- UI vocabulary: yaps, yappers, "Look who's back!", "Who's that?"
- No emoji, no Blizzard fonts/logos/art
- **Self-explaining, no user guide** (#137): every empty view says what will appear, every
  setting has a one-line hint, every state is shown in words, nothing is hotkey-only.
  Rules in `docs/ui.md` → Self-explaining. The only written docs are the README quick start (#33).
- Every UI PR includes a screenshot

Hotkeys are **unbound by default** (Void + Marv, #328): every action has a button, and a user can
bind Pause, Start/End match, Who's that? and Save sample in Settings → Hotkeys if they want.
**Nothing in normal play may depend on a hotkey.**

---

## Test data

- `human` task for Marv/Void: 20–30 screenshots (and optionally one short clip)
  with chat visible — team, match, group and system lines, at their real
  resolution. Stored in `fixtures/private/`, never committed.
- Marv also has **full OBS match recordings** (kept on Windows, e.g. under
  `/mnt/c/Users/.../Videos/`). Don't ask him to cut them: `tools/extract_frames.py`
  (see its issue) turns them into 4 fps chat-region frames + 1 fps full frames in
  `fixtures/private/frames/` — the main input for replay tests, dedup and match
  detection. Extract when he isn't playing.
- From those, generate committed fixtures: OCR-output JSON with names swapped
  for fake ones, plus expected parse results.
- Unit tests: parser, dedup, matcher. Replay tests: frame sequence → expected
  message list.
- From M2 on, the app **collects its own samples** (#63): hard chat frames and
  match-signal frames land in `%LOCALAPPDATA%\YapTracker\data\debug\`, readable from
  WSL at `/mnt/c/Users/marvi/AppData/Local/YapTracker/data/debug/`. Use them for new
  tests instead of asking Marv for screenshots. Same privacy rules as `fixtures/private/`.
- **You are a vision model — use that for ground truth.** When a debug sample or
  frame needs an expected transcript, look at the image yourself (Read tool) and
  write the expected lines; Marv only spot-checks. No cloud OCR/LLM at runtime —
  the app stays local-only.
- Chat is English **and German** (umlauts, ß). Every OCR change is measured on both (#118).
- **Measurements on Marv's PC:** Marv plays with his own reading settings (e.g. best live in
  Quick Play) and they stay as he set them; never change a user's saved choice. If a measurement
  needs other settings (e.g. one match on *light* for the CPU goal), **ask Marv** in the issue to play
  a match that way; batch such requests into one comment (#115).
- Each new Overwatch season: refresh the game lists (`tools/refresh_game_lists.py`) and check
  the first evening's match signals in the log and debug frames (#318).
- **AI request budget during development** (Marv, 2026-11-29, #665): the OpenRouter test key
  (`.env`, `OPENROUTER_API_KEY`) is capped at **$5 in total**, the hard ceiling for all development
  requests together. Up to **$1 per issue** without asking; above that, ask on the issue first.
  Before a bigger eval, check the key's remaining credit (`GET openrouter.ai/api/v1/key`, field
  `limit_remaining`) and say in the PR what was spent and what's left. Keep eval sets small and
  reuse cached answers when a rerun changes neither the prompt nor the model.

---

## Definition of done (v1.0)

- [x] One real evening session (Marv + Void) produces a chat log they agree is
      correct enough to be useful (2026-10-16, #34)
- [x] They've written notes on at least three players, and the familiar-face
      card fired for someone they met before (card 2026-10-15, notes 2026-10-16, #34)
- [x] The whole evening needed **zero** YapTracker key presses or clicks
      (app already running via autostart; capture, matches, sessions automatic)
      (2026-10-04, #22; again on the acceptance evening 2026-10-16, #34)
- [x] Any time span that wasn't recorded shows up as a gap record, not a silent hole
      (test evening 2026-11-06: 8 short capture drops, all recorded, #506/#36)
- [x] FPS: YapTracker costs at most **~5 % of in-match FPS** (median of the `game fps … in match`
      log lines, running vs paused/closed, same graphics settings). On Windows 10 (GDI capture) up to
      ~10 fps is accepted, written in README → Known limits (Marv, 2026-10-06, #187/#319).
      CPU: with the **default reading settings** (Competitive: after the match; other matches: live light,
      tidied up when idle), YapTracker averages ≤ 15% of one core over an evening (target: powerful gaming
      PCs; CPU only - GPU OCR failed the real test and is out of v1, #219). A user who picks "best live"
      trades CPU for quality: then only the FPS bar applies (Marv, 2026-10-11, #115).
      Measured on Void's i9-9900KS / Windows 10 (2026-10-16): in match 10.5 %; the evening average
      (~19 %) is above 15 % mainly because of the after-match reading burst (by design, while the
      game sits idle in the menu: 44 % of the evening's CPU), second the between-match match
      signals - accepted for v1, improvements in #453 (v1.1). The evening average is the mean of the
      once-a-minute `cpu parts … (whole app N %)` lines, not of the reader's lines (#476).
      The FPS and CPU bars apply to the **defaults** only: "as fast as it can" has no FPS brake at all
      (complete chat beats FPS: app and OCR child at normal priority, no efficiency mode, 4 fps capture in a
      match, no back-off, no CPU gate; Marv, 2026-11-26, #652).
      FPS bar met 2026-10-16 (#34/#187); the CPU bar was missed (~19 %) and waived for v1 as above,
      follow-up #453
- [x] Update via `tools/update.ps1` works from any v0 pre-release to v1.0.0
      (2026-11-07: the release choice checked against the real list, in-app and update.ps1, #36;
      the install itself is tested in `update-script.yml` CI)
- [x] README: setup, calibration, hotkeys, known limits, tested resolution (#33)
- [x] `v1.0.0` released, M5 closed, everything else is `parked` (2026-11-07,
      https://github.com/6uhrmittag/Overwatch-YapTracker/releases/tag/v1.0.0)

When this list is done, v1 is done. Say so and stop. After v1.0.0: Marv picks the v1.1 scope from
the parked issues and creates the milestone. Until then, only `bug` issues on the stable release
are worked on (as v1.0.x patches, promoted per the release policy).
