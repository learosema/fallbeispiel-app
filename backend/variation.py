"""Zufall pro Durchlauf (Lea, 02.12.2026) – reproduzierbar über einen Seed, den der Browser beim Fallstart würfelt.

- `team`: wer mitkommt (Kollegin/Kollege und dritte Person, voices.yaml `team:`).
- `choose`: gewürfelte Fall-Flags (`random: {begleitung: [true, false]}` im Fall).
- `scatter`: Vitalwerte in den Befund-Zeilen um eine Stufe verschieben (−1, 0, +1 für den ganzen Durchlauf). Nur drei
  Stufen, damit alle Fassungen vorab vertont werden können.
- `trend`: Werte, die mit der Zeit steigen (SpO2 unter Sauerstoff): `trend: {since: sauerstoff, from: 90, to: 94, every: 30}`
  an einer Variante, im Text `{wert}`.

Seed 0 heißt: kein Zufall (Tests, Musterlösungen) – immer die erste Option, Stufe 0.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable, Iterator

STEPS = (-1, 0, 1)


def _h(seed: int, key: str) -> int:
    return int(hashlib.sha256(f"{seed}:{key}".encode()).hexdigest(), 16)


def choose(seed: int, key: str, options: list[Any]) -> Any:
    return options[0] if not seed else options[_h(seed, key) % len(options)]


def team(seed: int) -> dict[str, str]:
    """Wer mitkommt: {"Kollege": "Sarah", "Helfer": "Robyn"} – Seed 0: jeweils die erste Person (Lukas, Tim)."""
    from .content import team_pool
    return {role: choose(seed, f"team.{role}", [m.name for m in pool]) for role, pool in team_pool().items()}


def step(seed: int) -> int:
    return 0 if not seed else STEPS[_h(seed, "vitals") % 3]


def _shift(delta: int, lo: int = 0, hi: int = 999) -> Callable[[re.Match], str]:
    def sub(m: re.Match) -> str:
        return m.group(1) + str(max(lo, min(hi, int(m.group(2)) + delta)))
    return sub


# (Muster, Schritt je Stufe, Grenzen) – Gruppe 1 bleibt, Gruppe 2 ist der Wert
_RULES: list[tuple[re.Pattern, int, int, int]] = [
    (re.compile(r"(\bPuls\b(?:[^.\d]|ca\.){0,60}?)(\d{2,3})\b"), 6, 30, 220),
    (re.compile(r"(\bRR(?: rechts| links)? )(\d{2,3})(?=/)"), 8, 40, 260),
    (re.compile(r"(\bRR(?: rechts| links)? \d{2,3}/)(\d{2,3})\b"), 5, 20, 160),
    (re.compile(r"(, links )(\d{2,3})(?=/)"), 8, 40, 260),              # „RR rechts 175/100, links 130/80“
    (re.compile(r"(, links \d{2,3}/)(\d{2,3})\b"), 5, 20, 160),
    (re.compile(r"(\bSpO2 )(\d{2,3})(?= ?%)"), 1, 50, 100),
    (re.compile(r"(\bAtemfrequenz )(\d{1,2})\b"), 2, 4, 60),
    (re.compile(r"(\bca\. )(\d{1,2})(?=/min)"), 2, 4, 60),
    (re.compile(r"(\bBZ )(\d{2,3})\b"), 8, 20, 600),
]


def scatter(text: str, s: int) -> str:
    """Vitalwerte einer Befund-Zeile um Stufe `s` verschieben (−1, 0, +1)."""
    if not s:
        return text
    for rx, delta, lo, hi in _RULES:
        text = rx.sub(_shift(delta * s, lo, hi), text)
    return text


def trend_value(trend: dict[str, Any], first_t: dict[str, float], t: float) -> int:
    start = first_t.get(trend["since"], t)
    a, b, every = int(trend["from"]), int(trend["to"]), float(trend.get("every", 30))
    n = int(max(0.0, t - start) // every)
    return min(b, a + n) if b >= a else max(b, a - n)


def trend_values(trend: dict[str, Any]) -> range:
    a, b = int(trend["from"]), int(trend["to"])
    return range(min(a, b), max(a, b) + 1)


def all_fassungen(text: str) -> Iterator[str]:
    """Alle Fassungen einer Befund-Zeile, die vorkommen können (für das Vorab-Vertonen)."""
    seen = set()
    for s in STEPS:
        v = scatter(text, s)
        if v not in seen:
            seen.add(v)
            yield v
