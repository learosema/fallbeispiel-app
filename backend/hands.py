"""Wer macht's – und wer hat gerade die Hände voll?

Die Formulierung entscheidet, wer eine Maßnahme ausführt: „ich …“ → du selbst; „Kollege, …“, „du …“, „kannst du …“
oder ein Imperativ („hol …“, „leg …“) → der Kollege. Steht im Teilsatz nichts dazu, gilt, wer davor genannt wurde
(„Kollege, Decke und Blutdruck bitte“). Ganz ohne Angabe macht es wie bisher der Kollege – außer er ist gebunden.

Gebunden ist, wer manuell die HWS hält (bis zur Übergabe an den Rettungsdienst; Ablösen geht: „ich übernehme den
Kopf“), bei der HLW, wer drückt (Rollentausch beim Helferwechsel, Flag `kollege_drueckt`), und wer eine Rettungsdecke
als Sichtschutz hochhält („Können Sie …?“ – Umstehende übernehmen, eure Hände bleiben frei). Wer gebunden ist,
macht keine Handgriffe (Intents mit `hands: true`): Der Kollege sagt dann „Geht nicht, ich bin gerade am Kopf.“ bzw.
„Du hältst gerade den Kopf.“, und die Maßnahme zählt nicht als erledigt.
"""
from __future__ import annotations

import re
from typing import Any

from .content import Intent, Line, Variant, team_pool

# Kollegin/Kollege und die dritte Person haben Namen (voices.yaml `team:`, pro Durchlauf gewürfelt) – „Sarah, hol die
# Decke“ ist wie „Kollege, hol die Decke“. Erkannt werden alle Namen der Rolle, auch wenn heute jemand anderes dabei ist.
_NAME = "|".join(m.match for m in team_pool()["Kollege"])
_THIRD_NAME = "|".join(m.match for m in team_pool()["Helfer"])

ME, COLLEAGUE, BYSTANDERS, THIRD = "ich", "kollege", "umstehende", "helfer"
# Die dritte Person (Ersthilfe) ist nur in Fällen mit `team: 3` dabei; angesprochen wird sie mit Namen („Fiona, hol …“)
_THIRD = re.compile(r"^\W*((hey|hallo|bitte|und) )*(" + _THIRD_NAME + r")\b")
KOPF = "kopf"  # Zustand: wer hält die HWS (ME / COLLEAGUE / False)
SHIELD = "sichtschutz"  # Zustand: wer hält den Sichtschutz (ME / COLLEAGUE / BYSTANDERS / False)

# Teilsätze: Satzzeichen und Bindewörter („ich halte den Kopf und du holst die Decke“)
_SPLIT = re.compile(r"[.,;:!?\n]+|\s(?:und|dann|danach|außerdem|ausserdem|anschliessend|anschließend|sowie|während)\s")
_VOCATIVE = re.compile(r"^\W*((hey|hallo|du|lieber|liebe|bitte) )*(kollege|kollegin|partner|partnerin|" + _NAME + r")\W*$")
# „gib mir den Verband“: Der Kollege reicht an, angelegt wird er von dir
_HAND_ME = re.compile(r"\b(gib|reich|reiche|gebt|reicht) (\w+ ){0,1}mir\b|\blass mich\b")
_COLLEAGUE = re.compile(r"\b(kollege|kollegin|" + _NAME + r"|du|kannst|könntest|koenntest|würdest|wuerdest|magst|übernimmst)\b")
# Imperativ am Anfang des Teilsatzes, nur die kurze Form („hol“, „leg“, „miss“) – „lege …“ / „hole …“ ist oft
# die 1. Person ohne „ich“ („Lege jetzt den Verband an“) und bleibt deshalb offen
_IMPERATIVE = re.compile(
    r"^((bitte|mal|jetzt|schnell|kurz|noch|eben) )*"
    r"(hol|leg|gib|miss|mach|nimm|halt|übernimm|kontrollier|check|verbind|schreib|notier|häng|kleb|zieh|bring|drück"
    r"|besorg|pack|deck|fühl|prüf|zähl|schau|guck|kümmer|stabilisier|fixier|lager|dreh|setz|schneid|kühl|saug|reich"
    r"|tast|hilf|richt|stell|schalt|lies|wickel|press|knie)\b(?! (wir|ich)\b)")
