"""Sprachausgabe (backend/speech.py): Sprechfassung, Stimmenzuordnung und dass jeder gesprochene Satz vertont wird."""
import re
from pathlib import Path

import pytest

from backend import content, engine, solutions, speech, variation
from backend.classifier import IntentClassifier
from backend.content import Line

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("raw, said", [
    ("Puls 104, RR 140/85, SpO2 96 %.", "Puls 104, Blutdruck 140 zu 85, Sättigung 96 Prozent."),
    ("Wach, GCS 15, BZ 118 mg/dl.", "Wach, Glasgow 15, Blutzucker 118."),
    ("AF 30/min, Temperatur 35,9 °C.", "Atemfrequenz 30 pro Minute, Temperatur 35 Komma 9 Grad."),
    ("Der AED ist dran, ca. 2 Minuten.", "Der Defi ist dran, circa 2 Minuten."),
    ("Markus? MARKUS!", "Markus? Markus!"),
    ("Wir sind auf dem DOM.", "Wir sind auf dem Dom."),
    ("seit 10:42 Uhr", "seit 10 Uhr 42"),
    ("Um 10:42, ich hab", "Um 10 Uhr 42, ich hab"),
    ("Markus … wir sind im Wald …", "Markus... wir sind im Wald..."),
])
def test_sprechfassung_qwen(raw, said):
    assert speech.for_engine(raw, "qwen") == said


def test_piper_spells_callsign_and_abbreviations():
    said = speech.for_engine("EVT1 von RotkreuzHamburg, verstanden, RTW und NEF kommen.", "piper")
    assert said == "E Fau Te 1 von Rotkreuz Hamburg, verstanden, Er Te We und Neff kommen."
    assert speech.for_engine("Hier RotkreuzDOM.", "piper") == "Hier Rotkreuz Dom."
    assert speech.for_engine("Streife 3 von Leitstelle Pauli", "piper") == "Streife 3 von Leitstelle Pauli"


def test_spoken_narrates_actions_and_drops_stage_directions():
    assert speech.spoken(Line("Kollege", "(übernimmt die HWS)")) == ("Befund", "Lukas übernimmt die HWS")
    assert speech.spoken(Line("Befund", "(keine Reaktion)")) == ("Befund", "keine Reaktion")
    assert speech.spoken(Line("Umstehende", "(aufgelöst) Er ist umgefallen!")) == ("Umstehende", "Er ist umgefallen!")
    assert speech.spoken(Line("Befund", "Du triffst ein (Funkrufname EVT1). Los.")) == ("Befund", "Du triffst ein. Los.")


def test_narration_uses_the_name_of_this_run():
    assert speech.spoken(Line("Kollege", "(übernimmt die HWS)"), {"Kollege": "Noa"}) == ("Befund", "Noa übernimmt die HWS")
    assert speech.spoken(Line("Helfer", "(läuft zum Wagen)"), {"Helfer": "Robyn"}) == ("Befund", "Robyn läuft zum Wagen")


def test_every_team_member_has_an_own_voice():
    keys = {speech.voice(None, role, {role: m.name}).key for role, pool in content.team_pool().items() for m in pool}
    assert len(keys) == 6
    # Lukas behält seinen Stimmschlüssel – die vorhandenen Clips bleiben gültig
    lukas = content.team_pool()["Kollege"][0]
    assert speech.voice(None, "Kollege").key == f"kollege-{speech._h(lukas.design)}"


def test_intro_matches_frontend():
    """public/app.js baut die Einleitung aus den Namen des Durchlaufs – genauso wie speech.intro (fürs Vertonen)."""
    app = (ROOT / "public" / "app.js").read_text(encoding="utf-8")
    assert "`${crew.Kollege} und ${crew.Helfer} (Ersthelfer*in)`" in app and "`Du triffst mit ${team} ein. " in app
    assert speech.intro({"Kollege": "Sarah", "Helfer": "Robyn"}, True, "full") == \
        "Du triffst mit Sarah und Robyn (Ersthelfer*in) ein. Beginne mit der 1. Minute, danach geht der Einsatz weiter."


def test_voices():
    assert speech.voice(None, "Leitstelle").engine == "piper"
    assert speech.voice(None, "Kollege").engine == "qwen"
    assert speech.voice("basis-sturz", "Patient").scenario == "basis-sturz"
    assert speech.voice(None, "Patient") is None  # Patient braucht einen Fall


def test_clip_ids_are_stable_and_distinct():
    a = speech.clip("basis-sturz", Line("Patient", "Achtundsechzig."))
    b = speech.clip("basis-sturz", Line("Patient", "Achtundsechzig."))
    c = speech.clip("x-kettensaege", Line("Patient", "Achtundsechzig."))
    assert a == b and a.id != c.id and re.fullmatch(r"[0-9a-f]{20}", a.id)


