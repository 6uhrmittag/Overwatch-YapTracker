"""Supertonic 3 with plain numpy + onnxruntime (#982): text in, sound samples out.

Four small ONNX models from the unpacked voice folder: how long the line takes, the text's
meaning, the sound in `steps` rounds of denoising, and the vocoder that makes samples of it. One
thread, no spinning while it waits: the game keeps its cores. onnxruntime is imported only when
an engine is made, which happens in the voice's own process (voice/child.py), never in the app's.
"""

import io
import json
import re
import unicodedata
import wave
from pathlib import Path

import numpy as np

from yaptracker.voice import characters

VOICES = 10  # 0-4 higher, 5-9 lower
# 4 lost a word in the first test (#982). 6 since #1035: about 20 % less CPU than 8, and of 40
# lines (10 voices x 4) a speech recognizer heard one word differently, none lost one.
STEPS = 6
LANGUAGES = ("en", "de", "es", "fr", "pl", "pt", "it", "nl")  # of its 31: the ones chat is told in
LOUDEST = 0.9  # a line's highest sample at full volume
MAX_CHARS = 300  # a chat line is shorter; a pasted wall of text isn't read out


class Supertonic:
    def __init__(self, folder: Path, threads: int = 1) -> None:
        import onnxruntime as ort

        folder = Path(folder)
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")

        def load(name: str):
            return ort.InferenceSession(
                str(folder / f"{name}.int8.onnx"), options, providers=["CPUExecutionProvider"]
            )

        self._duration, self._encoder, self._estimator, self._vocoder = map(
            load, ("duration_predictor", "text_encoder", "vector_estimator", "vocoder")
        )
        settings = json.loads((folder / "tts.json").read_text(encoding="utf-8"))
        self.rate = int(settings["ae"]["sample_rate"])
        compress = settings["ttl"]["chunk_compress_factor"]
        self._chunk = settings["ae"]["base_chunk_size"] * compress
        self._channels = settings["ttl"]["latent_dim"] * compress
        self._index = np.fromfile(folder / "unicode_indexer.bin", dtype="<i4")
        raw = (folder / "voice.bin").read_bytes()
        n, a, b, n2, c, d = (int(v) for v in np.frombuffer(raw, "<i8", 6))
        values = np.frombuffer(raw, "<f4", offset=48)
        self._ttl = values[: n * a * b].reshape(n, a, b)
        self._dp = values[n * a * b : n * a * b + n2 * c * d].reshape(n2, c, d)
        self.voices = min(n, n2)

    def say(self, text: str, lang: str = "en", voice: int = 0, speed: float = 1.1,
            steps: int = STEPS, seed: int = 0,
            character: "characters.Character | None" = None) -> np.ndarray:  # fmt: skip
        """The line as float samples (-1..1) at `rate`; empty when nothing of it can be said.
        `character`: one that isn't among Read chat aloud's (a video's voice, #1064); `voice`
        then doesn't count."""
        text = " ".join(unicodedata.normalize("NFKD", text).split())[:MAX_CHARS]
        if not any(ch.isalnum() for ch in text):  # only signs: it would hum for a second
            return np.zeros(0, np.float32)
        if not re.search(r"[.!?]$", text):
            text += "."
        lang = lang.lower() if lang.lower() in LANGUAGES else "en"
        text = f"<{lang}>{text}</{lang}>"
        codes = [int(self._index[ord(ch)]) for ch in text if ord(ch) < len(self._index)]
        ids = np.array([[code for code in codes if code >= 0]], np.int64)
        mask = np.ones((1, 1, ids.shape[1]), np.float32)
        # one of our own (#1033): blended, pitch moved
        character = character or characters.of(voice)
        if character is not None:
            ttl = characters.blended(character, self._ttl)
            dp = characters.blended(character, self._dp)
            speed = speed * character.speed / character.pitch
        else:
            voice = voice % self.voices
            ttl, dp = self._ttl[voice : voice + 1], self._dp[voice : voice + 1]
        seconds = self._duration.run(None, {"text_ids": ids, "style_dp": dp, "text_mask": mask})[0]
        samples = int(float(np.ravel(seconds)[0]) / min(2.0, max(0.5, speed)) * self.rate)
        if samples <= 0:
            return np.zeros(0, np.float32)
        length = -(-samples // self._chunk)
        emb = self._encoder.run(None, {"text_ids": ids, "style_ttl": ttl, "text_mask": mask})[0]
        x = np.random.default_rng(seed).standard_normal((1, self._channels, length))
        x = x.astype(np.float32)
        latent_mask = np.ones((1, 1, length), np.float32)
        for step in range(steps):
            x = self._estimator.run(None, {
                "noisy_latent": x, "text_emb": emb, "style_ttl": ttl, "text_mask": mask,
                "latent_mask": latent_mask,
                "current_step": np.array([step], np.float32),
                "total_step": np.array([steps], np.float32),
            })[0]  # fmt: skip
        audio = np.ravel(self._vocoder.run(None, {"latent": x})[0])[:samples]
        return characters.pitched(audio, character.pitch) if character is not None else audio


QUIET = 0.01  # of a sound's peak: below it is the silence around the words
EDGE_S = 0.08  # kept before the first and after the last sound: no clipped start, no cut fade
GAP_S = 0.12  # between the parts of a line ("Noodle says" + the line)
# Silence put before and after what plays. The lead lets a sound output wake up, the tail is as
# long as the model's own was: a stop that comes a little early falls into it (#1017).
LEAD_S, TAIL_S = 0.15, 0.3
HUM = 0.02  # a sound that never gets louder than this is no speech (as in `wav`)


def trimmed(audio: np.ndarray, rate: int) -> np.ndarray:
    """Without the silence the model puts around every sound (about 0.3 s on each side, #1028),
    its loudest sample at 1: parts of one line then sound alike."""
    level = np.abs(audio)
    peak = float(level.max()) if len(audio) else 0.0
    if peak <= HUM:
        return audio[:0]
    loud = np.nonzero(level > QUIET * peak)[0]
    edge = int(EDGE_S * rate)
    return (audio[max(0, loud[0] - edge) : loud[-1] + 1 + edge] / peak).astype(np.float32)


def spoken(engine, text: str, lang: str, voice: int, speed: float, steps: int) -> np.ndarray:
    """A sound as it is kept and joined: made, trimmed, and for a character (#1033) with its
    effect on top."""
    audio = trimmed(engine.say(text, lang, voice, speed, steps), engine.rate)
    return characters.dressed(audio, engine.rate, voice)


def joined(parts: list[np.ndarray], rate: int, lead: float = LEAD_S,
           tail: float = TAIL_S) -> np.ndarray:  # fmt: skip
    """The trimmed parts of one line as one sound, a short gap between them. lead, tail: the
    silence around it; a name that sounds before its line is made (#1035) ends in the gap, and
    the line then needs no lead."""
    parts = [part for part in parts if len(part)]
    if not parts:
        return np.zeros(0, np.float32)
    gap = np.zeros(int(GAP_S * rate), np.float32)
    pieces = [np.zeros(int(lead * rate), np.float32)]
    for index, part in enumerate(parts):
        pieces += ([gap] if index else []) + [part.astype(np.float32)]
    return np.concatenate([*pieces, np.zeros(int(tail * rate), np.float32)])


def pcm16(audio: np.ndarray, volume: float = 1.0) -> bytes:
    """The sound as 16 bit samples (mono), the volume (0..1) already in them. Every line is
    brought to the same loudness first: the voices differ a lot (peaks from 0.25 to 0.55 in
    the first test), and a quiet one would be lost under the game."""
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if peak > 0.02:
        audio = audio * (LOUDEST / peak)
    return (np.clip(audio * min(1.0, max(0.0, volume)), -1, 1) * 32767).astype("<i2").tobytes()


def wav(audio: np.ndarray, rate: int, volume: float = 1.0) -> bytes:
    """A whole WAV file in memory, of `pcm16`'s samples."""
    pcm = pcm16(audio, volume)
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(pcm)
    return out.getvalue()