_ME = re.compile(r"\b(ich|mach ich|nehm ich)\b")
# „Sollen wir ihm Zucker geben?“, „Wir legen ihn flach“: gemeinsam bzw. Rückfrage – offen, wer es macht
_WE = re.compile(r"\b(wir|uns)\b")
_OPEN = "offen"
# Sichtschutz: „Können Sie … hochhalten?“ richtet sich an Umstehende – dann bleiben eure Hände frei
_BYSTANDER = re.compile(r"\b(sie|ihnen|jemand|umstehende\w*|ordner|freund\w*|freundin\w*|angehörige\w*|familie|frau|mann"
                        r"|ehefrau|ehemann|partner\w*|tochter|sohn|mutter|vater|eltern|oma|opa|kumpel|begleitung|kinder)\b")
# Anrede mit Namen vorn („Lea, kannst du …“) – gemeint ist jemand vor Ort, nicht der Kollege
_NAMED = re.compile(r"^(?!(okay|ok|so|gut|also|hey|hallo|bitte|jetzt|achtung|du|und|ja|nein|moment|kollege|kollegin|" + _NAME + "|" + _THIRD_NAME + r")\b)[a-zäöüß]+,")
_EXPLICIT_COLLEAGUE = re.compile(r"\b(kollege|kollegin|" + _NAME + r")\b")
# Richtung beim Helferwechsel – nur eindeutige Wendungen, sonst wird getauscht („Wechsel!“)
_SWAP_TO_COLLEAGUE = re.compile(r"\bdu (drückst|übernimmst|bist dran)|\bübernimm\b|\bdrück du\b")
_SWAP_TO_ME = re.compile(r"\bich (drücke|drück|übernehme|bin dran)\b")


def actors(text: str) -> list[tuple[int, int, str | None]]:
    """Teilsätze der (normalisierten) Äußerung mit dem, der dort handelt: (Anfang, Ende, ME/COLLEAGUE/None)."""
    spans, last = [], 0
    for m in _SPLIT.finditer(text):
        spans.append((last, m.start()))
        last = m.end()
    spans.append((last, len(text)))
    out: list[tuple[int, int, str | None]] = []
    carry: str | None = None   # zuletzt ausdrücklich Genannter gilt weiter
    addressed: str | None = None  # „Tim, hol …“: die Anrede gilt für „du“/Imperativ der folgenden Teilsätze
    for a, b in spans:
        seg = text[a:b].strip()
        if not seg:
            continue
        if _THIRD.match(seg):
            who: str | None = THIRD
            addressed = THIRD
        elif addressed == THIRD and not _EXPLICIT_COLLEAGUE.search(seg) and (_COLLEAGUE.search(seg) or _IMPERATIVE.match(seg)):
            who = THIRD
        elif _VOCATIVE.match(seg):
            who = COLLEAGUE
        elif _HAND_ME.search(seg):
            who = ME
        elif _COLLEAGUE.search(seg) or _IMPERATIVE.match(seg):
            who = COLLEAGUE
        elif _ME.search(seg):
            who = ME
        elif _WE.search(seg):
            who = _OPEN
        else:
            who = None
        if who:
            carry = who
        out.append((a, b, who or carry))
    # Teilsätze vor dem ersten Genannten gehören zu ihm („Spüren Sie, wo ich Sie berühre?“)
    first = next((w for _, _, w in out if w), None)
    out = [(a, b, w or first) for a, b, w in out]
    return [(a, b, None if w == _OPEN else w) for a, b, w in out]


def actor_at(spans: list[tuple[int, int, str | None]], pos: int) -> str | None:
    for _, b, who in spans:
        if pos < b:
            return who
    return spans[-1][2] if spans else None


def drueckt(state: dict[str, Any]) -> str:
    """Wer drückt bei der HLW (Flag `kollege_drueckt`, getauscht beim Helferwechsel)?"""
    return COLLEAGUE if state.get("kollege_drueckt") else ME


def bound(state: dict[str, Any], who: str) -> str | None:
    """Woran ist `who` gerade gebunden? KOPF (HWS halten), "hlw" (drückt), SHIELD (Sichtschutz) oder None."""
    if state.get("uebergeben") or state.get("verstorben"):
        return None
    if who == THIRD and state.get("helfer_weg"):
        return "weg"
    if state.get(KOPF) == who:
        return KOPF
    if state.get("hlw") and drueckt(state) == who:
        return "hlw"
    if state.get(SHIELD) == who:
        return SHIELD
    return None