def test_ui_lines_still_in_frontend():
    """Intro und Ergebnis liest das Frontend selbst vor – die vertonten Fassungen müssen zu public/app.js passen."""
    app = (ROOT / "public" / "app.js").read_text(encoding="utf-8")
    assert "Übe die 1. Minute nach SANmemo bis zum Funkspruch." in app
    assert "Beginne mit der 1. Minute, danach geht der Einsatz weiter." in app
    assert '"Algorithmus " + result.verdict + "."' in app


@pytest.fixture(scope="module")
def all_clip_ids():
    return {c.id for c in speech.collect()}


@pytest.mark.parametrize("sid", sorted(content.scenarios()))
def test_every_line_of_the_solutions_is_rendered(sid, all_clip_ids):
    """Was beim Durchspielen gesagt wird, muss in der Vertonungsliste stehen (sonst fiele es auf die Browserstimme)."""
    clf = IntentClassifier(use_embeddings=False)
    missing = []
    for mode in ("full", "minute"):
        run, _ = solutions.play(sid, clf, mode)
        for turn in run.turns:
            for line in turn.lines:
                c = speech.clip(sid, line)
                if c and c.id not in all_clip_ids:
                    missing.append(f"{line.who}: {line.text}")
    assert not missing, "nicht in speech.collect():\n" + "\n".join(sorted(set(missing)))


@pytest.mark.parametrize("sid", ["k-motorrad", "basis-sturz", "bw-reanimation"])
@pytest.mark.parametrize("kollege, helfer", [("Sarah", "Fiona"), ("Noa", "Robyn")])
def test_every_line_is_rendered_for_other_teams(sid, kollege, helfer, all_clip_ids):
    """Mit gewürfeltem Team: andere Stimme, andere Namen im Text – auch das muss vertont sein."""
    seed = next(s for s in range(1, 5000) if variation.team(s) == {"Kollege": kollege, "Helfer": helfer})
    clf = IntentClassifier(use_embeddings=False)
    run, _ = solutions.play(sid, clf, "full", seed=seed)
    assert run.team == {"Kollege": kollege, "Helfer": helfer}
    missing = []
    for turn in run.turns:
        for line in turn.lines:
            assert "{kollege}" not in line.text and "{helfer}" not in line.text
            c = speech.clip(sid, line, run.team)
            if c and c.id not in all_clip_ids:
                missing.append(f"{line.who}: {line.text}")
    assert not missing, "nicht in speech.collect():\n" + "\n".join(sorted(set(missing)))


def test_no_fixed_team_names_in_spoken_lines():
    """Wer mitkommt, wird gewürfelt: Namen in Texten nur als {kollege}/{helfer} (content/README.md)."""
    names = [m.name for pool in content.team_pool().values() for m in pool]
    rx = re.compile(r"\b(" + "|".join(names) + r")\b")
    lines = list(speech._walk([content.smalltalk(), content.intents(), content.algorithm(), *content.scenarios().values()]))
    lines += list(speech._engine_literals())
    assert not [f"{l.who}: {l.text}" for l in lines if rx.search(l.text)]


@pytest.mark.parametrize("callsign", content.CALLSIGNS)
def test_every_leitstelle_line_is_rendered(callsign, all_clip_ids):
    """Jeder Rufname aus der Auswahl, jede Leitstelle: Anruf, Funkdisziplin und Nachforderungen sind vorab vertont."""
    clf = IntentClassifier(use_embeddings=False)
    missing = []
    for sid in ("basis-sturz", "dom-krampf", "mil-alkohol"):
        s = content.scenarios()[sid]
        run = engine.replay(s, "minute", engine.Settings(callsign=callsign), [
            {"t": 5, "text": f"{s.leitstelle} von {callsign} kommen"},
            {"t": 10, "text": "männlicher Patient, 60 Jahre, wir brauchen RTW, NEF, Polizei und noch eine Streife"},
        ], clf)
        lines = [l for t in run.turns for l in t.lines if l.who == "Leitstelle"]
        lines += [Line("Leitstelle", engine.FUNK_DISCIPLINE.text.replace("{callsign}", callsign)
                       .replace("{dispatcher}", s.leitstelle))]
        assert len(lines) == 3
        missing += [l.text for l in lines if speech.clip(sid, l).id not in all_clip_ids]
    assert not missing, missing


def test_all_collected_clips_are_on_disk():
    """Der Server erzeugt keine Sprache mehr: Was gesprochen wird, muss als Datei da sein."""
    missing = [f"{c.voice.role}: {c.text}" for c in speech.collect() if c.id not in speech.available()]
    assert not missing, f"{len(missing)} Clips fehlen (make audio-piper / tools/tts/render.py):\n" + "\n".join(missing[:20])


def test_callsign_choice_matches_backend():
    """Die Auswahl im Einstellungsdialog ist genau content.CALLSIGNS."""
    html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    select = re.search(r'<select id="callsign">(.*?)</select>', html, re.S)[1]
    assert tuple(re.findall(r"<option>([^<]+)</option>", select)) == content.CALLSIGNS
