# YAPPED 2026: research, brainstorm, design (#705)

A full-window, tap-through year in review made of yaps. This file is the paper design:
what the genre does, every idea we had, the slides we build, the personality cards and
the stats `yapped.py` must compute. All names and lines below are made up.

**Title check:** keep **YAPPED 2026**. It is short, it is the app's own word, and it reads as
"Wrapped" at a glance. The silly part goes in the subtitle: *"Your year in yaps. All {days_tracked} days of it."*

## 1. What the genre does

- **Discord Checkpoint 2025** is the closest model: pages you tap through like a story, then
  one of ten cards at the end. It is built from activity counts, not message content, and the
  season ends on a fixed date (Jan 15). We copy the shape: story pages, one of ten cards, a deadline.
- **Spotify Wrapped** calls itself "ultra personal and shareable". Every data story has its own
  share card, and it sorts you into one of a few groups (2025: six "Clubs" and a "listening age").
  The label is what people post, not the numbers.
- **Apple Music Replay** shows how short it can be: a seven-slide shareable video.
- **Steam Replay** compares you to "the average user" and ends in one summary image plus a
  badge for having watched it. The comparison is the reveal.
- **Duolingo's Year in Review** is plain personal stats: lessons, streak, minutes. Ordinary
  numbers are enough when the product has a voice.
- **GitHub Unwrapped** (by the makers of a video library) renders the year as an MP4 with three
  themes to pick from. A video is our stretch goal only.
- **Pacing (our reading):** short. One number per page, a few seconds each. Easy numbers first,
  people in the middle, the identity label second to last, the share picture last.
- **Reveal moments (our reading):** a page hides its number for a beat (count-up, flip, slam).
  The line under it is a joke about the number, never an explanation of it.
- **"Top X %"** is Spotify's most posted brag ("top 0.5 % of listeners" of one artist). People
  share it half proud, half as a joke about themselves. We have 2 users, so we parody it: your
  rank among the people in your own database.
- **The share card** is one picture that works without context: the label, 4-5 numbers, the title.
  Sharing is always optional and names are hidden by default.

## 2. Shared definitions

Every stat uses these. `lm` is the `live_messages` view (deleted lines are gone).

| Name | Rule |
|---|---|
| `DAY(ts)` | `date(ts, 'unixepoch', 'localtime', '-5 hours')`: an evening ends at 05:00 (`days.CUT_H`, `repo._day`) |
| `YEAR` | lines with `DAY(ts)` and matches with `DAY(started_at)` in `{year}-01-01 .. {year}-12-31`. The view stays in Settings forever, so every query has this window |
| `TYPED` | `hero IS NULL AND channel != 'system'`: chat somebody wrote. Same rule as `repo.player_messages` |
| `WHEEL` | `hero IS NOT NULL`: a comms-wheel line ("Hello!"). Always `channel = 'team'` |
| `SYSTEM` | `channel = 'system'`: endorsements, hero switches, friends coming online |
| `MINE` / `CREW` | `role = 'me'` / `role = 'crew'`. Your own lines have **no** `player_id`. The crew is a normal player row |
| `STRANGER` | a player with at least one line in `lm`, none of them with a `role` |
| `PLAYED` | a match with a line or an outcome (`repo._played`) |
| `DECIDED` | `outcome IN ('victory', 'defeat')`. Unknown outcomes never count in a win rate |
| `together(p)` | `COUNT(DISTINCT match_id)` of player p's lines, wheel included. The profile also counts hero switches, so its number can be 1 higher |
| `word` / `word key` | a word is a run of letters, after lowercasing and removing `[icon:…]` and apostrophes. Its key collapses every repeated letter ("funnn" = "fun", "uwwu" = "uwu", "gg" = "g"). Counted by key, shown as the key's most common spelling. Emoticons are not words |

