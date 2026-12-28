"""Online voices for Read chat aloud (#1032, #1036): samples to listen to and how fast they start.

Development only, never part of the app: it talks to OpenRouter with the test key from `.env`
(`OPENROUTER_API_KEY`) and sends **made-up lines only**, never real chat. Every request asks for
raw sound (PCM) with the routing the app uses (no data retention, no data collection), and the
run stops before it has spent `--budget` dollars (counted from the letters sent and the public
price).

    python tools/online_voices.py probe    # one line by many voices: pitch, brightness, pace
    python tools/online_voices.py samples  # the picked voices, 3 lines each, one page to listen
    python tools/online_voices.py latency  # 20 short lines a model: first and last sound byte

Output goes to `~/yt-shots/online-voices/` (not in the repo).
"""

import argparse
import html
import http.client
import io
import json
import os
import statistics
import sys
import time
import wave
from pathlib import Path

import numpy as np

HOST, PATH = "openrouter.ai", "/api/v1/audio/speech"
PROVIDER = {"zdr": True, "data_collection": "deny", "ignore": ["google-vertex"]}
PRICES = {"inworld/inworld-tts-2-flash": 15.0, "mistralai/voxtral-mini-tts-3-1": 13.0}  # $ / 1M
OUT = Path.home() / "yt-shots" / "online-voices"

# Voices to look at first: names that sound like characters, and a spread of the others.
CANDIDATES = {
    "inworld/inworld-tts-2-flash": [
        "Banjo",
        "Brick",
        "Chip",
        "Hades",
        "Dominus",
        "Pixie",
        "Snik",
        "Morgana",
        "Mortimer",
        "Eldrin",
        "Vinny",
        "Hank",
        "Poppy",
        "Pippa",
        "Wade",
        "Winifred",
        "Seraphine",
        "Lore",
        "Indi",
        "Rupert",
        "Nigel",
        "Zadie",
        "Loretta",
        "Harold",
        "Ambrose",
        "Alaric",
        "Selene",
        "Archie",
        "Blake",
        "Freddie",
        "Hamish",
        "Maisie",
        "Piper",
        "Reed",
        "Tala",
        "Zoe",
        "Heike",
        "Florian",
        "Jannik",
        "Franziska",
        "Matthias",
        "Steffi",
        "Bastian",
        "Birgit",
    ],
    "mistralai/voxtral-mini-tts-3-1": None,  # all of them: most have only a number for a name
}
# Picked from `probe` (2026-12-28) by numbers, not by ear: from the lowest to the highest voice,
# dark and bright ones, flat and lively ones. `samples` speaks these; the first 8 of Inworld's
# are the app's first list.
PICKED = {
    "inworld/inworld-tts-2-flash": [
        "Hades", "Wade", "Vinny", "Brick", "Morgana", "Chip", "Pixie", "Snik",
        "Ambrose", "Loretta", "Tala", "Poppy",
    ],
    "mistralai/voxtral-mini-tts-3-1": [
        "voice_3136", "voice_3140", "voice_3133", "voice_3150", "voice_482", "voice_591",
        "voice_447", "voice_3134", "voice_478", "voice_1787", "en_paul_cheerful",
        "gb_jane_sarcasm",
    ],
}  # fmt: skip
LINES = (
    ("en", "Good game, well played! Thanks for the heals."),
    ("en", "Wait, who let the hamster drive the payload again?"),
    ("de", "Danke für die Heilung, das war richtig knapp!"),
)
PROBE = "Nice shot, that was amazing!"
SHORT = [
    "gg",
    "good game",
    "nice one",
    "thanks for the heals",
    "sorry, my bad",
    "group up with me",
    "well played",
    "hello there",
    "that was close",
    "one more round?",
    "I need healing",
    "on my way",
    "behind you",
    "nice shot",
    "we got this",
    "oh no",
    "great ult",
    "push the cart",
    "see you later",
    "what a save",
]


class Spent(Exception):
    pass