BUSY_COLLEAGUE = {KOPF: Line("Kollege", "Geht nicht, ich bin gerade am Kopf."),
                  "hlw": Line("Kollege", "Geht nicht, ich drücke gerade."),
                  SHIELD: Line("Kollege", "Geht nicht, ich halte gerade den Sichtschutz.")}
BUSY_ME = {KOPF: Line("Kollege", "Du hältst gerade den Kopf."),
           "hlw": Line("Kollege", "Du drückst gerade."),
           SHIELD: Line("Kollege", "Du hältst gerade den Sichtschutz.")}
BUSY_THIRD = {KOPF: Line("Helfer", "Ich halte doch gerade den Kopf."),
              "weg": Line("Kollege", "{helfer} ist noch am Wagen."),
              SHIELD: Line("Helfer", "Ich halte gerade den Sichtschutz."),
              "fehlt": Line("Kollege", "Heute sind wir nur zu zweit.")}
SHIELD_UP = {COLLEAGUE: Line("Kollege", "(hält die Rettungsdecke als Sichtschutz hoch)"),
             ME: Line("Befund", "(Du hältst die Rettungsdecke als Sichtschutz hoch.)")}
SHIELD_ALREADY = {COLLEAGUE: Line("Kollege", "Ich halte den Sichtschutz schon."),
                  ME: Line("Kollege", "Du hältst den Sichtschutz doch schon.")}
SHIELD_HANDED = Line("Befund", "(Die Umstehenden übernehmen den Sichtschutz, eure Hände sind frei.)")
ALREADY = {COLLEAGUE: Line("Kollege", "Ich halte den Kopf schon."),
           ME: Line("Kollege", "Du hältst den Kopf doch schon."),
           THIRD: Line("Helfer", "Ich halte den Kopf doch schon.")}
SWAP_NOOP = {COLLEAGUE: Line("Kollege", "Ich drücke doch schon."), ME: Line("Kollege", "Du drückst doch schon.")}
TAKE_OVER = {ME: Line("Befund", "(Du übernimmst den Kopf, {kollege} hat die Hände frei.)"),
             COLLEAGUE: Line("Kollege", "(übernimmt den Kopf, du hast die Hände frei)"),
             THIRD: Line("Helfer", "(übernimmt den Kopf)")}


def shield_actor(text: str) -> str | None:
    """Wer hält den Sichtschutz? (normalisierter Text) – du, der Kollege, Umstehende oder offen (None)."""
    # auch Angehörige können die Decke halten („Ihre Tochter …“, „Lea, kannst du …“)
    if _EXPLICIT_COLLEAGUE.search(text):
        return COLLEAGUE
    if _BYSTANDER.search(text) or _NAMED.match(text):
        return BYSTANDERS
    if _COLLEAGUE.search(text):
        return COLLEAGUE
    if _ME.search(text):
        return ME
    return None


def swap_target(text: str) -> str | None:
    """Wer drückt nach dem Helferwechsel? (normalisierter Text; None = einfach tauschen)"""
    if _SWAP_TO_COLLEAGUE.search(text):
        return COLLEAGUE
    if _SWAP_TO_ME.search(text):
        return ME
    return None