Traps: `hero` holds misread values, so normalise it with `game_lists.hero()` and drop `None`.
About a quarter of the played matches have no `map`. `players` also holds rows without any
line in `lm`. A speaker of `?` is an unreadable name (#686) and never a player.

## 3. The full brainstorm

| # | Idea | | Why |
|---|---|---|---|
| 1 | Opener: "your year" is 3 months | kept | the joke the issue asks for |
| 2 | Total yaps as a count-up, compared to a novel | kept | the big easy number |
| 3 | "Top X %" of your own database | kept | genre parody, always computable |
| 4 | Word of the year | kept | strongest single fact about a yapper |
| 5 | 24h yap clock | kept | clear peak, good picture |
| 6 | Hello! counter with "nobody said it back" | kept | computable as a 20 s window, called an estimate |
| 7 | Your hero, from the wheel's `hero` | kept | text only, great one-trick roast |
| 8 | Map of yaps: crowned map and cursed map | kept | needs `map`, skip rule covers the gaps |
| 9 | Win rate when chatty vs quiet | kept | works both ways, plus a "no difference" line |
| 10 | Crew chemistry: you vs crew, who says gg | kept | the gg gap is huge and funny |
| 11 | Bestie podium by matches together | kept | honest small numbers are the joke |
| 12 | Look who's back: reunions | kept | counted from matches, see #13 |
| 13 | How often the familiar-face card fired | dropped | only in the log file, the DB doesn't store it |
| 14 | The Nope wall, blurred | kept | short, spicy, tap to reveal |
| 15 | Chattiest match as a scrolling replay | kept | uses the line pictures (#120) |
| 16 | Personality card reveal | kept | the genre's main event |
| 17 | Share card | kept | the ending |
| 18 | Endorsement ledger: given vs received | reserve | "You endorsed …" system lines are stored |
| 19 | Hero switch-aholics | reserve | count per match and most-left hero work |
| 20 | "Most dramatic switch" (tank to support) | dropped | the game lists have no hero roles |
| 21 | Languages heard | reserve | few lines, needs the translate setting on |
| 22 | First yap ever and the last one | reserve | sweet, but a quiet slide |
| 23 | Words you learned (plain-English notes) | dropped | too few notes, and most explain typos |
| 24 | The mystery yapper (#686) as a cryptid | dropped | a handful of lines at most |
| 25 | Emoticon census (":3" vs "<3") | dropped | emoticons are not words; the cute ones feed card 1 |
| 26 | Longest win and loss streak | dropped | match stats are OverLooker's job |
| 27 | Hours played | dropped | same, and capture gaps make it wrong |
| 28 | Blooper reel: lines the app misread | dropped | a joke about the app, not about you |
| 29 | Loved matches gallery | dropped | hearts are rarely used |
| 30 | Friends who came online most | dropped | names only, nothing to laugh at |
| 31 | Caps lock count, question count | dropped | tiny shares, kept as a personality rule instead |
| 32 | Busiest evening | dropped | folded into the yap clock's small print |
| 33 | An AI-written summary | dropped | new data leaving the PC, parked by the issue |

## 4. The show: 16 slides, plus the encore (17)

Arc: opener (1) → big numbers (2-5) → habits (6-9) → people (10-13) → the weird one (14) →
reveal (15) → encore (16, section 8) → share (17). A slide whose skip rule fires is left out. While fewer than 13 slides
remain, the reserves at the end of this section fill in, in their order, right before slide 15. Every slide shows its number as
plain text first, so the calm version (reduced motion) loses nothing.

**The Translator's slide (#754):** when the card (section 5) is The Translator, reserve R3
`languages` is no reserve: it is always in, right after slide 12 (among the people: the languages
they wrote in), not right before the reveal, where it would give the card away. It counts like any
slide toward the 13, and the fill-in doesn't add it a second time. Its skip rule stays; the card's
guard (≥ 3 languages) always meets it. For every other card it stays a reserve, as before.

**1 · `opener`** — *YAPPED {year}* / "Your year in yaps. All **{days_tracked}** days of it. 🎉"
Small print: "YapTracker was born on {first_day}. Before that, your yaps were lost to science."
- Visual: logo slams in tilted, confetti, the day count ticks up and stops far too early.
- Source: `days_tracked = julianday(max DAY) - julianday(min DAY) + 1` over `lm` in `YEAR`. If ≥ 300: "All 12 months of it."
- Skip: never (a tiny DB goes straight to the personality fallback, section 5).

**2 · `total_yaps`** — "You yapped **{my_typed}** times." / "That's {my_words} words. A novel has 80,000. You wrote the blurb. 📖"
Variant ≥ 80,000 words: "That's a novel. A bad one."
- Visual: count-up with screen shake on the last digit.
- Source: `COUNT(*)`, and words as `SUM(spaces + 1)`, from `lm WHERE TYPED AND MINE`.
- Skip: `my_typed < 50` (then the whole show is the short version, section 5).

**3 · `top_percent`** — "You're in the top **{my_top_percent} %** of yappers. 🏆" / "Among the {speakers} people in your own database. Still counts."
Variant rank > 1: "Rank {my_rank}. Somebody out-yapped you in your own app. Rude."
- Visual: a fake-serious leaderboard scrolls up, your row glows.
- Source: typed lines grouped by `COALESCE(role, 'p' || player_id, 's' || speaker_raw)`, rank of `'me'`. Percent = `max(0.1, 100 * rank / speakers)`, one decimal.
- Skip: `speakers < 20`.

**4 · `word_of_year`** — "Your word of the year: **{top_word}**" / "You wrote it {top_word_count} times. Nobody asked. 💅"
Then the runner-ups 2-5 pop in as small stickers.
- Visual: giant tilted sticker slams in, runner-ups bounce around it.
- Source: `TYPED AND MINE`, counted by `word key`. Not counted: a word of 1 letter (length of the word as written, so "gg" counts), and a word that is a stop word or whose key is one (English and German function words: the, and, you, ich, und, nicht…, about 110 in `yapped.STOP_WORDS`). Chat words like "gg" or "lol" **do** count: they are the point. Ties: more lines containing it, then the spelling by alphabet.
- Skip: `top_word_count < 10`.

**5 · `yap_clock`** — "Peak yap hour: **{peak_hour}:00** 🕘" / "{peak_share} % of your yaps happen then. Latest one: {latest_clock}. Go to bed." (e.g. 02:17)
Variant when nothing is later than 23:00: "Latest one: {latest_clock}. Very responsible."
- Visual: a 24-bar skyline, midnight to midnight from left to right (the round dial read like an upside-down clock, #727): bars grow hour by hour, the night is darker, the peak bar glows and carries its hour.
- Source: `strftime('%H', ts, 'unixepoch', 'localtime')` histogram of `TYPED AND MINE`. `latest_clock` = the latest local time in 00:00-04:59, else the overall latest.
- Skip: `my_typed < 100`.

**6 · `hello_counter`** — "You said Hello! **{my_hellos}** times. 👋" / "{hello_unanswered} got no answer. The wheel is a lonely place."
Variant when more than half were answered: "{hello_answered} people said it back. You are loved."
- Visual: speech bubbles fly out, most fall to the floor, a few bounce back.
- Source: `WHEEL AND MINE AND (text LIKE 'Hello!%' OR text LIKE 'Hallo!%')`. Answered (an estimate): in the same match, within 20 s after it, a line by someone else that is a wheel Hello!, or a typed line whose first word key is in `{hi, hey, helo, halo, yo, hola, moin, sup, heya, hai}`.
- Skip: `my_hellos < 20`.

**7 · `main_hero`** — "**{hero_share} %** {top_hero}." / "Have you met the other {other_heroes} heroes? They seem nice. 🎭"
Variant share < 60 %: "Your top hero: {top_hero}. You also see other people. Healthy."
- Visual: one huge name tag, the other heroes as tiny tags pushed off the edge.
- Source: `WHEEL AND MINE`, `game_lists.hero(hero)` counted (ties: alphabet). `other_heroes = len(game_lists heroes) - 1`.
- Skip: fewer than 50 wheel lines with a known hero.

**8 · `map_of_yaps`** — "👑 **{top_map}**: {top_map_matches} matches." / "Cursed map: {cursed_map}. {cursed_winrate} % wins in {cursed_decided} tries. Stop going there."
Variant when no map is under 45 %: "Lucky map: {lucky_map}. {lucky_winrate} % wins. Move in."
- Visual: podium of the top 3 map names, a crown drops, the cursed one gets a storm cloud.
- Source: `matches WHERE PLAYED AND map IS NOT NULL` by `map`. Top: most matches, then alphabet. Cursed / lucky: lowest / highest `victories / DECIDED` among maps with ≥ 8 decided matches (ties: more decided matches, then alphabet).
- Skip: fewer than 20 matches with a map. No cursed/lucky line if no map has 8 decided.

**9 · `win_vs_yap`** — three lines, picked by `diff = winrate_chatty - winrate_quiet` (points):
- `diff ≤ -3`: "You win **{abs_diff} %** more when you shut up. 🤐" / "Chatty: {winrate_chatty} %. Quiet: {winrate_quiet} %. Science has spoken."
- `diff ≥ 3`: "You win **{abs_diff} %** more when you yap. 📣" / "Keep talking. It's basically a strategy."
- else: "Yapping changes **nothing**." / "{winrate_chatty} % vs {winrate_quiet} %. You do it for love."
- Visual: two bars race, the loser falls over.
- Source: per `DECIDED` match, `n = COUNT(TYPED AND MINE)`. `yap_median` = median of n. Chatty: `n > yap_median`. Quiet: the rest.
- Skip: fewer than 40 decided matches, or a bucket under 15.

**10 · `crew_chemistry`** — "You: **{my_typed}** yaps. {crew_name}: **{crew_typed}**." / gg line, picked by who says it less:
- you less: "{crew_name} said gg {crew_gg} times. You: {my_gg}. Manners: outsourced. 🤝"
- crew less: "You said gg {my_gg} times. {crew_name}: {crew_gg}. Somebody has to."
- `min(my_gg, crew_gg) ≥ 0.8 * max(my_gg, crew_gg)`, checked first: "You both say gg. Disgustingly wholesome."
- Visual: tug of war, the rope slides to the bigger yapper. The gg numbers stamp in.
- Source: `COUNT(TYPED)` per role. gg = typed lines matching the word `g+g+(s|wp|ez)?`. `crew_name`: the crew name from Settings; with several names all `CREW` lines count together and the name is "your crew".
- Skip: `crew_typed < 20`.

**11 · `bestie_podium`** — "Your Bestie podium 🥇🥈🥉" / "Your longest friendship lasted **{podium_top_matches}** matches. It was beautiful."
Variant ≥ 10 matches: "{podium_top_matches} matches together. That's commitment."
- Visual: three steps rise, names drop on them with their verdict stickers. Example: PixelPanda, TofuTank, MoiraLisa.
  Under a name, in quotes, the first line of your note about them (#754): the first line with text, cut at a word to 28 characters (what fits on a step), one line. Shown only here, next to the name; a note can hold a name, so it is never on the share card or in the AI encore.
- Source: `STRANGER` with `verdict = 'friend'`. Order: `together` desc; among equals (#754: nearly everybody is met once) the ones with a note first (`players.notes` with text), then `traded` desc (section 7), then typed yaps desc, `first_seen` asc, `id` asc. Fewer than 3 Besties: fill with `fun`, same order (headline "Your podium"): a Bestie always comes before a Fun.
- Skip: fewer than 3 strangers with verdict `friend` or `fun`.

**12 · `look_whos_back`** — "**{reunions}** reunions. 🔁" / "{met_once} people met you exactly once. They're fine. Probably."
- Visual: the "LOOK WHO'S BACK!" strip, chips slide in fast, then one lonely tumbleweed.
- Source: per `STRANGER`, `m = together`. `reunions = SUM(m - 1)`, `returners = COUNT(m ≥ 2)`, `met_once = COUNT(m = 1)`, `yappers_met = COUNT(*)`.
- Skip: `returners < 3`.

**13 · `nope_wall`** — "The Nope wall 🚫" / "**{nope_count}** people. You know what they did."
Small print: "Overwatch offered a Report link on {spicy_lines} yaps this year."
- Visual: red stickers slam onto a brick wall. Names are blurred, a tap shows them. Never on the share card.
- Source: `STRANGER` with `verdict = 'avoid'`. `spicy_lines = COUNT(flagged = 'overwatch')`; no small print at 0.
- Skip: `nope_count = 0`.

**14 · `chattiest_match`** — "Your loudest match: **{loudest_yaps}** yaps in {loudest_minutes} minutes. 🔥" / "{loudest_yappers} people typed in it. Nobody touched the objective." (1: "1 person typed in it.")
Variant by outcome: victory "And you still won." · defeat "You lost. Obviously." · unknown: nothing.
- Visual: the match's lines scroll by fast as their real pictures (`lines/<yyyy-mm>/<id>.webp`), like the in-game chat. Calm version: the first 6 lines, still. A line without a picture file shows as text in the chat colours.
- Source (#754): among `PLAYED` matches with at least 20 `TYPED` lines (`LOUDEST_MIN`), the one where the **most different people typed** (`loudest_yappers`); ties: more `TYPED` lines, then earlier. Until #754 it was the most `TYPED` lines, and a match where two people had a lot to say to each other beat a whole lobby talking. Counting voices favours a lively lobby without the app judging any match or line (no verdicts, flags or words are looked at). Yappers = distinct `COALESCE(role, player_id, speaker_raw)`: you count, your crew counts (as one), wheel and system lines don't. Minutes from `ended_at - started_at`, left out if unknown.
- Skip: no match with 20 `TYPED` lines.

**15 · `personality`** — "You are…" (drum roll) → the card, section 5.
- Visual: all ten cards shuffle like a slot machine, slow down, yours flips with confetti and one screen shake. Calm version: the card fades in.

**16 · `share_card`** — "Show the world. Or just {crew_name}." Buttons: *Save picture* · *Copy* · *Hide names* (on).

**Reserves** (only shown to fill up to 12):
- **R1 · `endorse_ledger`** — "You endorsed **{endorsed}** people. 🫶" / "You got {endorsements_received} back. Generous. Or needy." Two piles of coins. Source: `SYSTEM` lines `LIKE 'You endorsed %'` and `LIKE 'Endorsement Received%'`. Skip: `endorsed < 20`.
- **R2 · `switch_aholics`** — "**{switches}** hero switches seen. 🔀" / "Most abandoned hero: {most_left_hero}. It's not you. It's them." A revolving door. Source: `hero_switches.find` over `repo.switch_lines()`, the same switch within 20 s once; most common `was` (ties: alphabet). Skip: `switches < 20`.
- **R3 · `languages`** — "Yaps in **{languages_heard}** languages. 🌍" / "You understood {foreign_lines} of them. With help." Flags-free: language names as stickers. Source: `translation_from != translation_to`. Skip: `languages_heard < 3`. With The Translator's card always in, after slide 12 (see the top of this section).
- **R4 · `first_and_last`** — "It began with this." / "And this is where {year} left you." The two line pictures, big. Source: first and last `TYPED AND MINE` line. Skip: `my_typed < 2`.

## 5. Personality cards

One card per database, always. `yapped.personality(stats)` is a pure function.

**Step 1, the fallback:** `played_matches < 5` or `my_typed + my_wheel < 30` → **The Fresh Spawn**.
The database is tiny: the show is the short version (opener, the card, the share card).

**Step 2, scores:** each card has a share and a bar. `score = min(3, share / bar)`. A card is in the
race when its score is ≥ 1 and its guard holds. Cards 1-7 also need `my_typed ≥ 50`, so a share is never taken from a handful of lines. Highest score wins. On a tie the card earlier in
this table wins. **Step 3:** nobody in the race → **The Certified Yapper**.

| # | Card | Colour | Roast | Share | Bar | Guard |
|---|---|---|---|---|---|---|
| 1 | 🎀 **The UwU Diplomat** | pink `#ff8fc7` | "Solves every fight with :3. It has never worked." | typed lines with a cute word (`uwu, owo, nya, hehe, rawr` as word keys, `:3`, `>w<`) / `my_typed` | 0.10 | |
| 2 | 🏁 **The gg Speedrunner** | green `#7ce38b` | "glhf, gg, wp, next. A complete emotional journey." | matches with a typed gg of yours / matches you wrote in | 0.50 | |
| 3 | 👋 **The Hello! Machine** | cyan `#00c1ff` | "Why write when a wheel can talk for you?" | your wheel lines / (wheel + typed) | 0.50 | |
| 4 | 🎠 **The One-Trick Pony** | purple `#b98cff` | "One hero. One love. Zero flexibility." | top hero's wheel lines / wheel lines with a known hero | 0.90 | ≥ 50 such lines |
| 5 | 🦉 **The Night Yapper** | indigo `#6f7bff` | "Peak performance after bedtime." | typed yaps from 23:00 to 04:59 / `my_typed` | 0.25 | |
| 6 | 🌍 **The Translator** | teal `#3dd6c3` | "Has been confused in {languages_heard} languages." | lines translated from another language per played match | 0.05 | ≥ 3 languages |
| 7 | 📢 **THE CAPS LOCK CAPTAIN** | red `#ff5c66` | "EVERY YAP IS AN EMERGENCY." | typed lines with ≥ 4 letters, all upper case / `my_typed` | 0.10 | |
| 8 | 🗿 **The Silent Tank** | grey `#7d8699` | "Says nothing. Judges everything." | `played_matches / my_typed`, i.e. under 1 yap a match; 3 when `my_typed = 0` | 1.00 | ≥ 20 played matches |
| 9 | 🎙️ **The Certified Yapper** | orange `#ff9c2a` | "No special skill. Just volume." | default | | |
| 10 | 🐣 **The Fresh Spawn** | yellow `#ffc83d` | "{played_matches} matches. Everybody starts somewhere." | fallback | | |

The assignment is total: step 1 and step 3 catch every database, and a zero denominator gives
share 0. Every card can be reached, e.g. 60 yaps in 100 matches → Silent Tank at 1.67, and no
yaps at all in 30 matches → Silent Tank at 3. The One-Trick Pony tops out at 1.11 on purpose:
YAPPED is about chat first, so the hero card only wins when no chat habit stands out.

**Checked on a real database** (card names left out, no spoilers): the user's lines give a winner
at **1.72**, a runner-up at **1.11** and the next card at 0.65. The crew's lines in the same
database, as a stand-in for the second instance, give a **different** winner at **1.75** with the
runner-up at 0.72. So the two users get different cards.

## 6. Share card

A PNG like Yap snaps (Pillow, bundled fonts), 1080 × 1350, night ground, the card's colour as a glow.

Framed like the end of a match (#729, variant B; the target picture is
`docs/ui/mockup/yapped-share-card.png`, drawn by `tools/mockups/yapped_share_reference.py`).
Words and shapes of our own: no logo, art, icon or font of the game.

- Top: an orange slanted tag **SEASON VICTORY!**, *YAPPED {year}*, "{days_tracked} days of Overwatch chat".
- Middle: the personality card (emoji, name, roast).
- Under it: the tag **PLAY OF THE YEAR** and the encore's tagline in quotes.
- A game stat strip with three chevrons: `played_matches` MATCHES · `victories` W / losses L ·
  HOME MAP: the most played map. A part without data is left out.
- Four slanted boxes: `my_typed` yaps · word of the year × count · `yappers_met` yappers met ·
  peak yap hour.
- Footer: the YAPTRACKER wordmark and the repo's address, small.
- **Centring rule (Marv):** the text of every tag and strip is centred by its visible glyphs, and
  the chevrons' tips sit on the same line. A test checks it to ±1 px.
- **Hide names** (on by default) only matters with it off: then "with {crew_name}" is added under
  the title. No other player's name is ever on the card, nothing from the Nope wall, and no note.

## 7. Stats spec for `yapped.py`

`compute(store, year, identity) -> Yapped`, read-only, one pass in a background thread. Every
field is limited to `YEAR`. A field a slide needs is `None` when its source is empty.

| Field | Type | Definition |
|---|---|---|
| `year` | int | the window |
| `first_day`, `last_day` | str | min / max `DAY` of any line |
| `days_tracked` | int | days from `first_day` to `last_day`, both counted |
| `evenings` | int | distinct `DAY` of any line |
| `played_matches` | int | `PLAYED` matches |
| `decided_matches`, `victories` | int | `DECIDED` matches; those with `victory` |
| `my_typed` | int | `TYPED AND MINE` |
| `my_words` | int | their words (spaces + 1 per line) |
| `my_wheel` | int | `WHEEL AND MINE` |
| `my_typed_matches` | int | distinct matches with a `TYPED AND MINE` line |
| `speakers` | int | distinct typed speakers (key as in slide 3) |
| `my_rank`, `my_top_percent` | int, float | rank by typed lines among them; `max(0.1, 100 * rank / speakers)` |
| `top_words` | list[(str, int)] | top 5 `(spelling, count)` by word key, slide 4's rules |
| `hours` | list[int] × 24 | `TYPED AND MINE` per local hour |
| `peak_hour`, `peak_share` | int, float | busiest hour (ties: later), its share of `my_typed` |
| `latest_clock` | str | "HH:MM", slide 5's rule |
| `night_share` | float | hours 23, 0-4 / `my_typed` |
| `my_hellos`, `hello_answered` | int | slide 6; `hello_unanswered` is the difference |
| `top_hero`, `top_hero_lines`, `hero_lines` | str, int, int | slide 7, after `game_lists.hero()` |
| `matches_with_map` | int | `PLAYED` matches with a `map` |
| `top_maps` | list[(str, int)] | top 3 maps by played matches |
| `cursed_map`, `lucky_map` | (str, int wins, int decided) | slide 8, ≥ 8 decided |
| `yap_median` | float | median of own typed yaps per decided match |
| `chatty` , `quiet` | (int matches, int wins) | slide 9's buckets |
| `crew_typed`, `my_gg`, `crew_gg` | int | slide 10; gg counted in lines |
| `my_gg_matches` | int | matches with a typed gg of yours |
| `podium` | list[(player_id, verdict, int together, int yaps, str note)] | up to 3, slide 11's order. `note`: the first line of `players.notes` that has text, cut at a word to 28 characters (`note_line`), `""` without one |
| (`traded`) | int per player | used only to order the podium: lines traded with you. Per match where both of you typed this year, the smaller of their `TYPED` lines and your `TYPED AND MINE` lines there (an exchange takes two: somebody who wrote once in your loudest match traded 1 line, not all of yours), summed over those matches. Wheel lines and lines outside a match don't count |
| `yappers_met`, `returners`, `met_once`, `reunions` | int | slide 12 |
| `verdicts` | dict[str, int] | strangers per verdict |
| `nope_ids` | list[int] | strangers with `avoid`, by `last_seen` desc |
| `spicy_lines` | int | lines with `flagged = 'overwatch'` |
| `loudest` | (match_id, int yaps, int yappers, float minutes or None, outcome, map) | slide 14, `None` without a match of 20 `TYPED` lines. Picked by `yappers` (distinct typed speakers, slide 14's key) desc, then `yaps` (its `TYPED` lines) desc, `started_at`, `id` (#754) |
| `loudest_line_ids` | list[int] | its typed line ids in order, for the pictures |
| `cute_lines`, `caps_lines` | int | card rules 1 and 7 |
| `foreign_lines`, `languages_heard` | int, int | `translation IS NOT NULL AND translation_from != translation_to`; distinct `translation_from` (card 6, reserve R3) |
| `endorsed`, `endorsements_received` | int | reserve R1 |
| `switches`, `most_left_hero` | int, str | reserve R2 |
| `first_yap_id`, `last_yap_id` | int | reserve R4 |
| `scores` | dict[str, float] | every card's score, for tests and the debug log |
| `card` | str | the card id from section 5 |
| `slides` | list[str] | the slide ids to show after the skip rules, in order |

## 8. The AI encore (added 2026-12-08, Marv)

A finale after the yapper card, written by an AI through OpenRouter with the user's own key:
a **roast** (2-3 sentences), **three mock awards**, a **haiku** and a **tagline** (also on the
share picture). One request (`anthropic/claude-sonnet-5.5`, a little thinking), only after
a click, kept for the year in `data/yapped_ai.json`; "roll again" makes one more.

- **Level 1, always:** the numbers and words YAPPED shows anyway, picked one by one in
  `yapped_ai.facts` (never the whole year: it has the podium's and the Nope wall's names). Top
  words only when they are nobody's name.
- **Level 2, a switch (on):** up to 60 of the user's own typed lines and 24 of their crew's,
  spread evenly over the year, labelled "you" and "crew". Lines shorter than 3 words stay here,
  and so does every line with a known name in it, however it is written (a speaker, a player,
  an alias, a name from the game's own rows). Own and crew: only speakers that are exactly a
  name in Settings. A nickname nobody ever had as a name can't be known.
- **Never:** a name, another player's line, a note (the podium's, #754: it can hold a name), a picture, an id.
- Without a key, over the monthly cap, offline or with an odd answer: the **template** finale,
  the same shape from the numbers. YAPPED never depends on the AI.
- The answer is made drawable for the share picture: plain Latin text, no emoji, cut to length.