class Client:
    def __init__(self, budget: float) -> None:
        self.key = os.environ.get("OPENROUTER_API_KEY") or _env_key()
        self.budget, self.spent = budget, 0.0
        self._link: http.client.HTTPSConnection | None = None

    def say(self, model: str, voice: str, text: str, fresh: bool = False):
        """(pcm bytes, rate, s to the first sound byte, s to the last, connected anew)."""
        cost = len(text) * PRICES[model] / 1e6
        if self.spent + cost > self.budget:
            raise Spent(f"the budget of ${self.budget:.2f} is used up (${self.spent:.4f} spent)")
        self.spent += cost
        body = json.dumps({"model": model, "input": text, "voice": voice,
                           "response_format": "pcm", "provider": PROVIDER})  # fmt: skip
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        if fresh and self._link is not None:
            self._link.close()
            self._link = None
        for attempt in (1, 2):
            if self._link is None:
                self._link = http.client.HTTPSConnection(HOST, timeout=30)
            # http.client opens the connection again by itself after the server closed it:
            # such a line paid for a new one too
            anew = self._link.sock is None
            started = time.monotonic()
            try:
                self._link.request("POST", PATH, body, headers)
                answer = self._link.getresponse()
                break
            except (http.client.HTTPException, OSError):
                self._link.close()
                self._link = None
                if attempt == 2:
                    raise
        if answer.status != 200:
            raise RuntimeError(f"{model} {voice}: HTTP {answer.status} {answer.read()[:300]!r}")
        kind = answer.getheader("Content-Type", "")
        rate = int(kind.split("rate=")[1].split(";")[0]) if "rate=" in kind else 24000
        first, parts = None, []
        while chunk := answer.read1(8192):
            if first is None:
                first = time.monotonic() - started
            parts.append(chunk)
        return b"".join(parts), rate, first or 0.0, time.monotonic() - started, anew


def _env_key() -> str:
    for line in (Path(__file__).parents[1] / ".env").read_text().splitlines():
        if line.startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    sys.exit("no OPENROUTER_API_KEY in the environment or in .env")


def voices_of(model: str) -> list[str]:
    link = http.client.HTTPSConnection(HOST, timeout=30)
    link.request("GET", "/api/v1/models?output_modalities=speech")
    models = json.loads(link.getresponse().read())["data"]
    return next(m["supported_voices"] for m in models if m["id"] == model)


