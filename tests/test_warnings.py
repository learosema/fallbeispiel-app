"""Reaktion auf Warnzeichen (Ereignisse mit erwarteter Maßnahme) und „Worauf es ankommt“ in der Auswertung."""
import pytest

from backend import content, engine, evaluate
from backend.classifier import IntentClassifier

FUNK = ["rotkreuzhamburg von evt1 kommen",
        "patient männlich ende sechzig verdacht auf hws verletzung wir brauchen einen rtw kommen",
        "evt1 ende"]


@pytest.fixture(scope="module")
def clf():
    return IntentClassifier(use_embeddings=False)


def run_at(clf, sid, timed, mode="minute"):
    """timed: [(Sekunde, Text)]; Text None = Takt ohne Äußerung."""
    log = [{"t": t, "text": "", "tick": True} if text is None else {"t": t, "text": text} for t, text in timed]
    return engine.replay(content.scenarios()[sid], mode, engine.Settings(), log, clf)


def warnings(run):
    sec = next((s for s in evaluate.evaluate(run)["sections"] if s["title"] == "WARNZEICHEN"), None)
    return sec["items"] if sec else []


def cold(run):
    return next(w for w in warnings(run) if "kalt" in w["label"])


def test_no_reaction_to_warning_sign(clf):
    run = run_at(clf, "basis-sturz", [(10, "hallo"), (80, "puls"), (160, "rekap"), (200, "hautfarbe")])
    w = cold(run)
    assert w["status"] == evaluate.MISSING
    assert "keine Reaktion" in w["note"]
    assert "Er zittert deutlich" in w["note"]  # die Eskalation steht als Verlauf dabei, nicht als eigener Punkt
    assert sum("kalt" in x["label"] or "zittert" in x["label"] for x in warnings(run)) == 1


def test_timely_reaction(clf):
    run = run_at(clf, "basis-sturz", [(10, "hallo"), (80, "puls"), (95, "rettungsdecke drüber")])
    w = cold(run)
    assert w["status"] == evaluate.OK and "decke" in w["quote"]


def test_late_reaction(clf):
    run = run_at(clf, "basis-sturz", [(10, "hallo"), (80, "puls"), (130, "rettungsdecke drüber")])
    w = cold(run)
    assert w["status"] == evaluate.PARTIAL and "erst nach 50 s" in w["note"]


def test_warning_right_before_the_end_is_not_judged(clf):
    run = run_at(clf, "basis-sturz", [(10, "hallo"), (80, "puls"), (90, "rekap")])
    assert not any("kalt" in w["label"] for w in warnings(run))


def test_warning_after_first_minute_ended_is_ignored(clf):
    run = run_at(clf, "basis-sturz", [(10, "hallo"), (20, FUNK[0]), (30, FUNK[1]), (40, FUNK[2]), (80, None), (200, None)])
    assert run.ended_at == 3
    assert not any("kalt" in w["label"] for w in warnings(run))


def test_explicit_expectation_with_label(clf):
    run = run_at(clf, "a-bolus", [(10, "hallo"), (45, "husten sie mal"), (50, "rückenschläge")])
    w = next(w for w in warnings(run) if "blau" in w["label"])
    assert w["status"] == evaluate.OK


def test_warnings_do_not_change_the_verdict_but_lead_the_improvements(clf):
    run = run_at(clf, "basis-sturz", [(10, "hallo"), (80, "puls"), (160, "rekap"), (200, "hautfarbe")])
    res = evaluate.evaluate(run)
    assert any("kalt" in x for x in res["improve"][:3])


def test_process_events_are_not_warnings():
    """AED-Rhythmus, Kollege baut an …: Ereignisse mit `since` brauchen keine Reaktion."""
    s = content.scenarios()["bw-reanimation"]
    assert all(e.expect is None for e in s.events if e.since)
    assert s.events[0].expect["any"] == ["hlw"]  # Schnappatmung wird seltener → HLW


def test_every_expectation_names_known_intents():
    known = content.intents()
    for s in content.scenarios().values():
        for e in s.events:
            if e.expect:
                assert e.expect["any"] and all(i in known for i in e.expect["any"]), s.id


def test_unknown_intent_in_expect_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="unbekannter Intent"):
        content._expect({"expect": ["gibtsnicht"]}, {}, content.intents(), "x")


def test_case_notes_follow_the_evaluation(clf):
    run = run_at(clf, "basis-sturz", [(10, "hallo")])
    text = evaluate.as_text(evaluate.evaluate(run))
    assert "WORAUF ES IN DIESEM FALL ANKOMMT: Herr Petersen (68)" in text
    assert text.index("VERBESSERN") < text.index("WORAUF ES")


# ---------- Ungünstige Lagerung: 30 s zum Korrigieren (Lea, 01.12.2026) ----------

def lagerung(run):
    return [w for w in warnings(run) if "Lagerung" in w["label"]]


@pytest.mark.parametrize("sid,fix", [("b-asthma", "wir setzen sie aufrecht hin"), ("k-atemnot", "wir setzen sie aufrecht hin"),
                                     ("d-schlaganfall", "wir lagern den oberkörper hoch"),
                                     ("bw-seitenlage", "wir drehen ihn in die stabile seitenlage")])
def test_shock_position_corrected_in_time_is_fine(clf, sid, fix):
    run = run_at(clf, sid, [(5, "ich kontrolliere die atmung, sehen hören fühlen"),
                            (10, "wir legen sie flach hin und machen die beine hoch"), (30, fix), (90, None)])
    assert not lagerung(run)
    assert not any("Atemwege sind in Gefahr" in l.text or "ringt" in l.text for t in run.turns for l in t.lines)


def test_shock_position_with_breathlessness_gets_worse(clf):
    run = run_at(clf, "b-asthma", [(10, "wir legen sie flach hin und machen die beine hoch"), (45, None), (100, None)])
    assert any("Atemnot deutlich zu" in l.text for t in run.turns for l in t.lines)
    [w] = lagerung(run)
    assert w["status"] == evaluate.MISSING


def test_shock_position_corrected_after_warning(clf):
    run = run_at(clf, "bw-sommer", [(10, "beine hoch"), (45, None), (55, "stabile seitenlage")])
    [w] = lagerung(run)
    assert w["status"] == evaluate.OK


def test_shock_position_in_heart_failure_needs_correcting(clf):
    run = run_at(clf, "k-herz", [(10, "wir legen ihn flach hin und machen die beine hoch"), (45, None), (100, None)])
    assert any("Brodeln" in l.text for t in run.turns for l in t.lines)
    [w] = lagerung(run)
    assert w["status"] == evaluate.MISSING


def test_untreated_pulmonary_embolism_ends_in_cardiac_arrest(clf):
    run = run_at(clf, "k-atemnot", [(10, "hallo"), (430, None), (440, "ich beginne mit der herzdruckmassage")])
    assert any("schnappende Atemzüge" in l.text for t in run.turns for l in t.lines)
    assert "hlw" not in run.turns[-1].refused
