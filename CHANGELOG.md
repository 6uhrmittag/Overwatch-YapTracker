# Changelog

What changed in YapTracker, newest first, in plain words. Every merge is a pre-release on [GitHub](https://github.com/6uhrmittag/Overwatch-YapTracker/releases) with the same bullets as its release notes; `tools/update.ps1` installs the newest one and keeps your data.

## v1.4: on the way to v1.4.0

### 2027-01-01 · The slug's diary quotes a line as you fixed it (#1139)
- Slug diary: a page that quotes a chat line now shows that line as it is stored today. Fix a misread line and her quote is fixed too, in the tile, in her diary and in Copy.
- TikTok Lab: such a page can be in her videos again. Until now a fixed line made her page drop out.

### 2027-01-01 · Snaps and videos use a line as you fixed it (#1139)
- A yap snap, a yap clip and the clip's voice now use each line as it is stored the moment you make them: fix a misread line, then snap it, and the fix is in. The same goes for lines the AI corrected or "Read again" improved while the page was open.
- A line you deleted after picking it is left out. If none is left, the app says so instead of opening an empty snap.

### 2026-12-30 · Yap clips: the voices of Read chat aloud, online ones too (#1135)
- Yap clip, Voice: the voices are now the ones you set in Settings, Read chat aloud. Everybody sounds as they do there, and a voice picked on a profile wins.
- With Voices set to Online, the online voices read the clip. Only each line's text goes to OpenRouter, as the clip shows it. Then it works without the download and while Overwatch runs.
- A line the online voice doesn't answer is read by this PC's voice.

### 2026-12-30 · Yap clips: a voice reads the lines (#1133)
- Yap clip: a new **Voice** switch. This PC's AI voices read each line as it pops in, one voice a person, and the video gets sound.
- A clip with a voice says "AI voice" in its footer, and the done screen reminds you of TikTok's AI label.
- It needs the voice of Read chat aloud (Settings) and waits while Overwatch runs. Nothing is sent.

### 2026-12-30 · A test that failed now and then on Windows (#1091)
- Behind the scenes: a test of the PC load reading no longer fails by chance on a busy build machine.

### 2026-12-30 · TikTok tab: tidier (#1130)
- TikTok tab: Evening, Sound and Names are three rows of the same kind now.
- A card says what its video is before you make one, and a preview says how long it is and what sounds in it.

### 2026-12-30 · The slug acts (#1116)
- Put short AI clips of the slug into data\video-art\slug, and she acts out her diary in "Slug diary, read aloud": up to three clips a video, each for the sentence it fits.
- "She acts" under More switches it off. Without clips her video stays as it is.
- A video with a clip says "AI video" at the bottom and in its caption, and the app reminds you of TikTok's AI label.

### 2026-12-30 · TikTok tab: Names makes the previews again (#1127)
- TikTok tab: a click on Names makes the previews you see again, with that choice and the same lines. Before, it only counted for the next video.
- The buttons of Sound and Names have room around their words.

### 2026-12-30 · TikTok Lab: the last 30 drafts are kept (#1125)
- TikTok Lab: the last 30 drafts stay in your data folder now. It was 10.

### 2026-12-30 · YAPPED video and clips: logo and headlines stand in the middle (#1122)
- YAPPED video: your logo, the headlines and the share picture stand in the middle of the picture now. They were a bit to the left.
- Clips: the logo, the opening headline and the footer too.

### 2026-12-30 · The slug has her whole eyes (#1116)
- In "Slug diary, read aloud", a sliver was missing at the top of the slug's eyes. They are whole now.
- Behind the scenes: the slug video can read short clips of her from your own data folder. Nothing plays them yet.

### 2026-12-30 · TikTok Lab: headlines stand in the middle (#1120)
- TikTok Lab: every headline, and all else a video centres, stands in the middle of the picture now, like the logo. It was a bit to the left.

### 2026-12-30 · TikTok Lab: the logo stands in the middle (#1117)
- TikTok Lab: the logo and the hook on the opening card stand in the middle of the picture now, not a bit to the left.
- The small logo beside the footer words is gone: it was never in the middle and too small to read.

### 2026-12-30 · TikTok Lab: player names or hero names over the lines (#1110)
- TikTok tab: a new choice "Names". Hidden is as before; "Player names" shows the names as they stand in chat, "Hero names" the hero somebody played, where the app knows it.
- It is Hidden again at every start, and a draft the app makes by itself never has a name in it.
- Never a Nope player or a flagged line, and no name in the caption or the file name.

### 2026-12-30 · TikTok tab: every day has its own card state, and two videos are made at once (#1111)
- TikTok tab: a card no longer says "Making it" for another day's video. You can ask for several previews in a row; two are made at once and the others say "Waiting its turn".

### 2026-12-30 · TikTok Lab: your own logo in the videos (#1109)
- TikTok Lab: with a logo in your video-art folder, the videos open on a short card with it and the hook, and it stands small in the footer. A "Logo" switch on the TikTok tab turns it off; it is the same one as in YAPPED.

### 2026-12-30 · TikTok tab: every day has its own card state, and two videos are made at once (#1111)
- TikTok tab: a card no longer says "Making it" for another day's video. You can ask for several previews in a row; two are made at once and the others say "Waiting its turn".

### 2026-12-30 · The match clock is no chat line (#1108)
- Fixed: the game's clock behind the chat is no longer stored as a yap by "02" saying "47".

### 2026-12-30 · A flaky speed test of Live (#1093)
- Behind the scenes: a speed test judges the middle of five renders, not the slowest.

### 2026-12-30 · A flaky translation test (#1047)
- Behind the scenes: a test waits for the translated row for 5 s, not 0.3 s.

### 2026-12-30 · Settings counts yaps as Sessions does (#967)
- Fixed: the total under Settings → Your data counts typed lines only, like Sessions. Callouts and game rows are no yaps.

### 2026-12-30 · Read chat aloud: a BattleTag is read without its number (#1096)
- A BattleTag in a line ("Noodle#12345") is read out as the name only, and an @handle as "a handle". With online voices, that is also all that is sent.
- Your chat log keeps the full line.

### 2026-12-30 · The README says everything that can go online (#1056)
- Behind the scenes: the README's privacy list now has AI correction and the experiments' AI too.

### 2026-12-30 · TikTok Lab: Subtitles for nobody (#1099)
- New idea in the TikTok Lab, "Subtitles for nobody": two or three chat lines as the yellow subtitles of a very serious, empty film, with "(wind)" in between and "The end".

### 2026-12-30 · TikTok Lab: The last thing typed (#1085)
- New idea in the TikTok Lab, "The last thing typed": the clock runs up to the evening's last line you typed, the line pops in, and then the first one of the evening follows.

### 2026-12-30 · TikTok Lab: The audition (#1072)
- New video idea: one short line you or your duo typed gets an audition. Three characters say it in the spotlight, each sent off with "Next."
- The fourth hears "We'll call you." before it can speak.

### 2026-12-30 · TikTok Lab: No answer (#1070)
- New video idea: a line you or your duo typed waits alone while a timer runs up to the real wait, a dust ball rolls by, and then the answer pops in.
- It takes the longest wait of the evening (45 seconds or more); "Another one" takes the next longest.

### 2026-12-30 · TikTok Lab: Chat drama (#1074)
- New idea in the TikTok Lab: one short exchange from the chat as a tiny film, with narrator cards, a voice per speaker and a dry last card.
- With an OpenRouter key the AI writes the last card from your own and your duo's lines. Without one the house writes it.

### 2026-12-30 · TikTok Lab: Slug diary, read aloud (#1073)
- New idea in the TikTok Lab: the slug reads a page of her diary. The words appear as she says them, and the line she quotes pops in as a bubble.
- It's a series: every video shows the page's number, and older evenings can be picked.
- She always has her own voice, "Slug". Under More you can try and pick another one.

### 2026-12-30 · A game badge behind the chat is no longer read into a line (#848)
- Fixed: a round game badge under the end of a chat line no longer ends up in the line as "◇ 2".

### 2026-12-30 · TikTok Lab: the lab itself (#1067)
- New in Settings: a card "TikTok Lab" for experimental videos YapTracker makes by itself from an evening. Every idea has its own switch, all off at first.
- With one on, the menu gets a "TikTok" tab: pick an evening, preview a draft with sound, take "Another one", then "Make the video". Nothing is ever posted by the app.
- "Draft after the evening" makes one draft by itself once Overwatch has been closed for 5 minutes. Nothing is drawn while Overwatch runs.

### 2026-12-30 · A flaky test of the capture supervisor (#1005)
- Behind the scenes: a test that timed out on a busy PC no longer spends its time limit on retry waits.

### 2026-12-30 · Read chat aloud: voices no longer sound as if they talk over each other (#1078)
- Every spoken line, from the PC's voice or an online one, now comes out of one sound output, one after the other.
- Between two yappers there is a short pause (about 0.4 s), a shorter one when the same yapper goes on. A line after a quiet moment starts at once.
- Open logs says for every line when it really ended, and whether it was cut and why.

### 2026-12-29 · Read chat aloud: Settings shows only the voices that are in use (#1079)
- With online voices on and a key set, Settings hides "Voices on this PC", "Characters" and "Voice fits the hero". Your ticks are kept: they pick the backup voice.
- With "On this PC", or online without a key, everything shows as before. It switches at once.

### 2026-12-29 · Read chat aloud: one person, one voice for the whole match (#1077)
- A yapper keeps one voice for the whole match: the name and every line, also after a hero switch or a slightly misread name.
- Online voices now say the name too ("Noodle says"), so the name and the line go to OpenRouter together. Settings and the README say so.
- With online voices on, everybody gets an online voice, except yappers with a voice picked on their profile. "Voice fits the hero" only counts with the voices on this PC, and only for a hero known before the yapper's first line.
- If the online voice fails or the monthly limit is reached, the PC's voice speaks name and line, with the same backup voice for that yapper all match.

### 2026-12-29 · Star sign of the night (#1065)
- A day with 3 or more matches in Sessions has a new button, **Star sign of the night**: every match lights up as a star with its map and one line you typed, then the stars join and the night gets a silly name.
- It is there while the Star map is on (Settings → Experimental). Click the sky to skip to the end.

### 2026-12-29 · Private-names check trips on a common word (#1069)
- Behind the scenes: the local check for real names treats one more common word as the word it is.

### 2026-12-29 · Videos can have sound (#1066)
- Behind the scenes: a video can carry a sound track now, made by Windows' own encoder, and YapTracker can make simple notes and noises for it by itself. Nothing uses it yet; the TikTok Lab's videos will.

### 2026-12-29 · Online voices: short names with a digit or sign in them (#1062)
- Fixed: a line with a short known name like "K1ng" or "Mr_X" in it stays on your PC too.

### 2026-12-28 · Online voices: the evening's cost in the log (#1060)
- Behind the scenes: the match's log line also says what online voices cost since the app started.

### 2026-12-28 · Online voices for Read chat aloud (#1055)
- Read chat aloud can use online voices: Settings → Read chat aloud → Voices → Online (OpenRouter), with your own key. Off by default.
- Sixteen voices from two makers, each with "Try it". About 4 cents per 100 lines, inside the AI's monthly limit.
- Names never leave your PC: a line with a known name in it, and "Noodle says", are spoken by the PC's voice.

### 2026-12-28 · Online voices: which lines go online (#1053)
- Behind the scenes: with online voices on, a line without a known name in it is spoken by an online voice; the rest stays with the PC's voice. The row in Settings comes next.

### 2026-12-28 · Online voices: the voice's process speaks a line online (#1052)
- Behind the scenes: the voice's process can speak a line with an online voice, and the PC's voice takes over when that one can't. Nothing switches it on yet.

### 2026-12-28 · Online voices: asking OpenRouter for a line's sound (#1048)
- Behind the scenes: the part that asks OpenRouter for a voice, with a fixed list of models and voices; nothing uses it yet.

### 2026-12-28 · Read chat aloud: Voice fits the hero (#1050)
- New switch "Voice fits the hero": a yapper whose hero is known speaks as the character of its kind.
- A hero is known from a callout or a hero switch. A voice picked on a profile still wins.

### 2026-12-28 · Read chat aloud: a character for one yapper (#1045)
- A player's profile offers the seven characters next to the ten voices.

### 2026-12-28 · Sound that plays while it still arrives (#1041)
- Behind the scenes: a sound output for voices that send a line in pieces; nothing uses it yet.

### 2026-12-28 · Read chat aloud: seven characters (#1043)
- Settings → Read chat aloud has seven characters of our own to tick and try: Big knight, Little gremlin, Talking machine, Old soldier, Ghost, Pilot, Healer. Made on your PC from the voices you have.

### 2026-12-28 · Read chat aloud: a short word after a name is heard (#1037)
- "hii" right after "Noodle says" is spoken whole: a short line is no longer squeezed into one sound with the name.

### 2026-12-28 · Online voices: the rule and first samples (#1036)
- Behind the scenes: the rule for online voices is written down, and a tool makes samples and measures how fast they start.

### 2026-12-28 · Read chat aloud: a little faster on the PC (#1035)
- The voice makes a line with about 20 % less CPU.
- With "Say who is talking": a name the voice said before sounds at once, and the line follows as soon as it is made.
- Behind the scenes: the log says where the time went before a line was stored (waiting for the reader, reading, storing).

### 2026-12-28 · Read chat aloud: common phrases are ready before anybody types them (#1030)
- Read chat aloud: "gg", "gg wp", "glhf", "ty", "hi" and about 20 more common lines are made ahead for every ticked voice, outside a match, and kept beside the voice (about 22 MB). In a match they start at once and cost the PC nothing.

### 2026-12-28 · Read chat aloud: the name is its own sound (#1028)
- Read chat aloud: with "Say who is talking", the name and the line are now two sounds played as one. A short word after a name gets its full length, and a line that was said before is ready at once whoever says it.

### 2026-12-28 · Read chat aloud: a line said before is ready at once (#1024)
- Read chat aloud: the voice keeps the sounds it made this evening. "good game" by the same voice is made once and then starts right away, without work for the PC.

### 2026-12-28 · Read chat aloud: a switch to read my own lines too (#1025)
- Read chat aloud: new switch "Read my own lines too". Off at first; on, what you type yourself is read out as well, without your name.

### 2026-12-27 · Read chat aloud: the log says why a line was not spoken (#1022)
- Behind the scenes: when Read chat aloud leaves a chat line out, the log now says why (without the line's words).

### 2026-12-27 · Read chat aloud: "UwU" and "u2" are spoken (#1018)
- Read chat aloud: "UwU" and "OwO" are now spoken, and "u2" is read as "you too".

### 2026-12-27 · Read chat aloud: the end of a sentence is no longer cut off (#1017)
- Read chat aloud: a sentence is played to its end. Before, the last word was often cut off, because Windows starts a sound a little late.

### 2026-12-27 · Star map opens as a big sky (#1015)
- Silly Lab, Star map: click the sky in its tile and it opens big.
- In the big sky, every map you played is a button: click one and its stars join into its picture.

### 2026-12-27 · Themes: your own CSS (#981)
- Settings → Experimental → My own CSS: loads your own `custom.css` after the theme, and again when you save it. Off by default, only for your own PC.
- It asks "Keep this look?". No answer in 15 seconds switches it off, also when your CSS hides the question.
- After an update I check that the menu, the status and the chat can still be seen. If not, your CSS goes off and Settings says so.

### 2026-12-27 · Faster checks on every change (#1008)
- Behind the scenes: the rules for working on YapTracker now say how to run tests and wait for checks without wasting time, and a helper's copy of the project no longer takes 21 GB.

### 2026-12-27 · Faster checks on every change (#1008)
- Behind the scenes: the automatic checks of a change run their tests in two halves side by side, and build and test the setup.exe only when a change touches the installer, the updater or the build. Every test version still gets all of it.

### 2026-12-27 · Read chat aloud: a line is read about 1.5 s sooner (#1009)
- Read chat aloud: a chat line now goes to the voice as soon as it is read, so it is heard about 1.5 s sooner. Before, it waited 2 s to see whether its reading still changed.

### 2026-12-27 · Themes: make your own, with a picture (#981)
- Settings → Theme → New theme: pick a base colour, an accent, light or dark and the shapes. The whole window changes while you try, Save keeps it, Cancel puts the old look back.
- Put your own picture behind it, with blur, brightness, contrast, saturation and see-through panels. It can give you the accent colour, too.
- Text stays readable on every picture, and themes you export take their picture along.

### 2026-12-27 · Tests: a made-up name that is nobody's (#1002)
- Behind the scenes: a test name that had become a real player's name is replaced.

### 2026-12-27 · Read chat aloud: the log says where the wait goes (#1000)
- Behind the scenes: the log of a spoken line says how long the reader took to store it and how often it changed, to tune the wait before it is read.

### 2026-12-27 · Read chat aloud: lines are read in time during a match (#998)
- In a match the voice read lines up to 46 s late, because it waited for a free core. It now gets the second of CPU a line needs right away.
- A line that still can't be made in time is left out, not read late.

### 2026-12-27 · Themes: pick a look, import and export (#981)
- Settings has a Theme card: YapTracker, The Void (by @VoidCrowned) and Daylight, a light one. One click changes the look at once.
- Bring in a theme: a `.yaptheme` file, a Spicetify `color.ini`, or the text from The Void's settings. Export yours to share it.
- Your own chat colours stay when you change the theme. Yap snaps, clips and YAPPED look the same as before.

### 2026-12-27 · Read chat aloud: the buttons stand beside their voice (#996)
- In Settings → Read chat aloud, "Try it" and "Use it" stand right next to the voice they belong to.

### 2026-12-27 · Read chat aloud, step 4: measured (#986)
- Lines in a row are read with a shorter gap: the voice gets the next line ready while one still sounds.
- Behind the scenes: the log says what the voice costs (CPU per line, memory), and `tools/voice_cost.py` measures it.

### 2026-12-27 · Read chat aloud, step 3: sounds like people (#985)
- The voice reads chat the way you would say it: "gg wp ty" becomes "good game, well played, thank you", German shorthand like "kp" or "vllt" too. Emoji, kaomoji, icons and links are left out.
- New option **Read the translation**: a line with a translation is read in your language.
- A yapper's profile has **Voice**: pick the one that reads them, or leave it to pick itself.

### 2026-12-27 · Read chat aloud, step 2: the live chat aloud (#984)
- With **Read chat aloud** on, new chat lines from others are read to you in Live. Your own lines, callouts, system lines and flagged lines stay silent.
- Every yapper gets a voice and keeps it. When the chat is faster than the voice, old lines are skipped.
- **Mute voice** in Live stops it at once (Pause too). New options: read only people you know and your crew, and "Say who is talking".

### 2026-12-27 · Themes: every colour comes from one place (#981)
- Behind the scenes: the window's colours, corners, button and heading styles now come from one list, ready for themes.

### 2026-12-27 · Read chat aloud, step 1: the voice speaks (#983)
- New in Settings: **Read chat aloud**, off by default. Download the voice (129 MB, from GitHub, only when you click), then try 10 voices and tick the ones you like. Volume and speed are yours.
- The voice runs on your PC, in its own little process, only while the switch is on. No chat text is sent anywhere for it. "Delete the voice" removes it again.
- Reading the chat in Live comes next (#984).

### 2026-12-26 · Silly Lab: the slug has opinions now (#988)
- The slug's diary pages are no longer one recipe. She picks the most curious lines of the match and writes what a slug makes of them: "i do not know what a wahoo is, but it sounds like a noise a slug makes when the salt comes."
- She chooses from more of the chat. With an OpenRouter key, Slug diary now sends up to 12 typed lines per match (6 of yours and your crew's, 6 of other players'), still without names.
- Pages may be a bit longer, up to 280 characters.

### 2026-12-26 · Silly Lab: the slug knows who typed what (#979)
- In the slug's diary "the big one" is always you and "the other big one" your crew. Two lines of yours are no longer split between you and a made-up stranger.

### 2026-12-26 · Silly Lab: the slug reads the whole chat (#972)
- The slug's diary pages now quote the match's real chat: "a loud one typed WAHOOOO and the big one typed not again". Strangers get slug nicknames, never their names.
- With an OpenRouter key, Slug diary now also sends up to 3 typed lines of other players per match to the AI, without names. If you'd rather not, switch Slug diary off. Without a key nothing leaves your PC, and the slug quotes the chat by herself.
- Lines about winning, losing or how somebody played never make it into the diary.

### 2026-12-26 · Silly Lab: the slug's diary gets its own tab (#970)
- With Slug diary switched on, the menu has a new book: every page the slug ever wrote, newest evening first, each with its map, time and a Copy button.
- Switch the slug off and the tab is gone again, without a restart.

### 2026-12-26 · The PC's CPU load in the log (#975)
- Behind the scenes: the PC's CPU load is no longer "unknown" in a log line written right after another.

### 2026-12-26 · Silly Lab: the slug keeps her whole diary (#969)
- The slug no longer throws away older evenings' pages when a new evening starts. The tile still shows tonight's.

### 2026-12-26 · A slow window on a busy PC is said as such (#898)
- When the window takes long to open because the PC is very busy, a message now says so: "YapTracker is recording. Its window is slow to open because your PC is very busy. It should appear on its own." It closes by itself once the window is there.
- Behind the scenes: the window closing when YapTracker quits for an update is no longer logged as an error.

### 2026-12-26 · A slow window is left to open (#897)
- A window that is slow to open but still working is no longer ended and started from zero after a minute, and opening YapTracker again doesn't end it either. It is only tried again when its process died or is really stuck.
- Behind the scenes: the log now has the PC's CPU load and the window process's CPU time and priority next to the free memory.

### 2026-12-26 · Silly Lab: the newest tiles sleep too (#962)
- Your ghost, the star map, the mixtape, the switchboard, the radio and the first-word star lie down too while they have nothing to say.

### 2026-12-26 · Faces and names open quicker (#960)
- A familiar face, a click on a name, a sticker and a profile come up faster when you've met a lot of people.

### 2026-12-26 · Shift-click in Live leaves hidden callouts alone (#867)
- Picking lines in Live takes only what you see, as in a match's transcript: shift-click skips hidden callouts, and switching Callouts off un-picks them.

### 2026-12-26 · Mixtape shows corrected lines (#941)
- In the queue the tape shows the corrected text when one of your lines is fixed after the match.

### 2026-12-26 · Silly Lab: Switchboard: who is talking with whom (#940)
- New in Settings → Experimental: an old telephone switchboard. When somebody writes right after somebody else, or writes their name, a cable goes between the two.
- In the queue it shows the cables of the match. Yours is the thick one.

### 2026-12-26 · Silly Lab: a word nobody ever typed here before (#957)
- New in Settings → Experimental: when you type a word that is nowhere in your whole chat history, it shows up big.

### 2026-12-26 · Silly Lab: surprise me every evening (#936)
- New switch in Settings → Experimental: the evening's first match swaps in 3 random features. What you switched on yourself stays on.

### 2026-12-26 · Silly Lab: Old radio: which channel is on air (#948)
- New in Settings → Experimental: an old radio. Its needle swings to the channel people write in right now, and a small pin shows where you typed last.
- After the match the dial is dim and says which channel was heard last.

### 2026-12-26 · Silly Lab: shorter slug pages (#955)
- The slug's diary pages are shorter now, so one fits in a glance.

### 2026-12-26 · One count of yaps everywhere (#765)
- Sessions, the match header, Live and the receipt now count the same yaps: lines somebody typed. Comms wheel callouts and the game's own lines are still there, just not counted, so some old numbers get smaller.
- A day with nothing typed no longer offers "Print the receipt".

### 2026-12-26 · Silly Lab: Mixtape: your last chat on this map plays along (#941)
- New in Settings → Experimental: a cassette of your last match on this map. What you or your crew typed back then comes up at the same second of this match.
- It says when the next line comes, and in the queue what is on tape for next time.

### 2026-12-26 · Silly Lab: a star map of all your matches (#944)
- New in Settings → Experimental: every match you played is a star. The map you play now joins its stars into a constellation with its own silly name.

### 2026-12-26 · Silly Lab: your ghost learned to talk from your own yaps (#939)
- New in Settings → Experimental: your ghost mixes your newest yaps into one new thing per match. With your OpenRouter key an AI writes it.

### 2026-12-26 · The newest hero is known (#891)
- Hudson is in the hero list now, so callouts with that name are recognized and a misread name is put right.

### 2026-12-26 · A quicker first look at who's who (#943)
- After a start, the first familiar face, profile or Yappers list comes up much faster when you've met a lot of people.

### 2026-12-26 · Yappers opens right away, however many you've met (#942)
- The list shows the first 100 people and a button for 100 more. Search, filters and sorting still look at everyone.

### 2026-12-26 · A name in the chat opens the right player (#855)
- When a line turns out to be somebody else's, a click on its name opens the menu of the player it belongs to now, in Live and in a match's transcript.

### 2026-12-26 · Silly Lab: sleepy tiles (#935)
- Experimental tiles with nothing to say right now lie down: one thin row below the others, so what matters is on top.
- They get up again the moment something happens.

### 2026-12-25 · The private-names check knows one more common word (#900)
- Behind the scenes: the check that keeps player names out of the public code no longer trips over a common word.

### 2026-12-25 · IOU goblin: keeps the promises you typed (#930)
- A small, serious goblin holds up a promise you typed, like "next time i play mercy", until the match is over. When somebody who chatted in that match writes again, he holds it up again. "Done" or "Not a promise" sends it away for good. Switch it on in Settings → Experimental.

### 2026-12-25 · Tea timer: how long the queue usually takes (#931)
- New in Settings → Experimental: in the queue a cup of tea says "usually about 3 min · enough for 1 tea". It is the middle one of your own last 20 waits in this queue. Under 5 waits it says that it doesn't know yet.

### 2026-12-25 · Sourdough: a jar that rises every evening (#915)
- New in Settings → Experimental: a sourdough jar rises one line every evening you play and never shrinks. Its bubbles are words you typed tonight.
- After 10 evenings it is a loaf with a face on your shelf, and a new jar starts.

### 2026-12-25 · The egg: cracks once a minute (#914)
- New in Settings → Experimental: every match gets an egg, with a new crack every minute. When the match is over a tiny pixel guy hatches, and this evening's guys sit in the nest.

### 2026-12-25 · PSST plate: somebody wrote your name (#903)
- New in Settings → Experimental: when somebody writes your name, a tile turns orange and says YOU! until you type or 60 s are over.
- Nobody calls? Then it shows the newest question nobody has answered yet.

### 2026-12-25 · Haunted shell: your old lines whisper (#910)
- New in Settings → Experimental: a hermit crab with one shell per map. It counts your visits and whispers something you typed on this map before, with a Copy button.

### 2026-12-25 · Prophecy: something you typed becomes an ancient scroll (#913)
- In the queue one of your or your crew's own lines turns into scripture: "omw" becomes "and lo, they were upon the way". With a copy button. Switch it on in Settings → Experimental.
- With an OpenRouter key the AI writes the scroll and gets only that one line. Without a key the house oracle does it.

### 2026-12-25 · Barcode snail: a match clock with the chat on her trail (#909)
- A snail crosses the tile in 15 minutes, with a stripe on her trail for every yap. Between matches she shows how long you wait. Switch it on in Settings → Experimental.

### 2026-12-25 · Pocket phrasebook: three tiny phrases in their language (#908)
- Somebody writes Spanish, French, Portuguese, Italian, Polish, Dutch, German or Turkish: you get 3 short phrases to type back, each with what it means. Never for a language you read. Switch it on in Settings → Experimental.

### 2026-12-25 · Slug diary: one diary page per match (#912)
- A slug writes one silly diary page about each match, ready in the queue. Flip back through tonight's pages and copy the best one. Switch it on in Settings → Experimental.
- With an OpenRouter key the AI writes it from the map, mode, length and up to 5 of your and your crew's own lines, never from the result. Without a key the slug writes her own.

### 2026-12-25 · Goodbye bouquet: a gg to copy (#911)
- New in Settings → Experimental: when the match is over you get one gg line with a Copy button. It says bye to people you gave Bestie or Fun, if they wrote in this match.
- With your OpenRouter key an AI writes the line. It gets the map and your own old gg lines, never a name.

### 2026-12-25 · Lamp moths: every yap is a moth round the lamp (#906)
- Every new yap lands as a moth in its chat colour and leaves after 60 s. A dark lamp means you missed nothing. Switch it on in Settings → Experimental.

### 2026-12-25 · Hero bento: who pinged what (#905)
- New in Settings → Experimental: a lunch box with the last 3 heroes heard in chat, what they pinged, how often and how long ago.
- Somebody swapped? It shows "Genji → Sombra".

### 2026-12-25 · Goldfish: one giant sign with the last thing the chat said to do (#904)
- A goldfish holds up the last important word from chat: SWAP?, GROUP UP, PUSH, WAIT, HEAL?, GG or GLHF. It sinks after 30 s. Switch it on in Settings → Experimental.

### 2026-12-25 · Sticky paw: your own note comes back (#907)
- New in Settings → Experimental: in the queue you give a paw a note, like WATER or your own words. When the next match is over it holds the note up until you press Done.

### 2026-12-25 · Silly Lab: a card for experiments (#902)
- Settings has a new card, Experimental: small silly things for the right side of Live, each with its own switch. All of them are off until you switch them on.
- "Surprise me" switches on 3 of them, "All off" ends the party.

### 2026-12-25 · The window opens on a busy PC too (#896)
- YapTracker's window now starts at normal priority and only steps back for the game once its page is up. Before, it started behind everything else, and on a PC at full load it could take minutes to appear.

### 2026-12-25 · A kaomoji the AI reads right is kept (#893)
- When AI correction reads a kaomoji with letters or shapes the chat reader doesn't know, like `つ` or a table flip, that reading is now taken. Before, it was thrown away and the line kept digits and stray letters in their place.

### 2026-12-25 · A badly read line by nobody you met is not kept (#887)
- A line that could hardly be read, by a name nobody in the match has, is no longer stored, and no player is made for it. It waits for a better reading while it's on screen; your own lines, your crew's and lines by people who already spoke are kept as before.
- The evening's line in the log counts these under "seen but not stored".

### 2026-12-25 · One chat row read in different ways is one line (#887)
- A line that is hard to read, like a kaomoji, is stored once: when the same row of the chat box is read differently from one moment to the next, the readings become one line with the best one as its text. Before, each reading could become a line of its own.

### 2026-12-25 · A kaomoji no longer turns a chat line upside down (#887)
- A line with a table flip or another kaomoji in it is read as it stands. Before, such a row could be read upside down: the name came out backwards and the line was stored with a made-up player.
- Brackets after a name are a hero only when Overwatch has that hero. A "(...)" in what somebody typed stays in the text and no longer makes a team callout by a made-up hero.

### 2026-12-25 · AI correction leaves kaomoji alone (#887)
- A line that is mostly symbols, like a kaomoji or an emoticon, keeps the text that was read: the AI no longer makes up a kaomoji of its own. A misread name on such a line is still fixed.

### 2026-12-24 · YAPPED video: the number is there from the first frame (#884)
- A slide with a big number shows it right away, together with the line above it: no screenshot or first look without it.
- The hook's number now says what it counts, "chat lines logged in 2026": everybody's lines, not only the ones you typed.
- Without an AI encore the hook is your text, your logo and the number, with no chat bubble.

### 2026-12-23 · The window-place keeper follows a new window: tested on Windows (#882)
- Behind the scenes: a test on a real window for a window start that was tried again.

### 2026-12-23 · Opening YapTracker again brings its window (#878)
- If YapTracker runs without a window (it couldn't open one), starting it again now makes it try once more. Before, nothing happened.

### 2026-12-23 · YAPPED's video: a hook with your year's number, the crew's colour, the logo in the footer (#876)
- YAPPED's video starts with your year's number of chat lines counting up and one big bubble: your play of the year, or without an AI encore your own most loved line. The lines somebody answered with "lol" are gone.
- In every video your crew's bubbles have their own colour, so a duo's chat is no longer orange from top to bottom. An own line in YAPPED's hook takes your chat colours.
- Your small logo stands in the footer of YAPPED's slides, next to "made with YapTracker", instead of under the story bars.

### 2026-12-23 · A window that doesn't open is noticed (#877)
- When YapTracker's window doesn't come up within a minute, it tries once more and then tells you in a plain Windows message. Recording goes on meanwhile.
- If your PC is low on memory, the message says so.
- A window that fails while starting no longer ends YapTracker and its recording.

### 2026-12-22 · A steadier test for the YAPPED video (#870)
- Behind the scenes: a test of the YAPPED video no longer fails now and then when another test is still drawing in the background.

### 2026-12-22 · A group leader's name stays covered in a real line (#858)
- "Show the real line" now also covers names that only the game's own chat rows hold, like a group leader's, when your video is made from one match or picked lines.

### 2026-12-22 · Shift-click leaves hidden callouts alone (#863)
- Picking lines in a match takes only what you see: shift-click skips hidden callouts, and switching Callouts off un-picks them.

### 2026-12-22 · A line hidden by AI correction leaves Live right away (#776)
- When AI correction hides a fading line that was read once more as nonsense, Live drops the row within a second instead of showing it until the feed is rebuilt.

### 2026-12-22 · A sticker from the card or profile shows right away (#854)
- Set a sticker on the "Look who's back!" card or on a profile: their lines already on screen get the mark at once.

### 2026-12-22 · "All lines" leaves out what the chat hides (#857)
- "Make a video" then "All lines" takes the chat you see in the match: no game messages, and callouts only when the Callouts switch is on.

### 2026-12-22 · The private-names check knows a callout word (#861)
- Behind the scenes: the check that keeps real player names out of the code no longer trips over a comms-wheel word that was once misread as a name.

### 2026-12-22 · The typing line is told by its words alone (#759)
- Behind the scenes: the check that looked for the chat's typing field in the picture is gone: it never found it in a tall chat box, and in a tight one it let a few old lines be stored twice.

### 2026-12-22 · Make a video of a whole day (#817)
- Sessions: a day with a loved match has a "Make a video" button. The chat of its loved matches becomes one video, or parts when it's long.
- With several loved matches, a card with the match's name shows where each one starts.

### 2026-12-22 · A sticker shows on their lines right away (#758)
- Give somebody a sticker from their name in the chat: their lines already on screen get the mark at once, in Live and in Sessions, and Undo takes it off again.

### 2026-12-22 · Your logo in the YAPPED video (#852)
- With your `logo.png` in the video-art folder, the YAPPED video shows it big in the hook, on the first card and above the share picture, and small in the corner in between.
- A new "Logo" switch next to the video format turns it off. The share picture you save as a PNG stays without a logo.

### 2026-12-22 · The real line before the punchline (#845)
- Yap clips: a new "Show the real line" switch under More (off at first) flashes the real chat line before the last bubble. Names stay covered; if that isn't sure, the clip stays as it was.
- Covered line pictures no longer show a leftover ":", a game badge under the line, or half a letter beside a covered name.

### 2026-12-22 · The hook shows big bubbles too (#844)
- The first 2.5 seconds of a yap clip, its parts and the YAPPED video show their chat lines as the same big bubbles as the clip, on the same ground, standing in the middle of the room under the hook text. No more cut-out line pictures.
- YAPPED's hook still names nobody else: other players are "Player 1", "Player 2" or the hero they played, and a line with a known name in it is left out.

### 2026-12-22 · The hook shows big bubbles too (#844)
- The first 2.5 seconds of a yap clip, its parts and the YAPPED video show their chat lines as the same big bubbles as the clip, on the same ground, standing in the middle of the room under the hook text. No more cut-out line pictures.
- YAPPED's hook still names nobody else: other players are "Player 1", "Player 2" or the hero they played, and a line with a known name in it is left out.

### 2026-12-22 · Yap clips in big bubbles (#843)
- A yap clip's lines are big chat bubbles now, readable on a phone: who said it above the bubble, a round avatar beside it (your own hero picture when you have one, else the player's number or "ME"), on a ground with soft colour blobs. Parts look the same.
- The bubbles stand together in the middle of the picture and move up smoothly as lines come in; the newest line is always in view, older ones fade out at the top.

### 2026-12-21 · Big bubbles: the drawing (#842)
- Behind the scenes: videos can soon show each chat line as a big bubble with a round avatar and its speaker above it, on a ground with soft colour blobs. Nothing uses it yet.

### 2026-12-21 · Your logo in videos: much bigger, and a dark one for light grounds (#840)
- Your logo now stands big at the top of a video, about 440 px wide, and the text moves down to make room.
- Put a `logo-dark.png` next to `logo.png` and light looks use it, so a white logo no longer vanishes.

### 2026-12-21 · Your own logo and hero pictures in yap clips (#833)
- Put your own logo.png and hero pictures into the video-art folder (More → Open folder in the clip dialog): the logo shows at the top of the hook and on the last picture, a hero's picture on their lines. YapTracker ships no such pictures.
- More → Logo switches the logo off.

### 2026-12-21 · Every video starts with a hook (#830)
- Yap clips and YAPPED's video start with 2.5 seconds that say what this is ("this happened in an Overwatch lobby"), with up to three chat lines popping in.
- The lines are their real pictures from the game where I'm sure every name is gone: other players become "Player 1" or the hero they played, a name in the text gets a box. Not sure: the line is redrawn. Never while a match runs.
- Under More: "Start with a hook" (on) and "Another hook" for a different text.

### 2026-12-21 · Hook: names covered in a line picture (#827)
- Behind the scenes: a chat line's picture can be shown in a video with every known name gone: the speaker is cut out and a label ("Player 1", or the hero) stands there, a name in the text gets a box. Not sure where a name is: the picture isn't used. The hook that shows them comes next.

### 2026-12-21 · Hook: the frames in front of a video (#828)
- Behind the scenes: 2.5 seconds for the start of a video: one plain text on top, up to three chat lines popping in on the beat. Switched on in the dialogs next.

### 2026-12-21 · Video art: a folder for your own logo and hero pictures (#832)
- Behind the scenes: `data\video-art` holds your own logo.png and hero pictures for videos. YapTracker ships none; drawing them into the videos comes next.

### 2026-12-21 · Hook texts, and YAPPED says what it is (#829)
- YAPPED's captions say what this is: an app logs my Overwatch chat, this is my year.
- YAPPED's video: the first number says what it counts ("Chat lines I typed in Overwatch in 2026").
- Behind the scenes: the texts for the hook at the start of every video. The hook itself comes next.

### 2026-12-21 · TikTok kit: gaming hashtags, and emoji in the YAPPED video (#824)
- The mood hashtags are gaming tags now (#overwatchclips, #gamingontiktok, ...): the old ones (#chaos, #sus) pushed clips into feeds that have nothing to do with games.
- YAPPED's video draws the emoji it has a picture for (💀 😂 😭 👍 ❤ ...) instead of dropping every one.

### 2026-12-21 · YAPPED's video: lighter, and never during a match (#822)
- YAPPED's video dialog lets go of its pictures when you close it (it kept a few hundred MB before).
- During a match it draws nothing and says so; the preview comes by itself once the match is over.

### 2026-12-21 · Clip dialog: the 60 s length is gone (#820)
- Length is Auto, 15 s or 30 s again: 60 s cut parts exactly as 30 s does, so it was a choice that did nothing.

### 2026-12-21 · YAPPED as a video: one part per chapter (#816)
- The YAPPED video dialog has a choice: **Best of, 60 s** or **Chapters**: you, your habits, your people and the finale as "Part 1/4" to "Part 4/4", with every slide your year has.

### 2026-12-21 · Multi-part clips (#815)
- **Make a video** now takes up to 80 lines, or the whole match with **All lines**. What does not fit one video becomes parts: "Part 1/3", cut where the chat pauses, each ending on the next part's card.
- The folder then has part-1.mp4, part-2.mp4, ... and a caption for each; the done screen lets you pick the part.
- Length has a 60 s choice.

### 2026-12-21 · Multi-part clips: numbered files and the done screen (#812)
- Behind the scenes: the post kit can hold several parts (part-1.mp4, part-2.mp4, ...) with a caption each. The dialog offers parts next.

### 2026-12-21 · Multi-part clips: the "Part 2" card (#811)
- Behind the scenes: a clip can say "Part 1/3" and end on a "Part 2" card. The dialog offers parts next.

### 2026-12-21 · YAPPED as a video (#791)
- **Make a video** on YAPPED's last slide: your year as a 60 s vertical video for TikTok, Reels and Shorts, with a caption and sound ideas next to it.
- No other player's name is ever in it. Your crew's name only with Hide names off.

### 2026-12-21 · Multi-part clips: splitting lines into parts (#807)
- Behind the scenes: a long chat can be cut into parts without cutting a conversation. Nothing to see yet.

### 2026-12-21 · YAPPED as a video: the frames (#806)
- Behind the scenes: YAPPED can be drawn as a 60 s vertical video. The button comes next.

### 2026-12-21 · Yap clips: make a video of your yaps (#789)
- New: **Video** in the yap snap dialog turns the picked lines into a vertical video for TikTok, Reels or Shorts. The preview plays at once; pick a length and a mood, and names are hidden unless you say otherwise.
- A finished clip lands in Videos\YapTracker with a cover, a caption with hashtags and sound ideas, and three buttons: Copy caption, Open TikTok, Show file.
- On a loved match in Sessions: **Make a video** picks lines straight for a clip.

### 2026-12-21 · TikTok kit: the post kit (#792)
- Behind the scenes: a finished yap clip gets its own folder in Videos\YapTracker with the video, a cover picture, a caption with hashtags and sound ideas, and a done screen with three buttons: Copy caption, Open TikTok, Show file. You'll see it once clips can be made.

### 2026-12-21 · Yap clips: the video file (#788)
- Behind the scenes: YapTracker can now write a video file phones and TikTok take as it is (H.264, 30 frames a second), with the encoder Windows already has. The button for it comes next.

### 2026-12-21 · Yap clips: the frames (#787)
- Behind the scenes: your picked lines as a vertical video picture by picture: cards pop in on the beat, the last one lands as the punchline, and nothing sits under TikTok's buttons. The button for it comes next.

### 2026-12-21 · TikTok kit: captions, hashtags and sound ideas (#795)
- Behind the scenes: ready-made captions, hashtags and sound search words for yap clips, by mood. You'll see them once clips can be made.

### 2026-12-21 · Yap clips: which video encoder (#786)
- Behind the scenes: yap clips will be written with the video encoder Windows already has, so the download stays the same size.

### 2026-12-21 · Update now, tested for real (#773)
- Behind the scenes: every build now runs Update now's whole way once: download from a local server that stalls on purpose, silent setup, YapTracker back as the new version, data untouched.

### 2026-12-20 · A proper uninstaller (#780)
- Windows Settings → Apps → YapTracker → Uninstall now runs a normal uninstaller, no PowerShell window. It asks whether to delete your data too; No (the default) keeps it.
- The next update cleans up the old way to uninstall by itself.

### 2026-12-20 · Install and update with the setup.exe only (#773)
- The setup.exe is the one way in: download it from the release, double-click, done. Updates come from YapTracker itself (Update now).
- No more PowerShell script for updating: if YapTracker can't start (say a virus scanner took it), run the setup.exe again.

### 2026-12-20 · A smaller download (#773)
- The download is smaller: parts YapTracker never used (a video plugin, an image codec, chart libraries) no longer come along.

### 2026-12-20 · Update now inside the app (#773)
- **Update now** downloads the new version inside YapTracker: a bar with MB and the current speed, and a Cancel button. No PowerShell window any more.
- It downloads in 4 parts and reconnects when the line crawls. YapTracker keeps reading chat meanwhile.
- When the download is done, YapTracker restarts by itself. In a match it waits for your click on "Restart to update".
- If the download fails, it says why in plain words, with "Try again". YapTracker stays as it is.

### 2026-12-20 · Update now inside the app, part 3: the setup starts YapTracker again (#773)
- Behind the scenes: the setup.exe can now start YapTracker again after a silent run (`/RELAUNCH`), also the old one when the setup does not go through. Update now uses it in the next step.

### 2026-12-20 · Update now inside the app: what weighs most in the download (#773)
- Behind the scenes: every build now lists the 15 biggest parts of the app, so the download can get smaller.

### 2026-12-20 · Update now inside the app, part 1: the downloader (#773)
- Behind the scenes: YapTracker can download its own update now, in 4 parts at once, and reconnects when the line crawls. Update now uses it in a later step.

### 2026-12-19 · Development rules follow the newer Claude Code (#771)
- Behind the scenes: the development rules name the review level and hold two rules that lived only in notes.

### 2026-12-19 · Anyway… after a Nope (#747)
- After a Nope, the Saved bar has an "Anyway…" button. It shows a line from somebody you gave a Fun or Bestie, with their name, hero, map and day. "Another" shows the next one.
- Nothing opens by itself: without a click, the bar is the same as before. With no such line yet, there is no button.

### 2026-12-18 · YAPPED: the loudest match is where the most people typed (#754)
- YAPPED's loudest match is now the one where the most people typed, not the one with the most lines: a whole lobby talking beats two people with a lot to say to each other. Ties go to the match with more yaps.
- YAPPED: the loudest match slide says how many people typed in it.

### 2026-12-18 · Theories on a match (#751)
- A match in Sessions can have a theory now: "TofuTank and SaltShaker answered each other 9 times. Hmm." It shows when two yappers kept writing right after each other in that match, and only then.
- Only who wrote counts: you, your crew and stickers never do. Click a name in it for a sticker or a note, like a name in the chat.

### 2026-12-18 · YAPPED: the podium picks the people you remember (#754)
- YAPPED: among people you met equally often, the podium now puts the ones you wrote a note about first, then the ones you traded the most lines with in your matches together.
- YAPPED: the first line of your note about someone shows under their name on the podium. It stays on that slide: never on the share picture, never sent to the AI.

### 2026-12-18 · YAPPED: The Translator always gets the languages slide (#754)
- YAPPED: if your card is The Translator, the "Yaps in N languages" slide is always in the show, right after the reunions. Before, it only showed up when too few other slides had data.

### 2026-12-18 · The Yap Receipt (#750)
- A day in Sessions has a "Print the receipt" button: the whole evening as a shop receipt picture. Matches, wins and losses, your Hello!s and ggs, and the total yaps.
- No names on it, so you can share it as it is. Save PNG puts it next to your yap snaps, Copy puts it on the clipboard.

### 2026-12-18 · Reporting someone no longer doubles a line (#755)
- "Your report was successfully received." shows as a game line of its own, no longer stuck onto the end of somebody's yap and stored a second time.
- The chat box's own "Match:" prompt no longer turns up as a line, also when a player card is open over it.

### 2026-12-18 · Who wrote, all in one place (#752)
- Click the "yaps · yappers" count above Live's chat: everybody who wrote in the match shows up once, in the order they first wrote, with their number of yaps and your sticker.
- Click a name there for the same menu as a name in the chat: a sticker, a quick note or their profile. No scrolling through the chat to find them.
- A match in Sessions has the same count and strip. You and your crew aren't in it.

### 2026-12-17 · Map known more often (#744)
- A match whose hero select was too bright to read now gets its map from the end screen far more often: a "DEFEAT" read a little wrong, junk after the map name and maps like Paraíso, Esperança or Route 66 no longer stop it.
- After a defeat, the result is now read from the end screen's title too, not only from the big banner.

### 2026-12-13 · Fewer false virus alarms (#738)
- YapTracker.exe now says who made it and which version it is (right-click → Properties → Details).
- Behind the scenes: its start-up part is built by us instead of the one shared by every PyInstaller app, so Windows Defender is less likely to take it for malware.

### 2026-12-13 · Look who's back: hover a face to see what they said last time (#740)
- Hover a face in "Look who's back!" (Nope faces too): their last 3 typed lines from earlier matches, newest first, each with its day. Nothing from this match, no callouts.
- The card that opens on a click shows the same lines above "Open profile".
- Nothing typed before (only callouts): it says "No earlier lines."

### 2026-12-13 · A missing YapTracker.exe goes back in (#737)
- If Windows Defender (or anything else) took `YapTracker.exe` away, `update.ps1` installs it again, even though the version looks current. On a test version you get the newest test version back, not the stable one.
- The setup.exe puts a missing `YapTracker.exe` back, too, also over a newer version's leftovers.
- "Already the newest version" now says how to reinstall anyway: `update.ps1 -Force`.
- README: what to do when Defender removes YapTracker (allow it, exclude the app folder, reinstall).

### 2026-12-11 · The setup.exe keeps what works (#44)
- A cancelled or failed setup puts the YapTracker you had back in place, instead of leaving an empty app folder.
- An older setup.exe asks before replacing a newer YapTracker (and, run silently, leaves it alone), like `update.ps1`.

### 2026-12-11 · A real installer: YapTracker-setup.exe (#44)
- New: every release comes with a `YapTracker-<version>-setup.exe`. Double-click it, no admin rights and no PowerShell: it asks "Start with Windows?", puts YapTracker in the Start menu (and once on your desktop) and starts it.
- The setup and `update.ps1` install into the same place, so each one updates what the other installed. Uninstall stays in Windows Settings → Apps, and your yaps stay where they are.

### 2026-12-10 · Test versions are now called v1.4.0-pre (#726)
- v1.3.0 is out, with YAPPED 2026! Test versions (Settings → About → Get test versions) are now called v1.4.0-pre.N, so they come after v1.3.0.

## v1.3: on the way to v1.3.0

### 2026-12-10 · YAPPED: the share picture looks like the end of a match (#729)
- The share picture is framed like a match end screen: **SEASON VICTORY!** on top, the encore's line as the **PLAY OF THE YEAR**, and a strip with your matches, wins and losses and your home map.
- Four numbers in scoreboard-style boxes, and the project's GitHub address under the wordmark.

### 2026-12-10 · YAPPED: the peak hour is a skyline now (#727)
- YAPPED's **Peak yap hour** slide shows your day as 24 bars from midnight to midnight, left to right. The peak bar glows and says its hour, the night is darker. The round dial is gone: it read like a clock upside down.

### 2026-12-10 · Test versions are now called v1.3.0-pre (#679)
- v1.2.0 is out! Test versions (Settings → About → Get test versions) are now called v1.3.0-pre.N, so they come after v1.2.0.

### 2026-12-10 · A fading line read as garbage no longer becomes a copy of the line (#691)
- When a line is read once more as nonsense while it fades and the AI recognises it as the line you just saw, it isn't written a second time: the nonsense row is hidden instead.

### 2026-12-10 · A line the AI corrected too early is completed after all (#696)
- When the AI corrected a line while only its beginning was read, and the whole line is read a moment later, the whole line is stored. Before, the corrected beginning stayed for good.

### 2026-12-08 · Names that can't be read: three loose ends (#686)
- A short line by such a player is no longer stored twice when the name is read once as a mark and once as nothing.
- "[] started playing Overwatch." is a friend notice again, not something they said.
- The picture kept for a "?" line shows a little more above and below, so the name's tiny marks are in it.

### 2026-12-08 · YAPPED 2026: the encore (#705)
- YAPPED has an encore before the share picture: a roast of your year, three awards and a haiku. Its best line is on the share picture too.
- With an OpenRouter key, **Ask the AI** writes it for you. The slide says what is sent first: numbers and top words, and your own and your crew's lines if you leave that on. Never a name. Without a key you get the house version.

### 2026-12-08 · YAPPED 2026: the AI encore, behind the scenes (#705)
- Behind the scenes: YAPPED can ask an AI for a finale (a roast, three awards, a haiku) with your own OpenRouter key. Only numbers and your own and your crew's lines go out, never a name. Not in the app yet.

### 2026-12-08 · YAPPED 2026: your year in yaps (#705)
- **Your YAPPED 2026 is ready!** From December to 15 January, Live says so: your whole year of chat as a loud little show. 16 slides, your yapper card at the end, and a picture to share.
- It stays in Settings → Your data → Watch YAPPED 2026. Everything is worked out on your PC, once a day, never during a match.

### 2026-12-08 · YAPPED 2026: the share picture (#705)
- Behind the scenes: YAPPED 2026 ends with a picture to share: your yapper card and five numbers, with Save picture, Copy and Hide names (on). Not in the app yet.

### 2026-12-08 · YAPPED 2026: the personality card (#705)
- Behind the scenes: YAPPED 2026 ends with your yapper card. All 10 names spin by like a slot machine, then yours flips in with confetti. Not in the app yet.

### 2026-12-08 · YAPPED 2026: the people slides (#705)
- Behind the scenes: YAPPED 2026 has its people slides. Your Bestie podium, reunions, the Nope wall with blurred names, your loudest match scrolling by. Not in the app yet.

### 2026-12-08 · YAPPED 2026: five more slides (#705)
- Behind the scenes: YAPPED 2026 has 5 more slides. Your Hello! counter, your hero, your maps, winning against yapping, you against your crew. Not in the app yet.

### 2026-12-08 · A timing test that failed on busy days (#711)
- Behind the scenes: one automatic check measured time too tightly and failed when the build machine was busy. It has room now.

### 2026-12-08 · YAPPED 2026: the first five slides (#705)
- Behind the scenes: YAPPED 2026 has its first slides. The opener, your yap count, your top %, your word of the year, your yap clock. Not in the app yet.

### 2026-12-08 · YAPPED 2026: the personality cards (#705)
- Behind the scenes: YAPPED 2026 knows which of its 10 yapper cards is yours, and which slides your year has enough data for. Nothing to see yet.

### 2026-12-08 · YAPPED 2026: the stage (#705)
- Behind the scenes: YAPPED 2026 has its stage. A full-window show with a progress bar, count-ups, confetti and a calm version for "reduce motion". Not in the app yet.

### 2026-12-08 · YAPPED 2026: the people numbers (#705)
- Behind the scenes: YAPPED 2026 can count the people of your year. Your crew, your Bestie podium, reunions, the Nope wall, your loudest match. Nothing to see yet.

### 2026-12-08 · YAPPED 2026: the first numbers (#705)
- Behind the scenes: YAPPED 2026 can count your year. Your yaps, your word of the year, your yap clock, your hero, your maps. Nothing to see yet.

### 2026-12-08 · YAPPED 2026: the plan (#705)
- Behind the scenes: the design for YAPPED 2026, your year in yaps, is written down (docs/yapped.md). The show itself comes next.

## v1.2: on the way to v1.2.0

### 2026-12-06 · Three tests no longer fail on a busy machine (#689)
- Behind the scenes: the restart, menu-pace and umlaut-check tests leave room for a loaded machine and still fail when the thing they guard is really slow.

### 2026-12-06 · A list of fixes for stored lines can be applied at start (#685)
- Behind the scenes: a hand-checked list of fixes in the data folder (lines an AI correction made worse, repeats, players only a wrong name made) is applied once at start, with a backup first and a report next to it.

### 2026-12-06 · Two stray test pictures out of the repo (#685)
- Behind the scenes: two blank test pictures that slipped into the last change are removed.

### 2026-12-06 · AI correction and wrapped lines: fixes from a second look (#685)
- A short line typed after a long one by the same player is never taken for a broken reading of it.
- A line you deleted is not sent to the AI.
- A system line is corrected whole or not at all, so its name and its text always agree.

### 2026-12-06 · Wrapped lines and stored ◇: two small safeguards (#676)
- Behind the scenes: where scenery read as tall rows distorts a frame, two close messages are told apart by their icon again; the one-time ◇ check leaves lines the AI read alone.

### 2026-12-06 · Fewer made-up ◇ after a line (#622)
- A bright patch of the map right behind the end of a line is no longer taken for an icon. Lines already stored with such a ◇ are checked once more at the next start.

### 2026-12-05 · Long lines that wrap are read whole more often (#676)
- The second row of a long message is joined to its first row also where the picture behind the chat has the text's colour (orange match chat over an orange wall), and where the row has a bracket or a tall letter. Before, the line was often stored cut, with its end as a stray row.

### 2026-12-05 · AI correction: two more ways to lose text closed (#685)
- A system line like "[Name] will be avoided ..." keeps its name when the AI reads it again.
- An AI answer that includes the next player's row is refused.

### 2026-12-05 · A name that can't be read no longer swallows the line (#686)
- A chat row whose name is only a tiny mark or two (read as "[]:") is its own message again, shown with "?" as the name. Before, it was glued onto the line above and could get lost.

### 2026-12-05 · A wrapped line read with a gap is not stored twice (#685)
- A long line whose first reading had a piece missing in the middle ("hope this roadtri funnn :3") and the whole line read a moment later are one line now, not two rows; the whole reading wins.

### 2026-12-05 · AI correction waits until a line is read to the end (#685)
- A doubtful line goes to the AI once it has stopped changing (about 4 seconds), not while it is still being read, and with the picture of the whole line: a line that wraps is no longer cut after its first row ("Hacked healthpack here!" stays whole).

### 2026-12-05 · AI correction never makes a line worse (#685)
- A correction that loses something is refused and the line stays as it was read: text cut at the end, words dropped, a run of letters garbled ("noooo" → "nooocooc"), or only a spelling "fixed" ("roadtripp" → "roadtrip").
- Your own name and your crew's names are never changed by a correction, and a name the AI reads only replaces the one on the line when it is a player you already know: a fancy name no longer becomes a new player with every spelling.
- A line that has a second "[Name]:" glued into it is not sent to the AI at all, so the other player's words can't be cut away.

### 2026-11-30 · Our two GitHub handles may appear as @handles (#679)
- Behind the scenes: the private-names check now allows exactly @6uhrmittag and @VoidCrowned (the bare names stay blocked), so the v1.2.0 release-notes draft keeps its sign-off.

### 2026-11-30 · Hero switches stay cheap with many yappers (#682)
- Behind the scenes: a new yapper in Live no longer makes YapTracker re-check every hero switch, and a rare mix-up between two threads is gone.

### 2026-11-30 · A hero switch counts as meeting someone (#573)
- When a yapper you already know only switched heroes in a match, that match now counts: it shows in their "Matches together" ("Played Ana → Kiriko"), in the match count and in "last seen", on their card too.
- A switch never makes a new yapper: only people who wrote or used callouts get a profile.

### 2026-11-30 · v1.2.0 release notes drafted (#679)
- Behind the scenes: the notes for the next stable release are written and wait for the test evening.

### 2026-11-30 · Code health: type checks for the core modules (#311)
- Behind the scenes: the automatic checks now also check the types in the chat parser, the duplicate finder, match detection and the database code.

### 2026-11-29 · A wrapped line split by the reader is stored whole (#633)
- A long chat line that wraps onto a second row is stored whole, even when the reader saw the two rows apart in most frames.

### 2026-11-29 · Shorter texts everywhere else (#649)
- The first-start steps, Calibrate, banners, empty views and dialogs now say one thing per sentence.
- Last evenings: hover a column name to see what it counts.

### 2026-11-29 · The word note on hover (#665)
- Hover a "Plain English" line to see what the slang words mean, like "mandem = the guys · styll = for real". The note is kept with the line and goes into the export.

### 2026-11-29 · Backup test waits for a busy machine (#659)
- Behind the scenes: the backup test waits longer for the backup on a busy test machine.

### 2026-11-29 · Settings texts you get in one read (#649)
- Every hint in Settings is rewritten in short, plain sentences: one idea each, no tech words.

### 2026-11-29 · Slang gets a plain-English version (#665)
- With the AI engine, an English line full of slang ("Gg mandem styll") now shows a plain version under it: "Plain English: gg guys, for real".
- Lines in other languages are translated exactly as before.

### 2026-11-29 · Backup tests no longer fail at a minute boundary (#659)
- Behind the scenes: two backup tests no longer fail when the clock ticks over to the next minute or day while they run.

### 2026-11-29 · AI request budget in the working rules (#665)
- Behind the scenes: the rules for development now say how much the test key may spend on AI checks.

### 2026-11-29 · AI translation looks at English slang too (#665)
- With the AI engine, an English line with words that aren't in a normal English word list (like "you are so peng innit") now goes to the AI too, not only lines in other languages. Its plain-English version comes in a later update.

### 2026-11-29 · A replay test for the lost "hehe :3" (#661)
- Behind the scenes: the real frames from the evening "hehe :3" went missing (names swapped) now run through the reader in the tests, so that loss can't come back unnoticed.

### 2026-11-27 · Capture runs again (#663)
- Fixed: since the chat recorder came in, capture crashed right after every start and nothing was recorded. It records again.
- Behind the scenes: the once-a-minute CPU line counts the chat recorder too, and a part it doesn't know can never stop capture again.

### 2026-11-27 · Record the chat box for one evening (#654)
- Settings → Debug samples → "Record the chat box for one evening": every chat picture that changed, for 12 hours, so lost lines can be counted against what was really on screen. Off by default, size shown, kept 14 days, pauses when the disk is nearly full.

### 2026-11-26 · Long lines stay whole and stored once (#653)
- A long message that wraps onto a second row is no longer stored twice (once cut after the first row, once whole): the whole message completes the cut one.
- A wrapped message no longer loses its second row when I read one word before the wrap a little differently in some frames.

### 2026-11-26 · Late lines in their place (#653)
- A line I could only store a little later (seen in the opened chat) now shows in Live where it was said, not at the bottom.

### 2026-11-26 · Fewer lost lines: a new line isn't taken for an old one (#653)
- A new short line from someone with a long name (like "hehe :3") is no longer thrown away as "an older line read wrong". Only the lines right above it count, and only their text.

### 2026-11-26 · "As fast as it can" reads without brakes (#652)
- "As fast as it can" now really means it: no slowing down to protect your FPS. YapTracker and its chat reading run at normal priority (fewer moments where the game picture didn't reach me), the game picture is grabbed 4 times a second in a match, and reading never backs off. Fewer lost lines, a few FPS less.
- The 1.5 s and 3 s settings keep every brake, as before.
- The log's chat reading line now says how many reads a minute really ran and the gap they used.

### 2026-11-26 · One place for how chat is read (#640)
- Settings → Reading starts with the **Reading engine**: Classic (RapidOCR) or Chat-trained. Light and best quality say what they read with.
- If the chosen engine can't start, Classic reads instead and Settings → Reading says why.

### 2026-11-26 · Closing rule: boxes ticked one by one (#640)
- Behind the scenes: an issue's boxes are ticked one by one against what was built, after re-reading the issue.

### 2026-11-26 · AI correction: doubtful lines re-read by an AI (#637)
- With an OpenRouter key, lines I'm unsure of (odd names, icons, umlauts, very short or wrapped lines) are re-read by an AI from their picture, a second or two after they show up. They say **AI-corrected**; hover it for what OCR read. Your edits always win.
- Settings → Reading → **AI correction**: on/off, tonight's count and this month's cost in words. The key stays under Translate chat → AI; without one the row says so and links there. About a cent an evening.

### 2026-11-26 · AI correction, part 2: storing the AI's reading (#637)
- Behind the scenes: a corrected line keeps what OCR read, a hand edit always wins, and the AI's reading isn't overwritten by a later OCR reading. Not switched on yet.

### 2026-11-26 · The reading engine in Settings -> Reading (#640)
- Settings -> Reading has a **Best reader** row: RapidOCR or the new Chat-trained engine, one click, no need to open Calibrate.

### 2026-11-26 · AI correction, part 1: the vision client and the triggers (#637)
- Behind the scenes: the AI that will re-read doubtful chat lines from their picture is chosen (Claude Haiku 5.5, about a cent an evening) and knows which lines are doubtful. Nothing is sent yet.

### 2026-11-26 · The new reading engine drops the half-cut top row (#632)
- With the Chat-trained reading engine, the half-hidden top line of an opened chat is no longer stored as a garbled new line.

### 2026-11-26 · A line keeps the channel a later reading knows (#633)
- A chat line read the instant it was sent no longer stays without a channel when the next readings can tell it.

### 2026-11-26 · The new reading engine keeps the right reading of a line (#631)
- With the Chat-trained reading engine, one misread with a stray ß or accent no longer replaces a line that was read right many times.

### 2026-11-26 · The new reading engine, checked on whole recorded matches (#628)
- Behind the scenes: recorded matches can be replayed with either reading engine and the two chat logs compared line by line.

### 2026-11-26 · A reading engine trained on Overwatch chat (#627)
- New in the chat box settings: the **Chat-trained** reading engine. It learned from Overwatch chat itself and misreads less, names and German included. RapidOCR stays the one that's on until you switch.

### 2026-11-26 · A reading engine trained on Overwatch chat: measured before building (#624)
- Behind the scenes: the new reading engine was checked on names it never saw and at 1440p before anything in the app changes.

### 2026-11-26 · Our own OCR for Overwatch chat: trained and measured (#608)
- Behind the scenes: two reading engines trained on Overwatch chat itself and the tools to retrain and measure them. Nothing in the app changes yet.

### 2026-11-25 · Windows 10: a long wait without a picture is shown as a gap (#618)
- On the Windows 10 way of capturing, more than 6 s without a picture in a match is now recorded as a gap, as on the normal one. Since #605 it would have been a silent hole.

### 2026-11-25 · The reader's process gets the time a busy match needs (#619)
- In a busy match one read of the chat can take half a minute. The reader's own process is now given that time (two minutes at most) instead of being ended after 15 s and replaced by the main process, which would have held up capture again.

### 2026-11-25 · Read again waits while you're in the game (#614)
- "Read again" and the one-time clean-up jobs now also wait while Overwatch is the window in front, not only during a detected match, and no longer run in a way that could hold up capture and the window. They go on when you look at another window or close the game.

### 2026-11-25 · Windows 10: a busy PC no longer restarts the capture either (#605)
- The Windows 10 way of capturing (and the screen fallback) had its own 10 s rule that took a busy PC for a stopped picture. It now follows the same rule as the normal capture: only a picture that really stopped restarts it.

### 2026-11-25 · A line stored cut gets its whole text (#609)
- When I stored only the beginning of a line and later read the whole of it twice (for example with the chat box open), the stored line gets the whole text and its picture, instead of staying cut.

### 2026-11-24 · Our own OCR for Overwatch chat: first measurements (#608)
- Behind the scenes: tools to measure how well chat is read on your own evenings, and to compare other reading engines against it.

### 2026-11-24 · The main process no longer naps in a match (#563)
- With the chat reader in its own process, only that one (and the window's) runs in Windows' efficiency mode. The main process, which captures and watches for matches, stays below normal priority but out of efficiency mode: it needs little CPU, but on time. The game still goes first.

### 2026-11-24 · Chat is read in a process of its own (#563)
- Reading the chat now happens in a second YapTracker process. When the game takes every core, that process waits; capture, match detection and the window keep running on time instead of waiting with it.
- If that process can't start, fails or gets stuck, I read in the main one as before, and the log says so. A stuck one is given 15 s before I take over.
- Task Manager shows one more YapTracker process (about 150-250 MB): that's the reader.

### 2026-11-24 · Reading chat in its own process: the first step (#563)
- Behind the scenes: the app can now read a picture in a second process of its own, and every build checks that this works. The chat reader moves there next, so a busy game can't hold up capture and the window any more.

### 2026-11-24 · Lines seen twice but never kept are kept now (#602)
- A line I read well twice but had no place for is stored now, where it was said. Re-opening the chat after a hiccup brings a missed line back.
- Old chat from before I started reading, and a longer reading of a line already stored, still stay out; the log says why for each.

### 2026-11-24 · A busy PC no longer makes the capture restart itself (#601)
- In a match the game can take every core and YapTracker waits. That wait was taken for the game's picture stopping, so the capture restarted itself and lost chat meanwhile. Now it's told apart: only a picture that really stopped restarts it, and a wait long enough to hide a line is shown as a gap.
- While YapTracker waits for a core it reads the chat every 3 s for a minute, whatever is chosen in Settings (also "as fast as it can"). Lines stay about 9 s on screen, so that rarely costs one.

### 2026-11-24 · Fullscreen is fine too (#598)
- Setup no longer asks you to switch Overwatch to Borderless Windowed when it gets a picture in Fullscreen; it only speaks up when Windows really sends a black picture.
- README: Borderless Windowed is recommended, not required.

### 2026-11-24 · Emoji in Yap snaps (#121)
- Yap snaps draw the callout icons as emoji (👍 ➕ 📍 ⏪), and ❤️ 😂 😭 💀 in colour too.

### 2026-11-24 · Icons show as emoji (#121)
- Chat lines with a callout icon now show its emoji: Thanks! 👍, I need healing! ➕, Group up! 📍, Fall back! ⏪, in Live, Sessions, Search, profiles and the Markdown export.

### 2026-11-24 · Live chat no longer waits behind a ranked match still being read (#597)
- A ranked match read after the match, then Quick Play straight away: the Quick Play chat shows up in Live right away; the ranked one is read in the quiet moments between.

### 2026-11-23 · Callout icons named by their words (#121)
- "Thanks!", "I need healing!", "Group up!" and "Fall back!" now always show their icon's name, also over a bright map and on old lines: on a copy of Marv's lines, 222 more of the 350 still-unnamed icons get their name.

### 2026-11-23 · AI translation: only models that keep nothing to pick from (#584)
- Settings → Translate chat → Model is now a list of the models a provider that keeps nothing offers, each with a one-line hint. A model you saved or typed that can't be used is explained in words right there (it stays saved).
- For that, YapTracker asks OpenRouter for its public model list once a day while AI translation is on (no key, nothing of yours sent, never during a match).

### 2026-11-23 · Hero switches back and forth are each kept (#571)
- When someone switches heroes and back ("to Ashe (was Sierra)", then "to Sierra (was Ashe)"), both switches are now kept, so the profile's "Played ..." doesn't miss one.

### 2026-11-23 · Working rules: lighter reviews, two lanes (#592)
- Behind the scenes: lighter code reviews outside capture, threads, storage and the release pipeline, and up to two issues worked on at once, so fixes land sooner.

### 2026-11-23 · Cut-off callouts are completed, not stored twice (#587)
- A callout read cut off for a few seconds ("My ultimate (EMP) is") is now replaced by its whole reading ("... is charging! 42%") once that shows up, instead of both being stored.

### 2026-11-23 · Read the chat faster on strong PCs (#588)
- Settings → Reading → Read the chat: new "As fast as it can (strong PCs)": I read the next picture as soon as the last one is done, so fewer lines slip by. It costs about a CPU core while chat is busy; the default stays every 1.5 s.
- A match you read live with the best quality is no longer slowed down to every 3 s when I use more CPU than planned: that's your choice. Light and after-the-match reading still are.

### 2026-11-23 · AI translation: a model that keeps nothing (#583)
- AI translation now uses Claude Haiku 5.5 by default, with DeepSeek V4 Flash stepping in when it's busy: both picked in a test on real Overwatch slang.
- Google's endpoints are never asked any more: they keep prompts their filters flag, which isn't "keeps nothing".

### 2026-11-23 · Code health: start-up and auto-translate in named steps (#311)
- Behind the scenes: opening the database at start and the automatic translation loop are split into small named steps with tests. Nothing changes in what they do.

### 2026-11-23 · Code health: the Live view refresh in named steps (#311)
- Behind the scenes: the Live view's once-a-second refresh is split into small named steps with their own tests. Nothing changes on screen.

### 2026-11-23 · Code health: capture start-up in named steps (#311)
- Behind the scenes: the code that starts and follows the capture is split into small named steps with their own tests. Nothing changes in what it does.

### 2026-11-23 · Code health: the unused graphics-card reading is gone (#311)
- Behind the scenes: the code for reading chat on the graphics card, switched off before v1 and never in a release (it made Overwatch stutter), is removed. Nothing changes in how YapTracker reads.

### 2026-11-23 · Translate chat with an AI model (#568)
- Settings → Translate chat → **Translated by: DeepL / AI (OpenRouter)**. With your own OpenRouter key, an AI model translates instead of DeepL: it gets gamer slang, typos and jokes far better.
- You pick the model and a monthly limit in dollars; Settings shows what this month's translations cost, and the AI stops by itself at the limit.
- If the AI can't answer (offline, slow, the limit), DeepL steps in when you have a DeepL key too. The AI gets only the text of the lines, never names.

### 2026-11-22 · Translate chat shows the DeepL characters you used (#567)
- Settings → Translate chat says how many of the month's free DeepL characters are used, and pauses Translate automatically near the limit: what's left is for the lines you click.
- Behind the scenes: the evening line in the log counts translations (by themselves and clicked).

### 2026-11-22 · Translate chat catches the lines it missed (#567)
- Translate automatically now sends every line from others that isn't clearly in a language you read, so short French or Spanish lines get their translation without a click. gg and the like, your own and your crew's lines stay here.
- A line DeepL calls English or German shows no translation and is never sent again.

### 2026-11-22 · Which model for what (#575)
- Behind the scenes: the working rules now say which AI model does which kind of task.

### 2026-11-22 · Icons get their names back (#121)
- The icon after "Thanks!", "I need healing!", "Group up!" and "Fall back!" is no longer just a ◇: the line now reads `Thanks! [icon:thumbs-up]`, `[icon:heal]`, `[icon:group-up]` or `[icon:fall-back]`.
- Lines you already have get their icon names too, once, from their saved pictures, while no match runs.
- An icon YapTracker doesn't know yet, or can't tell over a bright map, stays a ◇; its picture is still there.

### 2026-11-22 · Profiles know which heroes someone switched between (#262)
- A yapper's profile now shows what they played in a match ("Played Sierra → Vendetta"), read from Overwatch's "switched to" lines in chat. Old evenings have it too.
- "Seen as" lists those heroes as well, not only the ones from callouts.
- A hero switch is now its own system line instead of sticking to the end of the yap above it.

### 2026-11-22 · Sessions: Loved only, and loved matches up front in the export (#286)
- Sessions has a new **Loved only** switch next to **Every match**: only the days and matches you hearted, each match with its usual number. It stays on while you go through days and matches.
- Nothing hearted yet? Sessions says how: click the heart on a match, in Live or at the top of its transcript.
- Export everything lists your loved matches first: a "Loved matches" list at the top of the export's README, and `loved_matches` in the JSON. Everything else in the export stays where it was.

### 2026-11-22 · Live no longer rebuilds itself during matches (#562)
- The Live view kept being built from scratch in the middle of matches, taking seconds each time. It now stays as it is and just catches up when YapTracker had to wait for the game.
- Behind the scenes: a slow view's log line now says how much of the time was work and how much was waiting, and names its three biggest parts.

### 2026-11-22 · No more "black picture" banner all evening (#560)
- Overwatch's black window while it starts no longer switches me to reading the screen for the whole evening: I wait out the first minute, and only switch after 20 seconds of black.
- When I do read from the screen, I try the window again at every match start and every few minutes between matches, and go back as soon as it shows a picture.
- Reading from the screen is no longer an orange banner: Live says it quietly next to the fps. The "another window covers the chat box" warning only shows while one really does.

### 2026-11-16 · Victories are recognized again (#555)
- The VICTORY! banner counts on calm scenes too: its pale gold letters were too pale for the check before reading, so many wins ended as "result unknown".
- When a match ends without a result, the log says why.

### 2026-11-16 · "Probably Unranked" when the queue can't be read (#554)
- A match whose queue YapTracker couldn't read takes the one of the match just before (if that ended less than 5 minutes ago), and says so: "probably Unranked". Competitive is never guessed, and a real read replaces the guess.
- The evening line counts them apart: "queue known 89 % (+11 % guessed)".

### 2026-11-16 · Queue found on bright maps too (#554)
- Unranked is recognized even when the big white title is washed out by snow or glare: YapTracker reads just the title, and keeps looking while hero select is up.

### 2026-11-16 · Notes on names in the brief (#549)
- Behind the scenes: the project brief says how to write about a player whose name is a common word, and that Void uses they/them.

### 2026-11-16 · Private-names check knows another common word (#549)
- Behind the scenes: the local check for real player names no longer mistakes a common word for one.

### 2026-11-16 · Lighter between matches (#453)
- Menus and end screens that stand still aren't read again every second: the match signals need about a quarter less CPU between matches.

### 2026-11-15 · Clearer release rules for the robot (#536)
- Behind the scenes: CLAUDE.md names the one hand edit of CHANGELOG.md and when the version bump may merge.

### 2026-11-15 · Start menu, desktop icon and an uninstaller (#317)
- `update.ps1` puts YapTracker in the Start menu and, the first time, on your desktop.
- Uninstall from Windows Settings → Apps (or `uninstall.ps1`): app, shortcuts and autostart go, your yaps stay unless you ask.

### 2026-11-15 · A failed export says why (#464)
- If "Export everything" fails (full disk, a file open in another program), it says so and why, instead of "Exporting…" forever.

### 2026-11-15 · A low picture limit keeps this month's pictures (#462)
- With a low limit for line pictures, older months go first; this month (and last night's, past midnight) only loses its oldest pictures, the newest always stay.

### 2026-11-15 · Matches together on a profile (#388)
- A profile lists every match you had together, newest first, with map, queue, result and how much they wrote; one click opens it at their first line.

### 2026-11-15 · Jump from a profile to the match (#388)
- On a profile, each match heading in "Their greatest yaps" opens that match, scrolled to their first line and marked in orange.

### 2026-11-15 · Translations understand slang better (#538)
- DeepL now sees the few lines said just before, so slang and short lines translate better.
- Lines that are only gamer shorthand (gg, ez, xD…) aren't sent, and "gg" in a line comes back as "gg".
- Hover over a translation to see what was said.

### 2026-11-15 · The queue is known again in most matches (#537)
- When glare hides "Assemble your team", the match still gets its queue and map from the hero-select screen.
- A washed-out "Unranked" on a bright hero select is still read as Unranked.

### 2026-11-08 · Test versions are now called v1.2.0-pre (#534)
- v1.1.0 is out! Test versions (Settings → About → Get test versions) are now called v1.2.0-pre.N, so they come after v1.1.0 and before v1.2.0.

## v1.1: on the way to v1.1.0

### 2026-11-08 · Translations in yap snaps (#530)
- Yap snaps show a translated line's meaning, dimmed, under the line. **Translations** in the snap settings switches it off. Hide names covers the translation too.

### 2026-11-08 · Translations stay with their line (#470)
- A translation is kept: it's still there after a restart, in Live, matches and profiles, and each line goes to DeepL only once.
- Searching for a word from a translation finds the line, and the result shows the translation too.
- Exports include the translation and the line's language (anonymized exports swap names inside it too).

### 2026-11-08 · Foreign lines translate themselves (#469)
- With Translate chat on, lines in a language you don't read get their translation by themselves, a second or two after they show up in Live. No click needed.
- New in Settings → Translate chat: **I read** (English and German to start) and a **Translate automatically** switch. Your own and your crew's lines are never sent.

### 2026-11-08 · Translate chat with DeepL (#468)
- New in Settings: **Translate chat**. Switch it on and add your own free DeepL key. Every chat line in Live, matches and profiles then gets a **Translate** button, and the meaning shows dimmed under the line, e.g. `↳ "gg, nice heals" (from Spanish)`.
- Only the text of the line you translate goes to DeepL. No names, pictures or ids. It's off unless you switch it on.
- If something goes wrong, it says so under the line: no key, wrong key, quota used up, or offline.

### 2026-11-08 · Fewer false "seen but not stored" counts (#504)
- Behind the scenes: the evening's "seen but not stored" number now counts only lines that are really missing, each once per match.

### 2026-11-08 · A test version never steps back to an older stable release (#515)
- On a test version that's newer than the latest stable release, the update check no longer offers that older stable release. This applies in the app and in update.ps1.

### 2026-11-07 · A verdict mark on known players' names (#519)
- Known players get a small mark in front of their name in Live and in transcripts: their verdict sticker in mini, or a ring when you've met them before without a verdict. Also on system lines like "[x] started playing" and "You endorsed x!".
- Click the mark for their card, the same one the "Look who's back!" chips open. The lines stay exactly as high as before.

### 2026-11-07 · Look who's back: a slim strip instead of the big card (#518)
- "Look who's back!" is now one slim strip above the chat: a chip per familiar face (name, verdict, last seen, the first words of your notes). It never grows, so the chat never jumps.
- No more "Got it": the chips stay for the match and clear themselves when the next one starts. Click a chip for the full card; Esc or a click outside closes it.
- Nope players show up as a red chip in the same strip.

### 2026-11-07 · Change notes without conflicts (#494)
- Behind the scenes: each change brings its own note file, and the pre-release puts them into the changelog, so changes waiting in line don't block each other any more.

### 2026-11-07 · Decision log: faster checks (#493)
- Behind the scenes: the decision log explains how the automatic checks got faster.

### 2026-11-07 · Faster checks on every change (#493)
- Behind the scenes: the automatic checks run in about half the time (cached setup, tests in parallel, capture benchmarks only on main, docs-only changes skip the Windows build).

### 2026-11-07 · Release policy: stable releases are stamped rebuilds (#514)
- Behind the scenes: the project's release rules and decision log now describe how stable releases are built.

### 2026-11-07 · Stable releases say their own version (#514)
- A stable release is now the tested test version's code built again with the stable version inside, so About says "v1.0.0" and it collects no debug samples by default. Installs of that test version are offered the stable one.

### 2026-11-07 · Test versions are now called v1.1.0-pre (#36)
- v1.0.0 is out! Test versions (Settings → Updates → Get test versions) are now called v1.1.0-pre.N, so they come after v1.0.0 and before v1.1.0. They still collect debug samples by default; stable releases don't.

## v0.5: on the way to v1.0

### 2026-11-06 · Real-names check knows the word "Dark" (#511)
- Behind the scenes: the check that keeps real player names out of the code no longer mistakes the word "Dark" for a player.

### 2026-11-06 · Profiles and "Look who was there!" cards say when chat is still being read (#502)
- A player's profile shows "Still reading · N pictures left" next to a match whose chat is still being read, and says that more of their lines may show up. Both go away once it's read.
- A familiar-face card for someone heard in a match that's still being read shows the same badge under "matches together".

### 2026-11-06 · Can't find the window? Start YapTracker again (#505)
- Starting YapTracker while it already runs brings its window to the screen your mouse is on (restored if minimised, still maximised if it was).
- If your screens changed since YapTracker last closed (a screen moved, was unplugged or switched off), it opens on the main screen instead of a spot you can't see.

### 2026-11-06 · A short hiccup says "Reconnecting", not "Not recording" (#506)
- When Windows drops the game window for a moment, Live quietly says "Reconnecting to Overwatch…". The orange "Not recording" banner only shows when it lasts longer than 10 seconds. Every gap is still recorded, however short.
- Behind the scenes: each time the capture ends, the log notes what the game window was doing (size, minimised, in front, display mode, HDR, refresh rate) and when Overwatch last lost and got back focus, and a debug sample keeps the game's last pictures before it and the first one after.

### 2026-11-06 · Recording comes back within seconds when Windows drops the game window (#506, part 1)
- When Windows stops sending pictures of the Overwatch window (more often since Overwatch's 2026-11-02 patch, around alt-tab), YapTracker notices within 3 seconds in a match and reconnects within a second, instead of losing 15-45 seconds of chat.
- If reconnecting keeps failing while Overwatch is in front, YapTracker reads the screen Overwatch is on instead, says so in Live, and goes back to the window the next time Overwatch starts.

### 2026-10-18 · Matches read after the match say so (#501)
- A match whose chat is still being read after it shows "Still reading · 37 pictures left" in Sessions (and its day shows "Still reading"); the ones queued behind it say "Waiting to be read". The badges go away by themselves once the chat is read.
- A match's transcript says how far reading is ("63 of 100 pictures done, ~2 min") with a progress bar, and new lines show up while you look at it.
- Live says how much is left: "Reading the chat of 3 earlier matches: 214 pictures left (~4 min)", and during a Competitive match how many earlier matches still wait.

### 2026-10-17 · Yap snaps with many lines fit the window (#499)
- The yap snap window never grows past the YapTracker window: the middle scrolls, and Save PNG, Copy and Close always stay in view. The preview shrinks to fit; click it to see it full size. The saved and copied picture stays full size.
- Scrolling inside a dialog no longer closes it.

### 2026-10-17 · Other windows over the chat box aren't chat (#497)
- Where YapTracker reads the chat box from the screen (Windows 10, or when the game window stays black), a window on top of it (File Explorer, a tooltip) is no longer read as chat. Live says "Another window covers Overwatch's chat box" while it lasts, and reading goes on by itself once it's free.
- Text far to the right of a chat message in another colour (like a folder path) is no longer glued onto the message.

### 2026-10-17 · Steadier CI (#487)
- Behind the scenes: two checks that failed now and then on the build servers wait for what they need instead of a fixed time, so new builds don't get stuck behind a flaky test.

### 2026-10-17 · Reviews before the push (CLAUDE.md)
- Behind the scenes: changes are now reviewed before they're pushed, and how deeply depends on what they touch (docs: none, small fixes: a light review, capture/reading/storage/threads/updates: a full one), so CI runs once per change.

### 2026-10-17 · The name check knows the game's own words (#483)
- Behind the scenes: the test that keeps real player names out of the public repo no longer trips over words from the game lists (a player named like a map's word); it stays strict for every other name.

### 2026-10-16 · No false ◇ from colourful maps behind the chat (#475)
- A ◇ at the end of a line now only marks a real icon or emoji. Colourful scenery right behind the end of a line (a red wall, a green floor) no longer counts as one, which showed up a lot with pink chat colours.

### 2026-10-16 · Recording never stops silently (#457)
- If reading the chat keeps failing, Live says so in words and the time counts as "not recording"; it goes away by itself once reading works again.
- A database hiccup can no longer stop the chat reader or the capture for the rest of the evening: they note it in the log and go on.

### 2026-10-16 · Chat kept at quit is read, however long you were away (#474)
- When YapTracker was closed before it finished reading a match "after the match", it reads that chat at the next start, also days later, into the match it came from. Live says "Reading N chat pictures from your last session" while it does.

### 2026-10-16 · No lost lines after a tidy-up or a merge (#458)
- When the tidy-up after a match removed a misread name, the next line from someone read the same way could get lost. Now that name simply becomes a player again, and after a merge a line still on screen goes to the player it was merged into.

### 2026-10-16 · Line pictures for every Windows user name (#459)
- Line pictures, Read again and debug samples now also work when your Windows user name has letters like ü, ö or ß in it.

### 2026-10-16 · A failed backup never replaces a good one (#461)
- Backups are written to a temporary file first and only then get their name. A backup that fails halfway (a full disk, a crash) leaves today's good backup as it was, and its leftover is cleared at the next backup.

### 2026-10-16 · Void's evening CPU, recounted (#476)
- Behind the scenes: CLAUDE.md and the decisions log say ~19 % (not ~18 %) for Void's evening and name the reason: mostly the after-match reading while the game sits in the menu, then the match signals between matches. In match it stays at 10.5 %.

### 2026-10-16 · The planning chat edits issues too
- Behind the scenes: CLAUDE.md says the planning chat also files, comments and ticks issues directly, so issue bodies are re-read right before an edit and its comments are marked _(planning chat)_.

### 2026-10-16 · A pause at shutdown no longer marks every later match incomplete (#463)
- If YapTracker was shut down while paused or while recording was broken (Windows shutting down, a power cut), the open "not recording" span is now closed at the next start, at the last thing it recorded. Later matches no longer show it, and the export no longer calls them incomplete.

### 2026-10-16 · Spicy marks stay put (#460)
- A line you marked spicy keeps its mark when YapTracker reads it again or tidies up after the match, so the heads-up when that player is back really comes. Overwatch's own report mark stays too.

### 2026-10-16 · The evening's CPU number is the real average (#476)
- Settings → About: an evening's "whole app … of a core" is now the average over the whole evening, not only of the minutes while chat was being read, so it's lower and fairer (one of Void's evenings: 18 % instead of 37 %). Evenings already listed keep their old number.
- README → Known limits: what to do on Windows 10 or an older CPU, and what YapTracker costs between matches.

### 2026-10-16 · A broken settings file no longer stops YapTracker (#456)
- If the settings file got broken (a power cut or a full disk while it was saved), YapTracker starts with the default settings, keeps the old file in the data folder and says so once in Live.
- Settings are now fully on disk before they replace the old file, so a power cut leaves the old or the new settings, never a broken file.

### 2026-10-16 · Lighter on your PC in matches (#115)
- In a match YapTracker now looks at the game 2 times a second instead of 4, like between matches. A chat line stays on screen for about 9 seconds, so it is still seen many times; the copying of the game picture costs about half as much.

### 2026-10-16 · Stable releases are promoted test versions (#454, part 2)
- Behind the scenes: a stable release is a tested build published again as it is (workflow "Promote pre-release to stable", only when Marv says so); its notes gather everything since the last stable release. After v1.0.0, test versions are named like v1.1.0-pre.512. README explains stable vs test versions.

### 2026-10-16 · Stable releases, test versions if you want them (#454)
- Settings → About has a new switch, "Get test versions (pre-releases)": off means you get stable releases only. Until the first stable release (v1.0.0) is out, every new build still reaches you.
- `update.ps1` installs the newest stable release; `update.ps1 -PreRelease` installs the newest test version.

### 2026-10-16 · FPS check compares the same map (#448)
- Behind the scenes: `tools/evidence.py` compares YapTracker running vs paused on the same map only, and leaves out hero-select and partial minutes, so the FPS verdict no longer blames YapTracker for a heavier map.

### 2026-10-16 · A full disk or a hiccup in Windows OCR no longer loses chat (#452)
- When a line's picture or a debug sample can't be saved (for example on a full disk), the chat line is still saved. Read again then says the line has no picture.
- With less than 1 GB free, debug samples pause and Live says so: "Disk almost full: debug samples paused". They start again by themselves once there's space.
- When Windows OCR gives up on a frame ("Operation aborted"), it tries once more, and then the best reader reads that frame. No frame is lost.

### 2026-10-16 · Settings kept in memory (#451)
- The app window keeps its place again, also when it moves at the same moment as a match signal.
- No more short "crash" gaps in recording when settings are saved: the capture never reads the settings file anymore, and a save that finds the file busy simply tries again.

### 2026-10-13 · Live card header on one line (#449)
- In Live, "Make a yap snap", the channel colours and the Callouts switch now sit on one line.

### 2026-10-12 · The export's Markdown by day (#443)
- With Markdown on, the export has one file per day you played (`days/2026-10-11.md`), like the Sessions tab: a late night stays in the day it began, matches are numbered in their day, and breaks show between play blocks. The JSON keeps its sessions and also tells each match's day and number in it.
- Map names keep their own spelling ("Throne of Anubis", not "Throne Of Anubis"), in Sessions and in the export.

### 2026-10-12 · The FPS line says how chat was read (#444)
- Behind the scenes: each in-match minute of the game's FPS in the log now names the reader that read chat in it (best or light); when chat was quiet, the reading set for that match (after: read after the match). So the FPS check per reading mode compares like with like.

### 2026-10-12 · Sessions by day (#440)
- Sessions lists the days you played: one row per day with the time you really played, how many matches and yaps. A late night counts to the day it began, until 5 in the morning.
- A day shows all its matches numbered 1, 2, 3... with a quiet "Break, 1 h 20 min" between play blocks.
- Search results, profiles and Live number matches per day too, and a search result opens its match inside its day.

### 2026-10-12 · Evidence script (#437)
- Behind the scenes: `tools/evidence.py <data folder>` answers the waiting issues from the logs, a copy of the database and the debug samples (CPU per evening, FPS running vs paused per reading mode, Competitive matches and rounds, ranked end samples, notes and familiar faces), as plain text with ids only.

### 2026-10-12 · Every PR gets a code review
- Behind the scenes: every change now gets an automatic code review before it is merged; clear findings are fixed in the same change, bigger ones become bug issues.

### 2026-10-12 · The evening line counts more (#437)
- Behind the scenes: the evening line in the log also counts Competitive matches (with their merged rounds), familiar faces shown (live and after the match) and players with notes, and each familiar-face card is one log line (player ids only), so the Definition-of-done checks come from the log.

### 2026-10-12 · Light reading checked against a real match (#432)
- Behind the scenes: a replay of a real Quick Play match read live and light (54 chat frames, names made up) proves that after the tidy-up it has exactly the lines the best reader stores on its own: no repeats, no pieces, nothing missing.

### 2026-10-11 · Map names written right (#435)
- Sessions writes map names like "King's Row" instead of "King'S Row".
- Matches from the first days get their map and mode from the game lists once ("3 Colo Seo" becomes Colosseo); what was only misread text is cleared. A backup is made first.

### 2026-10-11 · The tidy-up shows itself and clears up (#432)
- The tidy-up after a light match says in the log when it starts, pauses for the next match, resumes and finishes ("tidied match N: … fixed, … found, … removed").
- It removes light-read repeats and pieces that the best reader doesn't see in the same moments; lines you fixed or flagged by hand always stay.

### 2026-10-11 · Light reading: no repeats, no fragments (#432)
- Opening the chat box no longer stores its history again as new lines, also when the light reader can't read the input row.
- A line the light reader read only in part ("so please n", "were in the") is no line of its own anymore: it belongs to the whole line, and a whole reading that comes later replaces the part.
- A line found between two known lines is stored only once it was read the same way twice.

### 2026-10-11 · Other matches read live and light by default (#413)
- New installs read "Other matches" live and light: it costs your game almost nothing, and the best reader tidies up afterwards. Competitive stays "After the match". A choice you already made stays as it is.

### 2026-10-11 · What's new after an update (#412)
- After an update, YapTracker shows once what changed since the version you had: "Fresh paint! Here's what changed since …". Never in a match: it waits until the match is over.
- Settings → About → "What changed in v…" shows it again any time.

### 2026-10-11 · Missed lines become a number (#425)
- When YapTracker reads a chat line twice but doesn't store it, the log says so ("seen twice but never stored") and keeps a debug sample of that moment. The evening line counts them, so missing lines show up as a number instead of a feeling.

### 2026-10-11 · No empty lines, no new player for a misread callout name (#424)
- A callout whose message wasn't read yet is no longer stored as an empty line; the full line comes with the next read. The empty lines already stored go once at the next start (a backup is made first).
- A callout with a misread name (one letter off) keeps the name its hero had in the lines before, so it stays with the right player, and your crew stays your crew.
- Behind the scenes: real player names that slipped into the code and the changelog with #423 are replaced by made-up ones.

### 2026-10-11 · The chat field's hint is no line (#422)
- "PRESS TAB TO CYCLE CHANNELS", the hint in Overwatch's empty chat field, is never stored as a line from "Match" anymore. The one already stored goes at the next start, with the player "Match" it made (a backup is made first).

### 2026-10-11 · Missed lines are stored after all (#423)
- A line that one read missed and a later read found between two stored lines is stored now, in its place, in the match it belongs to. Two lines after a match on Oct 11 were lost this way.

### 2026-10-11 · Second screen: it stays where it opens (#420)
- On your second screen YapTracker stays where it opens, at the saved place, instead of jumping up with its title bar above the screen. A move after the start was what pushed it up; there's none anymore when the screen has other scaling than the main one.

### 2026-10-11 · Friend notices start no match (#417)
- A friend notice in the menu, like "2 friends playing Overwatch.", no longer starts a match that then runs until the next hero select. Only typed chat and callouts do. The notices are still kept, as lines outside a match.

### 2026-10-11 · Update now, whenever you like (#416)
- Update now always says Update now and works when you click it, also while YapTracker thinks a match runs. It used to say "After this match" and stay greyed out, even in the menu.

### 2026-10-11 · Title bar fully on the screen (#414)
- YapTracker's title bar is no longer cut off at the top of your second screen: a window is never placed above its screen's top edge, only Windows' invisible border at the sides and below may stick out. A place saved 10 px too high moves down at the next start.

### 2026-10-11 · Opens at its size on a second screen (#410)
- YapTracker opens on your second screen at the size you left it, instead of too tall with its top above the screen. It's born right there, and Windows no longer gets the place in two different units when the second screen has other scaling than the main one.

### 2026-10-11 · Fewer false ◇ (#402)
- Plain lines no longer get a ◇ for an icon that isn't there. It came from the game's scenery right after a short line: something bright behind it for a moment. A ◇ now needs the icon in at least half of the readings, and bright scenery doesn't count.
- System lines (`[Name] left the game.`, `You endorsed …!`) never get one, and a `[Report]` link with a ◇ after it is still taken off and marks the line spicy.
- Lines you already have are checked once against their picture, in the background between matches: where no icon is there, the ◇ goes. The pictures stay as they are.

### 2026-10-11 · Clicking the tab you're on (#404)
- Clicking the icon of the tab you're already on no longer reloads it with the opening animation: on its main view nothing happens, so your scroll position and what you typed stay. Live never reloads or clears.
- From a player's profile, a match transcript or calibration, that same icon takes you back to the tab's list or overview, without the animation.

### 2026-10-11 · Your chat colours (#401)
- Chat lines take Overwatch's own colours: Team `#00c1ff`, Match `#fd8d00`. System lines stay grey, and lines without a channel ("Chat") too.
- Settings → Chat colours: pick each channel's colour (picker or hex) and see a line in it right away, no restart. Reset to Overwatch defaults puts them back. A colour that's hard to read on the dark background says so, but you can keep it.
- Yap snaps in the YapTracker night look use your chat colours, and system lines in a snap take the system colour like in Live.

### 2026-10-11 · Fewer lines filed as Chat (#403)
- Match and team lines on a bright map (snow, sky, white walls) now get their channel from the diamond or the team icon in front, instead of landing in grey Chat.
- Comms-wheel lines like `Name (Hero): Hello!` and system lines like `[Name] left the game.` are read again when the icon in front came out as a stray mark or space.
- When the icon can't be seen, YapTracker no longer guesses Team or Match from the colour on an HDR screen, where both look the same yellow: such a line stays Chat instead of landing in the wrong channel. You can still move it with a click.
- Settings → About → Last evenings has a Chat column: the share of lines YapTracker couldn't place in Team, Match or Group, to watch it. Earlier evenings get it filled in from what's stored.

### 2026-10-11 · One switch per row (#397)
- Export and yap snaps: every switch has its own row and says right under it what it does, instead of several switches side by side with one hint for all.
- Line pictures switch off while Anonymize names is on (they show the names), and Keep me & my crew only works with Hide names. Both are greyed out until then and say why.

### 2026-10-11 · Pre-releases again (#398)
- Behind the scenes: two hiccups in the build had stopped new pre-releases after v0.5.420. This one also brings the lighter capture between matches (#350).

### 2026-10-10 · Lighter between matches (#350)
- Between matches YapTracker now asks Windows for 2 pictures of the game a second instead of 4, in a match still 4. Windows copies the whole game window for each one, and between matches that was the biggest part of YapTracker's CPU. Menu chat stays on screen for seconds, so nothing is missed.

### 2026-10-10 · Choose how much space line pictures take (#389)
- Settings → Your data has a slider for the line pictures, from 50 MB to 5 GB (2 GB unless you change it). It shows what's used against the limit: "Line pictures: 78 MB of 2 GB".
- Lowering it says first what goes ("Frees 340 MB: the pictures before August go") and deletes it when you let go, oldest months first. Raising it deletes nothing.

### 2026-10-10 · Settings opens at once (#387)
- Settings opens right away again instead of after 1–2 seconds. The sizes of the line pictures and debug samples are counted once when YapTracker starts, and show "…" for that moment.
- Behind the scenes: saving a debug sample no longer re-measures every older sample, and any view that takes 150 ms or more to open says so in the log (`ui: settings took … ms`).

### 2026-10-10 · CPU by thread (#350)
- Behind the scenes: once a minute the log now also splits YapTracker's CPU by thread (`cpu threads: …`), to find where the time between matches goes. Most of it doesn't belong to any measured part yet.

### 2026-10-10 · Update now (#46)
- **Update now** in the update banner, in What's new and in Settings → About: YapTracker closes, a window shows the download, and the new version starts by itself. Your data stays where it is.
- During a match the button says **After this match**: an update never interrupts a game.
- If the update fails (no internet, say), the window says why and YapTracker starts again as it was.

### 2026-10-10 · A new version? YapTracker tells you (#46)
- When a newer YapTracker is out, Live shows a calm banner with **What's new** (every change since your version) and **Later**. Settings → About says the same, with **Check now**.
- YapTracker asks GitHub once a day which version is newest, never during a match. Nothing else is sent. Settings → About → **Check for updates once a day** switches it off.

### 2026-10-10 · The map from the end screen (#383)
- A match whose hero select YapTracker missed now gets its map from the end screen ("VICTORY ESPERANÇA"), so Sessions shows it too. A map that hero select already read is never replaced.
- Behind the scenes: if the end screen names another map than hero select did, the log says so. That's the check that YapTracker doesn't write wrong maps.

### 2026-10-10 · No more "typing" (#382)
- Overwatch doesn't show when someone is typing, and YapTracker never pretended to know: it sees lines once they're sent. The words now say so. Live says "Ears open. No new yaps right now.", and Sessions, Yappers, the export, Settings → About and the README say "writes in chat" or "no yaps" instead of "types".

### 2026-10-10 · More maps known (#378)
- Grímsvötn, the new Escort map, is now recognized. It was read correctly three times since yesterday, but YapTracker didn't know the name yet.
- When the queue and the map run together in one reading ("UNRANKED MIDTOWN"), or the map is washed out at first, hero select is now looked at again until the map is there too, not only until the queue is known.
- A match that the "HERO DETAILS" hint confirmed on a menu (role select, the map vote) now still gets its queue and map from the hero select that follows.

### 2026-10-10 · How well each evening was read (#379)
- Settings → About has a new **Last evenings** table: one row per evening with its matches, how often the map, queue and result were read, how many lines I wasn't sure about, how many you fixed by hand, and how much CPU YapTracker used. A real drop in reading quality now shows at a glance.
- The evenings since October 1 are filled in once at the first start, so there's something to compare with right away.
- Behind the scenes: at the end of every evening (Overwatch closed, YapTracker quits, or the next evening starts) the log gets one `evening` line with the same numbers and more detail.

### 2026-10-10 · A quiet chat no longer splits a match (#377)
- When nobody writes in chat for five minutes in the middle of a match, the next line now stays in that match instead of starting a new one without a map. A match ends with its end screen or the next hero select.
- Matches split like that before are put back together at the next start, with all their lines and the result. YapTracker backs up your data first, and the log names every merge.

### 2026-10-10 · Menu changes counted (#350)
- Behind the scenes: between matches, the log line "no chat in the box between matches" now also says how many frames looked new that minute, so the next evening shows how often the menu's art fools change detection.

### 2026-10-10 · Old split rounds put back together (#371)
- Competitive Escort and Hybrid matches that were split into two (one per side) are merged into one match at the next start, with all their lines, the heart and the result. YapTracker backs up your data first, and the log names every merge.

### 2026-10-10 · Competitive rounds stay one match (#364)
- In Competitive on Escort and Hybrid maps, where both teams take turns attacking, the side swap's hero select no longer starts a second match: Sessions shows one match with all its rounds.
- If YapTracker couldn't read the queue, a second round on the same map tells it the match is Competitive, so your Competitive reading choice applies from then on.

### 2026-10-10 · Yap snaps show names (#366)
- A yap snap now shows the names as they are. Switch on **Hide names** for a snap you post anywhere; it starts off each time.

### 2026-10-10 · Privacy test knows two more words (#369)
- Behind the scenes: the test that keeps real player names out of the code no longer mistakes two players named like ordinary words for a leak.

### 2026-10-10 · Opens on its own screen at its size (#365)
- YapTracker now opens straight on the screen you left it on, at the size you left it, instead of opening on the main screen and moving over. That should end the window coming back too tall on a second screen with other scaling.
- Behind the scenes: the log says how the window scales at every start (its DPI, its screen's DPI, its DPI awareness), and how it really landed after 1 and 3 seconds.

### 2026-10-07 · Quitting keeps the chat (#349)
- If you close YapTracker right after a ranked match, before it read that match's chat, the chat is kept and read at the next start, into the right match, with the times it was said.
- Behind the scenes: the crash note for unread chat was never written (a bug since #335); a crash mid-match now really shows up as "not recorded".

### 2026-10-07 · README: reading per kind of match (#361)
- The README explains in a few sentences how chat is read in Competitive and other matches, and what that can't do.

### 2026-10-07 · Read again says when it can't (#357)
- With line pictures switched off, or none left for a match, **Read again, best quality** is greyed out and says why, instead of running and finding nothing.

### 2026-10-07 · Back-to-back matches stay whole (#356)
- When the next match starts before the last one's chat was read, both wait together. If memory gets tight, YapTracker now drops only pictures that other pictures of the same match cover, never the first or last of a match, and the log says which match lost some.

### 2026-10-07 · An older version says so (#352)
- If an older YapTracker is started on data from a newer one, it now says so in its window ("Your data is from a newer YapTracker … run tools/update.ps1") instead of failing to start. It records nothing and leaves your data untouched.

### 2026-10-07 · CPU line per state (#351)
- Behind the scenes: the log's once-a-minute CPU line says whether that minute was in a match, between matches, paused or without the game, so each can be measured on its own.

### 2026-10-07 · Unknown queue: the lighter choice (#345)
- When YapTracker can't tell whether a match is Competitive (glare on hero select, or it started mid-match), it reads the chat the lighter of your two ways: After the match, then Live light, then Live best. So a ranked match never costs more than you chose for ranked.

### 2026-10-07 · Ranked spotted more often (#342)
- When hero select's queue ("COMPETITIVE", "UNRANKED"…) didn't read at first, YapTracker now looks again while hero select is up, also with two colour tricks against glare. So more ranked matches get their "Competitive" reading.

### 2026-10-07 · Lighter in the menus (#115)
- Between matches, when the chat box only shows menu art and no chat, YapTracker reads it every 6 s instead of every 1.5–3 s. As soon as a new line shows up, it's back to normal.

### 2026-10-07 · New season's hero (#318)
- The new hero Doctrine is known by name, so their callouts ("Enemy Doctrine!") count as callouts, not yaps.

### 2026-10-07 · Yap snaps from Live (#325)
- Live's chat card has **Make a yap snap**: click the lines you want (shift-click for a stretch), then Make the snap.
- Select two or more lines with the mouse and **Snap these** shows up right there.
- Sessions says where snaps are: "Open a match to read it back or make a yap snap."

### 2026-10-07 · Two lines no longer glued together (#329)
- When OCR read a name's brackets as I or l ("IBravolnCharliel: …"), the line was glued onto the one above. A row with its own chat icon now always starts a new line, and such a name comes out without the misread brackets.

### 2026-10-07 · No hotkeys unless you want them (#328)
- YapTracker no longer takes any key combo by default: everything has a button, and Ctrl+Alt is AltGr on German keyboards. Hotkeys you set yourself stay.
- Settings → Hotkeys shows "Not set" for each action, **Change** to set one and **Clear** to take it away again, right away.

### 2026-10-07 · Read again, best quality (#333)
- Sessions → a match → **Read again, best quality** reads every line again from its saved picture with the best reader and keeps a new reading only where it's better. A line's popup has **Read this line again**.
- It says how it's going ("Reading 23 lines again… 7 better so far.") and waits while a match runs. Lines you fixed by hand are never touched. It fixes misread lines; lines YapTracker never saw can't be found this way.

### 2026-10-07 · Light matches tidied up afterwards (#336)
- Competitive now reads **after the match** by default: your ranked FPS stays untouched.
- A match read "Live, light" gets tidied up once the game is idle: YapTracker reads its chat pictures again with the best reader, fixes misread lines and adds the ones Windows OCR missed, at the time they were said. Live says "Tidied up the last match: 3 lines fixed, 2 found."
- Lines you fixed or deleted by hand stay as they are. If the next match starts first, the tidy-up waits for the next break.

### 2026-10-07 · Read after the match (#335)
- Settings → Reading has a third choice for Competitive and for other matches: **After the match**. YapTracker keeps the chat pictures during the match and reads them once it's over, so your game pays nothing for the chat.
- Live says it in words during such a match: "Competitive: reading after the match. Your FPS stays untouched." Afterwards it counts down the pictures it still has to read.
- Faces from that match show up after it: "Look who was there!". Their lines keep the time they were said.
- If YapTracker closes before it could read them, the time shows up as "not recorded" in Sessions, never as a silent hole.

### 2026-10-07 · Reading per kind of match (#331)
- Settings → Reading has two choices now: how the chat is read during Competitive, and during every other match. "Live, light" (Windows OCR) costs your game almost nothing; "Live, best quality" is RapidOCR.
- Competitive reads light from now on; other matches stay on best quality. Between matches the chat is always read with the best quality.
- If you had switched to Windows OCR by hand, every match now reads light, and between matches it's RapidOCR again.

### 2026-10-06 · Umlaut runs (#322)
- Behind the scenes: long umlaut runs like "täääät" stay as they are for v1; they don't come up in real chat.

### 2026-10-06 · Lighter chat reading (#115)
- Reading the chat takes about a third less CPU: YapTracker finds the lines on a smaller copy of the chat box and still reads each line at full size.

### 2026-10-06 · New season's map (#318)
- The new map Watchpoint: Grimsvotn is known by name, so its matches show it in Sessions.

### 2026-10-06 · Gentler on Windows 10 (#319)
- On Windows 10, YapTracker copies from the screen far less often: the chat box twice a second instead of 4 times (once a second while the chat doesn't change), and the match screens in 4 pieces instead of 7. The game waits for each copy, so it waits much less.

### 2026-10-04 · No more fake matches (#307)
- Chat outside a match (login lines, the Practice Range while you queue) no longer counts as a match of its own. It shows at the top of the next match, before a "The match starts" line, with a minus time.

### 2026-10-04 · A quality floor in CI (#310)
- Behind the scenes: the checks now fail if test coverage drops under 80 % or a function gets too tangled, and a slow test machine can't turn them red any more.

### 2026-10-04 · Locked versions (#309)
- Behind the scenes: every build uses exactly the library versions of v0.5.327, so an update only changes what YapTracker's own code changes.

### 2026-10-04 · Friend-list notices aren't familiar faces (#306)
- "[Name] stopped playing Overwatch." and "[Name] started spectating." are system lines now: no more "Look who's back!" card for a friend going offline. System lines never count as meeting someone, and the ones already stored are fixed at the next start.

### 2026-10-04 · Hero select on bright maps (#300)
- Matches on very bright maps start at hero select again, even when HDR washes out the "ASSEMBLE YOUR TEAM" banner: YapTracker also knows the "F1 HERO DETAILS" hint at the bottom of the screen, so these matches show their mode in Sessions like the others.

### 2026-10-04 · Lighter match detection (#303)
- YapTracker looks for the hero-select screen every few seconds instead of every second (every 5 s in a match, 2 s between matches). It still catches every match start and uses about 2 % less of a CPU core.

### 2026-10-04 · Where the CPU goes (#302)
- Behind the scenes: once a minute the log says how much CPU each part takes (reading, change detection, match signals, debug samples, capture, the rest), and the game-FPS line says whether you're in a match or between matches.

### 2026-10-04 · The window fits its screen again (#299)
- YapTracker no longer comes back taller than its screen: it never opens bigger than the screen it's on, the title bar stays reachable, and on a screen with different scaling it gets moved a second time to land where you left it.

### 2026-10-04 · Repeats keep their neighbours (#296)
- When someone says the same thing again a few seconds later, the repeat and the lines in between are all kept. Before, they could go missing.

### 2026-10-04 · Better readings replace, not repeat (#293)
- When YapTracker reads a line again and finds its umlauts ("müp möp" after "mup mop"), the better reading replaces the first one instead of showing up as a second line.

### 2026-10-04 · Steadier CI (#273)
- Behind the scenes: the Windows capture test accepts the runner refusing capture settings, which the app already handles, so CI stops failing at random.

### 2026-10-04 · Long umlaut runs (#266)
- Stretched words keep every umlaut too: "täääätüüüütatäääää" now reads exactly as written.

### 2026-10-04 · Callouts read right (#290)
- Callouts are written as the comms wheel says them: "Eall back!" becomes Fall back!, "Enemy llari!" Enemy Illari!, and pieces like "My" or "/ Enemy" are no longer lines of their own.
- A callout read once with a garbled name is the same line as the clear one, not a second yap.

### 2026-10-04 · Callouts out of the way (#289)
- Live and match transcripts hide comms-wheel callouts ("Group up!", "Enemy Sombra!") by default, so the chat is what people wrote. The Callouts switch next to the channel names shows them again, with a count of how many are hidden.

### 2026-10-04 · Real map, mode and hero names (#276)
- Maps, modes and heroes are matched against Overwatch's real names: "ESPERANCA" becomes Esperança, "Zenyata" Zenyatta, and garbage like "INRONKED ALU9CK" is left out instead of stored.

### 2026-10-04 · Fix a line's channel (#283)
- Click a chat line and pick Team, Match, Group or System when YapTracker got the channel wrong. Undo is right there, and a later reading never changes it back.

### 2026-10-04 · Heart a match (#282)
- Heart a match with one click in Live, while it runs or right after, to find it again: Sessions shows the heart, and you can heart a match there afterwards too.

### 2026-10-04 · What's new since your version (#281)
- After an update, `tools/update.ps1` lists everything that's new since the version you had, not just the newest release. Umlauts and icons print cleanly in every PowerShell.

### 2026-10-03 · Matches split right (#275)
- Hero select is seen on very bright maps too (New Junk City after the map vote), so the match starts there, not with the next chat line.
- Restarting YapTracker mid-match (an update) no longer splits the match in two: it goes on.

### 2026-10-03 · Icons stay put (#259)
- A line's picture now shows the whole row: the channel icon, the full name, the text and the icon at the end, so ◇ always points at something you can see.
- "Thanks!", "Group up!", "Fall back!" and "I need healing!" always get their ◇, and a ◇ seen once doesn't vanish on a later reading.

### 2026-10-03 · Unsent typing stays private (#254)
- What you type in Overwatch's chat box isn't saved until you send it. No more garbled messages from someone called "Mateh".

### 2026-10-03 · Opens where you left it (#253)
- YapTracker opens on the same screen, at the same place and size (maximised too), also after an update. No more dragging it to the second screen every evening.
- If that screen is unplugged, it opens at the usual place. Settings → About → Reset window position brings it back if it's ever out of reach.

### 2026-10-03 · No more empty matches (#270)
- Sessions, search and exports skip matches with no lines and no result, including the ones left by pressing New match before a match.

### 2026-10-03 · Start match / End match (#269)
- The New match button now says what it does: End match during a match, Start match between matches. It's rarely needed, because matches start at hero select and end at the result screen.
- Pressing it twice, or just before a long queue, no longer leaves empty matches. A press right before hero select becomes that match.

### 2026-10-03 · Live says where the match is (#268)
- Live says whether you're in a match (map, mode, time), the match is over (Victory or Defeat), or you're between matches, where the next one starts by itself at hero select.
- After the result, the chat card says "Last match" and keeps its lines until the next match starts.

### 2026-10-03 · Lighter when busy (#249)
- After a minute above 15 % of a CPU core, YapTracker reads the chat every 3 s instead of every 1.5 s for the next minute. A line stays on screen ~9 s, so nothing is missed, and the game gets the CPU back.

### 2026-10-03 · Umlauts from the picture (#247)
- Umlauts are kept even when a line has no German word in it, like "nö", "jüt" or "täääätüüüü": YapTracker spots the dots in the line's picture.

### 2026-10-03 · Workflow (no issue)
- Behind the scenes: Claude Code pushes and merges its own PRs once CI is green (CLAUDE.md).

### 2026-10-03 · A black game window: the screen instead (#236)
- If Windows only sends a black picture of the Overwatch window, YapTracker reads the screen Overwatch is on instead and says so in Live. It tries the window again at the next start.

### 2026-10-03 · update.ps1 fits the window and keeps itself current (#246)
- The download bar stays on one line, also in a narrow window or Windows Terminal: it gets shorter instead of wrapping.
- Your saved `update.ps1` updates itself first, so you always get the newest one, including the "what's new" after an update.

### 2026-10-03 · Hotkeys on any keyboard (#245)
- Hotkeys work with any keyboard layout (Dvorak, QWERTZ…): the letter you press is the one saved, shown and used.
- Ä, Ö, Ü and ß are refused with a hint: Windows can't use them as hotkeys.

### 2026-10-03 · Lighter on Windows 10 (#248)
- Windows 10: YapTracker now copies only the chat box from the screen instead of every frame the game draws. That was costing Void a lot of FPS.
- No more yellow border around Overwatch on Windows 10.

### 2026-10-03 · Capture modes measured (#229)
- Behind the scenes: measured how each way of capturing affects the game's FPS in a real match. None caps Overwatch at the refresh rate, so capture stays as it is.

### 2026-10-03 · Release notes in plain words (#239)
- Every release now says what's new in plain words, and this changelog keeps the list.
- After an update, `tools/update.ps1` tells you what's new.

### v0.5 so far (2026-10-02 and 03)
- A README with a quick start, install, calibration, hotkeys and the known limits.
- Windows 10 records again: the capture asked for settings only Windows 11 has.
- "Use GPU for OCR" is gone: it made Overwatch stutter. Reading stays on the CPU, and the window can't freeze any more while the reader loads.
- A verdict in one click: in the Yappers list, or by clicking a name in the chat.
- Fix or delete a chat line right where you see it, with Undo. Fixed lines keep a small "edited" mark, and Edit toggles, one line at a time.
- Chat text can be selected and copied in the app window, one "Name: message" per line.
- Half a screen is enough: every view works from 720 px wide, next to OverLooker.
- Group and system lines are recognised by their icons, with Void's colours too.
- Overwatch in Fullscreen and Windows sends only black? YapTracker says so, and how to fix it.
- `tools/update.ps1` pushes a payload progress bar and downloads faster.
- Behind the scenes: the game's FPS (from Overwatch's own counter) and the PC's system info go into the log, so YapTracker's cost can be measured.

## v0.4: Browse (M4)
- Sessions: every evening, match by match, with the full transcript and the times nothing was recorded.
- Search across all chat: half words, a name, or both, with channel and time filters.
- Exports: your yappers, or everything as documented JSON and Markdown, names anonymised if you like.
- Yap snaps: pick some lines, get a pretty PNG in one of several styles, names hidden by default.
- Settings for reading, hotkeys, start with Windows, your data folder and daily backups.
- Better reading on 4K and HDR screens; comms-wheel callouts dimmed and counted; group chat gets its own colour.

## v0.3: Remember people (M3)
- Yappers: everyone you've met, with verdict stickers (Bestie, Fun, Meh, Nope), notes that save themselves and every yap they wrote.
- "Look who's back!": a card pops up when someone you've met before writes in chat.
- "Who's that?": look up a name from the scoreboard (Ctrl+Alt+F), typos forgiven.
- Merge two yappers that are one person, or add someone by hand.
- Spicy yaps: lines Overwatch or you marked, with a heads-up when those players are back. Never an automatic verdict.

## v0.2: Live chat log (M2)
- Live: the chat streams in while you play and is kept on your PC.
- Zero-touch: starts with Windows, records when Overwatch runs, finds matches and sessions by itself.
- You and your crew are known: your lines say "you", and the crew never gets a "Look who's back!".
- When recording stops, an orange banner says so, it restarts by itself, and the lost time is kept as a gap.
- First-start setup: find Overwatch, draw the chat box, tell it who you are.
- Pause (Ctrl+Alt+P) resumes by itself at the next match.

## v0.1: Read a screenshot (M1)
- Draw the chat box on a screenshot.
- YapTracker reads the lines in it: who said what, and in which channel.
- RapidOCR reads best, Windows OCR is the backup.

## v0.0: Skeleton (M0)
- The app window, in its night look with the nav rail.
- Every change builds on GitHub and becomes a pre-release; `tools/update.ps1` installs and updates it without touching your data.