def assign(iid: str, actor: str | None, state: dict[str, Any], team: int = 2) -> tuple[str, Line | None]:
    """Wer führt den Handgriff aus? (wer, Ablehnung oder None) – bei einer Ablehnung zählt die Maßnahme nicht."""
    if actor == THIRD:
        # die dritte Person macht nur, was man ihr ausdrücklich sagt – drücken und Helferwechsel bleiben bei euch beiden
        if team < 3:
            return THIRD, BUSY_THIRD["fehlt"]
        bt = bound(state, THIRD)
        if bt and not (iid == "hws_manuell" and bt == KOPF):
            return THIRD, BUSY_THIRD[bt]
        if iid not in ("hlw", "helferwechsel"):
            return THIRD, None
        actor = None
    bk, bu = bound(state, COLLEAGUE), bound(state, ME)
    if iid == "hws_manuell":
        holder = state.get(KOPF) or None
        who = actor or holder or (ME if bk else COLLEAGUE)
        if who == COLLEAGUE and bk == "hlw":
            return who, BUSY_COLLEAGUE["hlw"]
        if who == ME and bu == "hlw":
            return who, BUSY_ME["hlw"]
        return who, None
    if iid == "hlw":
        if state.get("hlw"):  # läuft schon: „weiter drücken“ – oder „ich übernehme die Herzdruckmassage“ (Wechsel)
            if state.get("wechsel_faellig"):
                return actor or ME, None   # der Kollege hat „Wechsel – du drückst!“ gerufen: wer jetzt zählt, bist du
            return actor or drueckt(state), None
        return actor or ME, None  # wer anfängt zu drücken, lässt dafür auch den Kopf los
    if iid == "abschirmen":
        # Sichtschutz: Wer die Decke hochhält, ist gebunden – Umstehende können das übernehmen
        holder = state.get(SHIELD) or None
        if actor is None:
            actor = holder or (COLLEAGUE if not bk else ME if not bu else BYSTANDERS)
        if actor == COLLEAGUE and bk and bk != SHIELD:
            return actor, BUSY_COLLEAGUE[bk]
        if actor == ME and bu and bu != SHIELD:
            return actor, BUSY_ME[bu]
        return actor, None
    if iid == "helferwechsel":
        # „Wechsel!“ tauscht; „ich übernehme“ / „du drückst“ geben die Richtung vor (actor = swap_target)
        target = actor or (ME if drueckt(state) == COLLEAGUE else COLLEAGUE)
        if target == drueckt(state):
            return target, SWAP_NOOP[target]
        return target, None
    who = actor or (ME if bk and not bu else COLLEAGUE)
    if who == COLLEAGUE and bk:
        return who, BUSY_COLLEAGUE[bk]
    if who == ME and bu:
        return who, BUSY_ME[bu]
    return who, None


def before(iid: str, who: str, state: dict[str, Any]) -> list[Line] | None:
    """Zustand vor der Antwort setzen (der Fall kann ihn per `set` noch ändern, z. B. `kopf: false` beim Krampf).
    Liefert Zeilen, die statt der Antwort des Falls kommen (Kopf schon gehalten, Ablösen), sonst None."""
    if iid == "hws_manuell":
        holder = state.get(KOPF) or None
        state[KOPF] = who
        if holder == who:
            return [ALREADY[who]]
        if holder:
            return [TAKE_OVER[who]]
    elif iid == "abschirmen":
        holder = state.get(SHIELD) or None
        state[SHIELD] = who
        if holder == who and who in SHIELD_ALREADY:
            return [SHIELD_ALREADY[who]]
        if who in SHIELD_UP:
            return [SHIELD_UP[who]]
        if holder:
            return [SHIELD_HANDED]
        return None   # Umstehende: Antwort des Falls („Lea und zwei Fremde halten …“)
    elif iid == "hlw":
        if not state.get("hlw"):
            state[KOPF] = False  # HLW geht vor: wer den Kopf hält, lässt los und drückt bzw. beatmet
        state["kollege_drueckt"] = who == COLLEAGUE
    return None


def is_narration(line: Line) -> bool:
    """„Kollege: (legt die Decke um)“ – erzählt, was der Kollege tut."""
    t = line.text.strip()
    return line.who == "Kollege" and t.startswith("(") and t.endswith(")")


def by_third(v: Variant, it: Intent, state: dict[str, Any]) -> Variant:
    """Die dritte Person macht es: die Erzählung des Kollegen wird ihre Erzählung; ohne Erzählung die `self`-Antwort,
    auf sie umgeschrieben („Du legst …“ → „{helfer} legt …“ geht grammatisch nicht immer auf, daher nur der Name)."""
    say = [Line("Helfer", l.text) if is_narration(l) else l for l in v.say]
    if not any(l.who == "Helfer" for l in say) and it.self_say and not v.refused:
        from .engine import pick  # Zirkelimport vermeiden
        alt = pick(it.self_say, state)
        own_say = list(alt.say) if alt else []
        say = [Line("Befund", l.text.replace("Du ", "{helfer} ").replace("du ", "{helfer} ")) for l in own_say] + \
              [l for l in say if not is_narration(l)]
    return Variant(say, v.when, v.set, v.refused, v.mistake, v.trend)


def own(v: Variant, it: Intent, state: dict[str, Any]) -> Variant:
    """Du machst es selbst: ohne die Erzählung des Kollegen; bleibt nichts übrig, die `self`-Antwort des Intents."""
    say = [l for l in v.say if not is_narration(l)]
    if not say and it.self_say:
        from .engine import pick  # Zirkelimport vermeiden
        alt = pick(it.self_say, state)
        say = list(alt.say) if alt else []
    return Variant(say, v.when, v.set, v.refused, v.mistake, v.trend)