def samples_of(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm[: len(pcm) // 2 * 2], "<i2").astype(np.float32) / 32768


def look(pcm: bytes, rate: int) -> dict:
    """What tells voices apart without ears: pitch (Hz), brightness (Hz), length, loudness."""
    x = samples_of(pcm)
    peak = float(np.abs(x).max()) if len(x) else 0.0
    loud = np.nonzero(np.abs(x) > 0.05 * peak)[0] if peak else []
    speech = x[loud[0] : loud[-1] + 1] if len(loud) else x
    pitches = []
    size = int(0.04 * rate)
    for start in range(0, max(0, len(speech) - size), size // 2):
        frame = speech[start : start + size] * np.hanning(size)
        if np.abs(frame).max() < 0.1 * peak:
            continue
        own = np.correlate(frame, frame, "full")[size - 1 :]
        low, high = rate // 400, rate // 60  # 60 to 400 Hz
        at = low + int(np.argmax(own[low:high]))
        if own[at] > 0.4 * own[0]:
            pitches.append(rate / at)
    spectrum = np.abs(np.fft.rfft(speech)) if len(speech) else np.zeros(1)
    freqs = np.fft.rfftfreq(max(1, len(speech)), 1 / rate)
    return {
        "pitch": round(statistics.median(pitches)) if pitches else 0,
        "spread": round(float(np.std(pitches))) if pitches else 0,
        "bright": round(float((spectrum * freqs).sum() / max(1e-9, spectrum.sum()))),
        "seconds": round(len(speech) / rate, 2),
        "peak": round(peak, 2),
    }


def save_wav(path: Path, pcm: bytes, rate: int) -> None:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(pcm[: len(pcm) // 2 * 2])
    path.write_bytes(out.getvalue())


def probe(client: Client, models) -> None:
    found = {}
    for model in models:
        names = CANDIDATES[model] or voices_of(model)
        for voice in names:
            try:
                pcm, rate, first, last, _ = client.say(model, voice, PROBE)
            except RuntimeError as error:
                print(error)
                continue
            found[f"{model}|{voice}"] = {**look(pcm, rate), "first": round(first, 2)}
            folder = OUT / "probe" / model.split("/")[1]
            folder.mkdir(parents=True, exist_ok=True)
            save_wav(folder / f"{voice}.wav", pcm, rate)
            print(f"{model:34} {voice:22} {found[f'{model}|{voice}']}")
    (OUT / "probe.json").write_text(json.dumps(found, indent=1))


def samples(client: Client, models) -> None:
    rows = []
    for model in models:
        short = model.split("/")[1]
        for voice in PICKED[model]:
            cells = []
            for index, (lang, text) in enumerate(LINES):
                name = f"{short}--{voice}--{index + 1}-{lang}.wav"
                if not (OUT / name).exists():  # a rerun asks only for what is missing
                    pcm, rate, *_ = client.say(model, voice, text)
                    save_wav(OUT / name, pcm, rate)
                cells.append(f'<td><audio controls preload="none" src="{html.escape(name)}">'
                             f"</audio><br><small>{html.escape(text)}</small></td>")  # fmt: skip
            rows.append(f"<tr><th>{html.escape(voice)}<br><small>{html.escape(model)}</small></th>"
                        f"{''.join(cells)}</tr>")  # fmt: skip
    page = (
        "<!doctype html><meta charset=utf-8><title>Online voices (#1032)</title>"
        "<style>body{font:15px sans-serif;background:#14161f;color:#eee;margin:24px}"
        "th{text-align:left;padding:8px 16px 8px 0}td{padding:8px}small{color:#aab}"
        "audio{height:32px;width:260px}</style><h1>Online voices (#1032)</h1>"
        "<p>Made-up lines. Tell me which voices to keep, and which model.</p>"
        f"<table>{''.join(rows)}</table>"
    )
    (OUT / "index.html").write_text(page, encoding="utf-8")
    print(f"page: {OUT / 'index.html'}")


def latency(client: Client, models) -> None:
    result = {}
    for model in models:
        voice = (PICKED[model] or CANDIDATES[model] or voices_of(model))[0]
        client.say(model, voice, "hello")  # the connection is open from here on
        firsts, lasts, sounds = [], [], []
        for text in SHORT:
            pcm, rate, first, last, anew = client.say(model, voice, text)
            if not anew:  # a line on a connection opened for it is counted below, as "cold"
                firsts.append(first)
                lasts.append(last)
                sounds.append(len(pcm) / 2 / rate)
            time.sleep(1.0)
        cold = [client.say(model, voice, text, fresh=True)[2] for text in SHORT[:5]]
        result[model] = {
            "voice": voice, "lines": len(firsts),
            "first_middle": round(statistics.median(firsts), 2),
            "first_worst": round(max(firsts), 2),
            "last_middle": round(statistics.median(lasts), 2),
            "last_worst": round(max(lasts), 2),
            "sound_middle": round(statistics.median(sounds), 2),
            "cold_first_middle": round(statistics.median(cold), 2),
            "cold_first_worst": round(max(cold), 2),
        }  # fmt: skip
        print(model, result[model])
    (OUT / "latency.json").write_text(json.dumps(result, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=("probe", "samples", "latency"))
    parser.add_argument("--budget", type=float, default=0.15, help="US dollars, at most")
    parser.add_argument("--model", action="append", choices=list(PRICES))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    client = Client(args.budget)
    try:
        {"probe": probe, "samples": samples, "latency": latency}[args.what](
            client, args.model or list(PRICES)
        )
    except Spent as error:
        print(error)
    print(f"spent about ${client.spent:.4f}")


if __name__ == "__main__":
    main()
