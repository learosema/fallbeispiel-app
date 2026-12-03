"""Lädt Intents, Algorithmus-Checklisten und Fallbeispiele aus content/ (YAML) und prüft sie."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

CONTENT_DIR = Path(__file__).resolve().parent.parent / "content"
SPEAKERS = ("Patient", "Kollege", "Helfer", "Umstehende", "Befund", "Leitstelle", "AED", "Rettungsdienst")
# Funk (Lea, 03.12.2026): feste Auswahl, damit alle Sätze der Leitstelle vorab vertont werden können.
# Rufname wählt man in den Einstellungen (EVT ist Standard in Altona und Mitte, Streife gibt es auch noch);
# die Leitstelle hängt vom Fall ab (`leitstelle:` im Fall): DOM → RotkreuzDOM, Millerntor → Leitstelle Pauli.
CALLSIGNS = tuple(f"{prefix}{n}" for prefix in ("EVT", "Streife ") for n in range(1, 10))
LEITSTELLEN = ("RotkreuzHamburg", "RotkreuzDOM", "Leitstelle Pauli")


@dataclass(frozen=True)
class Line:
    who: str
    text: str


@dataclass
class Variant:
    say: list[Line]
    when: dict[str, Any] = field(default_factory=dict)
    set: dict[str, Any] = field(default_factory=dict)
    refused: bool = False   # Maßnahme wird abgelehnt/nicht ausgeführt („Er atmet doch normal“) – zählt nicht als erledigt
    mistake: str = ""       # gefährlicher Versuch (vom Kollegen gestoppt): steht in der Auswertung unter „Verbessern“
    trend: dict[str, Any] = field(default_factory=dict)  # {since, from, to, every}: `{wert}` im Text steigt/fällt mit der Zeit


@dataclass
class Intent:
    id: str
    label: str
    patterns: list[str]
    examples: list[str]
    default: list[Variant]
    implies: list[str]
    overrides: list[str]
    exclusive: bool = False
    fallback: list[str] = field(default_factory=list)       # hat der Fall keine Antwort, die dieser Intents nehmen
    unconscious: list[Variant] = field(default_factory=list)  # Antwort, wenn die Person bewusstlos ist
    hands: bool = False   # Handgriff: braucht freie Hände (wer die HWS hält oder drückt, kann ihn nicht ausführen)
    self_say: list[Variant] = field(default_factory=list)  # Antwort, wenn du es selbst machst und ohne die Erzählung des Kollegen nichts bleibt
    not_indicated: list[Variant] = field(default_factory=list)  # Ablehnung, wenn keine HLW-Indikation besteht – vor allen Fallantworten   # wird er erkannt, entfallen alle anderen Intents der Äußerung


@dataclass
class Event:
    at: float
    since: str | None
    when: dict[str, Any]
    variant: Variant
    repeat: float | None = None   # Sekunden: feuert danach immer wieder, solange `when` passt
    expect: dict[str, Any] | None = None  # Warnzeichen: erwartete Reaktion {any: [...], within: s, label} für die Auswertung
    request: list[str] = field(default_factory=list)  # ab diesem Ereignis zusätzlich nachzufordern (z. B. NEF nach Verschlechterung)


@dataclass
class Scenario:
    id: str
    meta: dict[str, Any]        # group, letter, title, teaser, dispatch – geht an den Browser
    conscious: bool
    trauma: bool
    bleeding: bool
    breathing: str              # "normal" | "abnormal" (nur bei Bewusstlosigkeit relevant)
    reaction: str               # "normal" | "abnormal" – Reaktion beim Ansprechen auffällig? Nur dann gehört sie in
                                # Teambesprechung und Funkspruch (Bewusstlose: immer auffällig)
    request_required: list[str]
    request_optional: list[str]
    state: dict[str, Any]
    responses: dict[str, list[Variant]]
    events: list[Event]
    key_actions: list[dict[str, Any]]
    skip: list[str]
    notes: str = ""            # Lösungshinweise der Autor:innen, nicht für den Browser
    # Funkspruch früh absetzen (Schlaganfall, Reanimation …): sobald einer dieser Intents erledigt ist, schlägt der Kollege
    # den Funk als Nächstes vor; ein früher Funk ist nicht „außer der Reihe“, und „… Ende“ beendet die 1. Minute nicht
    funk_early: list[str] = field(default_factory=list)
    silence: list[Variant] | None = None  # was bei langer Stille gesagt wird (None = Standard, [] = nichts); Varianten mit when
    alone: list[Variant] | None = None    # Hilferufe, wenn der Patient allein gelassen wird (None = Standard, [] = nichts)
    # Wie der Patient auf Smalltalk („Oh, das ist ja doof“) reagiert, wenn er nicht normal sprechen kann (Bolus, Atemnot …)
    patient_smalltalk: list[Variant] = field(default_factory=list)
    # Orientierung in Teilen (person, ort, zeit, situation): „Wie heißen Sie?“ beantwortet nur den Namen
    orientation: dict[str, list[Variant]] = field(default_factory=dict)
    leitstelle: str = LEITSTELLEN[0]  # wen man anfunkt (content.LEITSTELLEN)
    # Fallspezifische Antworten auf einzelne Smalltalk-Regeln (z. B. befinden: „Nein, es blutet immer noch!“), vor allem anderen
    smalltalk: dict[str, list[Variant]] = field(default_factory=dict)
    team: int = 2   # 3: eine dritte Person (Ersthilfe, Rolle „Helfer“) ist dabei
    random: dict[str, list[Any]] = field(default_factory=dict)
    request_if: list[dict[str, Any]] = field(default_factory=list)  # [{when: {begleitung: false}, required: [RTW]}]  # pro Durchlauf gewürfelte Flags, z. B. {begleitung: [true, false]}


def _lines(raw: Any, where: str) -> list[Line]:
    if isinstance(raw, dict):
        raw = [raw]
    out = []
    for item in raw or []:
        if not isinstance(item, dict) or len(item) != 1:
            raise ValueError(f"{where}: jede Zeile braucht genau einen Sprecher, z. B. 'Patient: …' – bekommen: {item!r}")
        (who, text), = item.items()
        if who not in SPEAKERS:
            raise ValueError(f"{where}: unbekannter Sprecher {who!r} (erlaubt: {', '.join(SPEAKERS)})")
        out.append(Line(who, str(text).strip()))
    return out


def _variants(raw: Any, where: str, refused: bool = False) -> list[Variant]:
    """Akzeptiert entweder eine Liste von Zeilen oder eine Liste von Varianten mit say/when/set/refused."""
    if raw is None:
        return []
    keys = ("say", "set", "when", "refused", "mistake", "trend")
    if isinstance(raw, dict) and any(k in raw for k in keys):
        raw = [raw]
    if isinstance(raw, list) and raw and isinstance(raw[0], dict) and any(k in raw[0] for k in keys):
        return [Variant(_lines(v.get("say"), where), dict(v.get("when") or {}), dict(v.get("set") or {}),
                        bool(v.get("refused", refused)), str(v.get("mistake") or ""), dict(v.get("trend") or {})) for v in raw]
    return [Variant(_lines(raw, where), refused=refused)]


@dataclass(frozen=True)
class Member:
    """Wer im Team mitkommt (voices.yaml `team:`): Rolle „Kollege“ (San) oder „Helfer“ (dritte Person, Ersthilfe)."""
    role: str
    name: str
    match: str    # Regex (kleingeschrieben): so darf der Name aus der Spracherkennung kommen
    design: str   # Stimme (Qwen VoiceDesign)


TEAM_ROLES = ("Kollege", "Helfer")
PLACEHOLDER = {"Kollege": "{kollege}", "Helfer": "{helfer}"}   # Namen in Fall-Texten: „{helfer} ist noch am Wagen.“


@cache
def team_pool() -> dict[str, tuple[Member, ...]]:
    """Alle, die mitkommen können, je Rolle; die erste Person ist die ohne Zufall (Seed 0: Tests, Musterlösungen)."""
    data = yaml.safe_load((CONTENT_DIR / "voices.yaml").read_text(encoding="utf-8")) or {}
    out = {}
    for role in TEAM_ROLES:
        raw = (data.get("team") or {}).get(role) or []
        if not raw:
            raise ValueError(f"voices.yaml: team.{role} braucht mindestens eine Person")
        members = []
        for d in raw:
            match = str(d.get("match") or re.escape(d["name"].lower()))
            re.compile(match)
            members.append(Member(role, str(d["name"]), match, str(d["design"]).strip()))
        out[role] = tuple(members)
    return out


def default_team() -> dict[str, str]:
    return {role: members[0].name for role, members in team_pool().items()}


def member(role: str, team: dict[str, str] | None = None) -> Member | None:
    pool = team_pool().get(role)
    if not pool:
        return None
    name = (team or {}).get(role)
    return next((m for m in pool if m.name == name), pool[0])


def display_name(who: str, team: dict[str, str] | None = None) -> str:
    """Wie ein Sprecher angezeigt und erzählt wird („Kollege“ → „Lukas“, „Sarah“ oder „Noa“, je nach Durchlauf)."""
    m = member(who, team)
    return m.name if m else who


def fill_team(text: str, team: dict[str, str] | None = None) -> str:
    """Platzhalter für die Namen im Text ersetzen („{helfer} ist noch am Wagen.“ → „Fiona ist noch am Wagen.“)."""
    for role, ph in PLACEHOLDER.items():
        if ph in text:
            text = text.replace(ph, display_name(role, team))
    return text


@cache
def intents() -> dict[str, Intent]:
    data = yaml.safe_load((CONTENT_DIR / "intents.yaml").read_text(encoding="utf-8"))
    out: dict[str, Intent] = {}
    for iid, d in data.items():
        for p in d.get("patterns", []):
            re.compile(p)  # Fehler früh melden
        out[iid] = Intent(
            id=iid,
            label=d["label"],
            patterns=list(d.get("patterns", [])),
            examples=list(d.get("examples", [])),
            default=_variants(d.get("default"), f"intents.{iid}.default"),
            implies=list(d.get("implies", [])),
            overrides=list(d.get("overrides", [])),
            exclusive=bool(d.get("exclusive", False)),
            fallback=list(d.get("fallback", [])),
            unconscious=_variants(d.get("unconscious"), f"intents.{iid}.unconscious"),
            not_indicated=_variants(d.get("not_indicated"), f"intents.{iid}.not_indicated", refused=True),
            hands=bool(d.get("hands", False)),
            self_say=_variants(d.get("self"), f"intents.{iid}.self"),
        )
    for i in out.values():
        for ref in i.implies + i.overrides + i.fallback:
            if ref not in out:
                raise ValueError(f"intents.{i.id}: unbekannter Intent {ref!r}")
    return out


@dataclass
class SmalltalkRule:
    id: str
    patterns: list[re.Pattern]
    say: list[Line]                # Varianten, reihum
    repeat: bool = False           # vorige Antworten wiederholen („Wie bitte?“)
    max_words: int | None = None   # für nicht verankerte Muster
    tip: bool = False              # Bitte um Hilfe: Tipp zum nächsten offenen Punkt der Checkliste
    unconscious: list[Line] = field(default_factory=list)  # statt `say`, wenn die Person bewusstlos ist
    measures: list[str] = field(default_factory=list)  # ist eine dieser Maßnahmen erfolgt, gilt `better` statt `say`
    better: list[Line] = field(default_factory=list)
    repeats: list[str] = field(default_factory=list)   # schon erledigte Intents, die erneut gestellt als diese Regel gelten


@dataclass
class Smalltalk:
    rules: list[SmalltalkRule]
    fallback: list[Line]
    silence: list[Variant] = field(default_factory=list)  # Standard: wacher Patient bei langer Stille
    alone: list[Variant] = field(default_factory=list)    # Standard: Hilferufe, wenn allein gelassen
    team_ack: list[Line] = field(default_factory=list)    # Kollege während der Teambesprechung
    team_agree: list[Line] = field(default_factory=list)  # Kollege auf „Siehst du das auch so?“


@cache
def smalltalk() -> Smalltalk:
    data = yaml.safe_load((CONTENT_DIR / "smalltalk.yaml").read_text(encoding="utf-8"))
    rules = []
    for rid, d in (data.get("rules") or {}).items():
        say = _lines(d.get("say"), f"smalltalk.{rid}.say")
        repeat = bool(d.get("repeat", False))
        if not say and not repeat:
            raise ValueError(f"smalltalk.{rid}: braucht say oder repeat")
        # wie im Classifier: Muster gelten für normalisierten Text (ß → ss), Groß/klein regelt re.I
        pats = [re.compile(p.replace("ß", "ss"), re.I) for p in d.get("patterns", [])]
        if not pats:
            raise ValueError(f"smalltalk.{rid}: keine patterns")
        unconscious = _lines(d.get("unconscious"), f"smalltalk.{rid}.unconscious")
        measures, repeats = list(d.get("measures") or []), list(d.get("repeats") or [])
        for ref in measures + repeats:
            if ref not in intents():
                raise ValueError(f"smalltalk.{rid}: unbekannter Intent {ref!r}")
        better = _lines(d.get("better"), f"smalltalk.{rid}.better")
        if bool(measures) != bool(better):
            raise ValueError(f"smalltalk.{rid}: measures und better gehören zusammen")
        rules.append(SmalltalkRule(rid, pats, say, repeat, d.get("max_words"), bool(d.get("tip", False)), unconscious,
                                   measures, better, repeats))
    fallback = _lines(data.get("fallback"), "smalltalk.fallback")
    if not fallback:
        raise ValueError("smalltalk.fallback: mindestens eine Rückfrage nötig")
    return Smalltalk(rules, fallback, _variants(data.get("silence"), "smalltalk.silence"), _variants(data.get("alone"), "smalltalk.alone"),
                     _lines(data.get("team_ack"), "smalltalk.team_ack"), _lines(data.get("team_agree"), "smalltalk.team_agree"))


@cache
def algorithm() -> dict[str, Any]:
    data = yaml.safe_load((CONTENT_DIR / "algorithm.yaml").read_text(encoding="utf-8"))
    known = intents()
    for section in ("minute_conscious", "minute_unconscious", "full"):
        for item in data[section]:
            for ref in _item_refs(item):
                if ref not in known:
                    raise ValueError(f"algorithm.{section}.{item['id']}: unbekannter Intent {ref!r}")
            if not str(item.get("tip") or "").strip():
                raise ValueError(f"algorithm.{section}.{item['id']}: tip fehlt (was der Kollege auf Nachfrage sagt)")
    return data


def _item_refs(item: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    for key in ("all", "any", "of"):
        for el in item.get(key) or []:
            refs.extend(el if isinstance(el, list) else [el])
    for alt in (item.get("override") or {}).values():  # z. B. bei Trauma andere Anforderungen
        refs += _item_refs(alt)
    return refs


EXPECT_WITHIN = 30.0  # Sekunden bis zur Reaktion auf ein Warnzeichen, wenn der Fall nichts anderes angibt


def _expect(e: dict[str, Any], when: dict[str, Any], known: dict[str, Intent], where: str) -> dict[str, Any] | None:
    """Erwartete Reaktion auf ein Ereignis. Ohne Angabe abgeleitet: Kommt das Ereignis, weil ein Intent fehlt
    (`when: {decke: false}`), ist genau dieser Intent die Reaktion. Ereignisse mit `since`/`repeat` (Abläufe wie
    der AED-Rhythmus) und `expect: false` werden nicht bewertet."""
    raw = e.get("expect")
    if raw is False:
        return None
    if raw is None:
        if e.get("since") or e.get("repeat"):
            return None
        derived = [k for k, v in when.items() if v is False and k in known]
        return {"any": derived, "within": EXPECT_WITHIN, "label": None} if derived else None
    if isinstance(raw, list):
        raw = {"any": raw}
    refs = list(raw.get("any") or [])
    if not refs:
        raise ValueError(f"{where}: any: [...] fehlt")
    for ref in refs:
        if ref not in known:
            raise ValueError(f"{where}: unbekannter Intent {ref!r}")
    return {"any": refs, "within": float(raw.get("within", EXPECT_WITHIN)), "label": raw.get("label")}


def _load_scenario(path: Path) -> Scenario:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    sid = d["id"]
    known = intents()
    responses = {}
    for iid, raw in (d.get("responses") or {}).items():
        if iid not in known:
            raise ValueError(f"{path.name}: Antwort für unbekannten Intent {iid!r}")
        responses[iid] = _variants(raw, f"{path.name}.responses.{iid}")
    events = []
    flags = set(d.get("state") or {}) | {"angefordert_" + r for r in ("rtw", "nef", "ktw", "polizei", "streife", "feuerwehr")}  # setzt der Funk
    for raw in list((d.get("responses") or {}).values()) + [d.get("events") or []]:
        for v in raw if isinstance(raw, list) else []:
            if isinstance(v, dict):
                flags |= set(v.get("set") or {})
    for n, e in enumerate(d.get("events") or []):
        if e.get("since") and e["since"] not in known and e["since"] not in flags:
            raise ValueError(f"{path.name}: events[{n}].since: weder Intent noch gesetztes Flag: {e['since']!r}")
        repeat = float(e["repeat"]) if e.get("repeat") else None
        if repeat is not None and repeat < 10:
            raise ValueError(f"{path.name}: events[{n}].repeat muss mindestens 10 Sekunden sein")
        when = dict(e.get("when") or {})
        events.append(Event(float(e["at"]), e.get("since"), when,
                            Variant(_lines(e.get("say"), f"{path.name}.events[{n}]"), {}, dict(e.get("set") or {})), repeat,
                            _expect(e, when, known, f"{path.name}: events[{n}].expect"),
                            [r.upper() for r in e.get("request") or []]))
    for ka in d.get("key_actions") or []:
        if ka.get("phase", "minute") not in ("minute", "full"):
            raise ValueError(f"{path.name}: key_actions {ka.get('label')!r}: phase muss minute oder full sein")
        if ka.get("after") and ka["after"] not in known and ka["after"] not in flags:
            raise ValueError(f"{path.name}: key_actions {ka.get('label')!r}: after: weder Intent noch Flag: {ka['after']!r}")
        for ref in _item_refs(ka) + list(ka.get("before", [])):
            if ref not in known:
                raise ValueError(f"{path.name}: key_actions {ka.get('label')!r}: unbekannter Intent {ref!r}")
    st_rules = {r.id for r in smalltalk().rules}
    st_over = {}
    for rid, raw in (d.get("smalltalk") or {}).items():
        if rid not in st_rules:
            raise ValueError(f"{path.name}: smalltalk: unbekannte Regel {rid!r} (siehe content/smalltalk.yaml)")
        st_over[rid] = _variants(raw, f"{path.name}.smalltalk.{rid}")
    funk_early = list(d.get("funk_early") or [])
    for ref in funk_early:
        if ref not in known:
            raise ValueError(f"{path.name}: funk_early: unbekannter Intent {ref!r}")
    req = d.get("request") or {}
    leitstelle = d.get("leitstelle", LEITSTELLEN[0])
    if leitstelle not in LEITSTELLEN:
        raise ValueError(f"{path.name}: leitstelle: {leitstelle!r} (erlaubt: {', '.join(LEITSTELLEN)})")
    return Scenario(
        id=sid,
        meta={k: d.get(k) for k in ("id", "group", "letter", "title", "teaser", "dispatch")}
             | {"group": d.get("group", "Grundlagen"), "team": int(d.get("team", 2)), "leitstelle": leitstelle},
        conscious=bool(d.get("conscious", True)),
        trauma=bool(d.get("trauma", False)),
        bleeding=bool(d.get("bleeding", False)),
        breathing=d.get("breathing", "normal"),
        reaction=d.get("reaction", "normal" if d.get("conscious", True) else "abnormal"),
        request_required=[r.upper() for r in req.get("required", ["RTW"])],
        request_optional=[r.upper() for r in req.get("optional", [])],
        state=dict(d.get("state") or {}),
        responses=responses,
        events=events,
        key_actions=list(d.get("key_actions") or []),
        skip=list(d.get("skip") or []),
        notes=str(d.get("debrief_notes") or "").strip(),
        funk_early=funk_early,
        team=int(d.get("team", 2)),
        random={k: list(v) for k, v in (d.get("random") or {}).items()},
        request_if=[{"when": dict(r.get("when") or {}), "required": [x.upper() for x in r.get("required") or []]}
                    for r in (req.get("if") or [])],
        silence=_optional_lines(d, "silence", path.name),
        alone=_optional_lines(d, "alone", path.name),
        patient_smalltalk=_optional_lines(d, "patient_smalltalk", path.name) or [],
        smalltalk=st_over,
        orientation=_orientation(d, path.name),
        leitstelle=leitstelle,
    )


ORIENTATION_PARTS = ("person", "ort", "zeit", "situation")


def _orientation(d: dict[str, Any], where: str) -> dict[str, list[Variant]]:
    raw = d.get("orientation") or {}
    unknown = set(raw) - set(ORIENTATION_PARTS)
    if unknown:
        raise ValueError(f"{where}: orientation: unbekannte Teile {sorted(unknown)} (erlaubt: {', '.join(ORIENTATION_PARTS)})")
    if raw and set(raw) != set(ORIENTATION_PARTS):
        raise ValueError(f"{where}: orientation braucht alle Teile: {', '.join(ORIENTATION_PARTS)}")
    return {k: _variants(v, f"{where}: orientation.{k}") for k, v in raw.items()}


def _optional_lines(d: dict[str, Any], key: str, where: str) -> list[Variant] | None:
    """Zeilen reihum, wahlweise als Varianten mit when (die erste passende gilt, ihre Zeilen reihum)."""
    if key not in d:
        return None
    return [] if d[key] is False else _variants(d[key], f"{where}.{key}")


@cache
def scenarios() -> dict[str, Scenario]:
    out: dict[str, Scenario] = {}
    for path in sorted((CONTENT_DIR / "scenarios").glob("*.yaml")):  # Reihenfolge = Dateiname
        s = _load_scenario(path)
        if s.id in out:
            raise ValueError(f"{path.name}: doppelte id {s.id!r}")
        out[s.id] = s
    return out
