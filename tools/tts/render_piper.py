"""Vertonung mit Piper: Leitstelle (Kerstin, mit Funkfilter) und AED (Thorsten) → audio/clips/<id>.mp3.

Piper läuft auf der CPU in Sekunden, eine GPU braucht es nicht. Die Sätze stehen fest: Rufnamen und Leitstellen gibt es
nur aus einer festen Auswahl (content.CALLSIGNS, content.LEITSTELLEN), deshalb erzeugt der Server nichts mehr selbst.

  uv run --group piper python tools/tts/render_piper.py            # alles Fehlende vertonen
  uv run --group piper python tools/tts/render_piper.py --status   # nur zählen

Die Stimmen (zusammen ca. 180 MB) lädt das Skript beim ersten Mal von Hugging Face nach PIPER_DIR (Standard
~/.cache/piper).
"""
from __future__ import annotations

import argparse
import os
import sys
import urllib.request
import wave
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend import speech  # noqa: E402

PIPER_DIR = Path(os.environ.get("PIPER_DIR") or Path.home() / ".cache" / "piper")
VOICES_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


def model_path(model: str) -> Path:
    """de_DE-kerstin-medium → …/de/de_DE/kerstin/medium/de_DE-kerstin-medium.onnx (wird bei Bedarf geladen)."""
    path = PIPER_DIR / f"{model}.onnx"
    if path.exists() and path.with_suffix(".onnx.json").exists():
        return path
    lang, name, quality = model.split("-", 2)
    base = f"{VOICES_URL}/{lang.split('_')[0]}/{lang}/{name}/{quality}/{model}"
    PIPER_DIR.mkdir(parents=True, exist_ok=True)
    for suffix in (".onnx.json", ".onnx"):
        tmp = PIPER_DIR / f".{model}{suffix}.part"
        print(f"Lade Piper-Stimme {model}{suffix}", flush=True)
        with urllib.request.urlopen(f"{base}{suffix}", timeout=60) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.rename(PIPER_DIR / f"{model}{suffix}")
    return path


def funk(pcm, sr: int):
    """Digitalfunk, leicht: Telefonband (ca. 280–3500 Hz), sanfte Kompression, kurze Verzögerung – kein Rauschen."""
    import numpy as np

    x = pcm.astype(np.float32) / 32768
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    lo, hi, s = 280.0, 3480.0, 0.2
    band = 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 8) * (1 + 0.35 * s * np.exp(-((f - 1800) / 700) ** 2))
    x = np.fft.irfft(spec * band, len(x))
    x /= np.abs(x).max() + 1e-9
    k = 1 + 1.5 * s
    x = np.tanh(k * x) / np.tanh(k)
    gap = np.zeros(int(0.12 * sr), np.float32)
    return (np.clip(np.concatenate([gap, x * 0.8, gap]), -1, 1) * 32767).astype("<i2")


def to_mp3(pcm, sr: int) -> bytes:
    import lameenc
    enc = lameenc.Encoder()
    enc.set_bit_rate(48); enc.set_in_sample_rate(sr); enc.set_channels(1); enc.set_quality(2)
    return enc.encode(pcm.tobytes()) + enc.flush()


def render(voice, clip: speech.Clip) -> bytes:
    import numpy as np

    buf = BytesIO()
    with wave.open(buf, "wb") as w:
        voice.synthesize_wav(clip.text, w)
    buf.seek(0)
    with wave.open(buf, "rb") as w:
        sr = w.getframerate()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    if clip.voice.filter.startswith("funk"):
        pcm = funk(pcm, sr)
    return to_mp3(pcm, sr)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    clips = [c for c in speech.collect() if c.voice.engine == "piper"]
    speech.CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    todo = [c for c in clips if not (speech.CLIPS_DIR / f"{c.id}.mp3").exists()]
    print(f"{len(clips) - len(todo)}/{len(clips)} Piper-Clips vorhanden")
    if args.status or not todo:
        return

    from piper import PiperVoice

    voices: dict[str, PiperVoice] = {}
    for n, c in enumerate(sorted(todo, key=lambda c: (c.voice.key, c.text)), 1):
        if c.voice.model not in voices:
            voices[c.voice.model] = PiperVoice.load(model_path(c.voice.model))
        tmp = speech.CLIPS_DIR / f".{c.id}.tmp"
        tmp.write_bytes(render(voices[c.voice.model], c))
        tmp.rename(speech.CLIPS_DIR / f"{c.id}.mp3")  # erst fertig, dann sichtbar
        print(f"[{n}/{len(todo)}] {c.voice.role}: {c.text}", flush=True)
    print("fertig.")


if __name__ == "__main__":
    main()
