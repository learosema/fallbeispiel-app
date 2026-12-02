"""Wer macht's – und wer hat gerade die Hände voll (HWS halten, Herzdruckmassage)? Siehe backend/hands.py."""
import pytest

from backend import content, engine, evaluate, hands, variation
from backend.classifier import IntentClassifier, normalize


@pytest.fixture(scope="module")
def clf():
    return IntentClassifier(use_embeddings=False)


def play(clf, sid, lines, mode="full", step=8):
    s = content.scenarios()[sid]
    log = [{"t": step * (i + 1), "text": t} for i, t in enumerate(lines)]
    return engine.replay(s, mode, engine.Settings(), log, clf)


def texts(turn):
    return [l.text for l in turn.lines]


# ---------- Wer ist gemeint? ----------

@pytest.mark.parametrize("text, who", [
    ("Ich messe den Blutdruck", hands.ME),
    ("Kollege, miss den Blutdruck", hands.COLLEAGUE),
    ("Kollege miss bitte den Blutdruck", hands.COLLEAGUE),
    ("Kannst du den Blutdruck messen?", hands.COLLEAGUE),
    ("Mach du den Blutdruck", hands.COLLEAGUE),
    ("Hol bitte die Decke", hands.COLLEAGUE),
    ("Blutdruck messen", None),
    ("Wir messen den Blutdruck", None),
    ("Kollege, sollen wir den Blutdruck messen?", None),   # Rückfrage, keine Anweisung
    ("Gib mir mal die Decke", hands.ME),                     # anreichen lassen, selbst machen
    ("Spüren Sie, wo ich Sie berühre?", hands.ME),          # Teilsatz vor dem „ich“
])
def test_actor_of_utterance(text, who):
    t = normalize(text)
    spans = hands.actors(t)
    assert hands.actor_at(spans, 0) == who or t.startswith("kollege,")
    assert hands.actor_at(spans, len(t) - 1) == who


def test_actor_per_clause():
    t = normalize("Ich übernehme den Kopf, du holst die Decke")
    spans = hands.actors(t)
    assert hands.actor_at(spans, t.index("kopf")) == hands.ME
    assert hands.actor_at(spans, t.index("decke")) == hands.COLLEAGUE


def test_vocative_carries_to_following_clauses():
    t = normalize("Kollege, Decke und Blutdruck bitte")
    spans = hands.actors(t)
    assert hands.actor_at(spans, t.index("blutdruck")) == hands.COLLEAGUE


# ---------- HWS ----------

def test_colleague_at_the_head_refuses_other_measures(clf):
    run = play(clf, "basis-sturz", ["Kollege, halt bitte den Kopf", "Kollege, miss den Blutdruck"])
    assert run.turns[0].by == {"hws_manuell": hands.COLLEAGUE}
    assert texts(run.turns[1]) == ["Geht nicht, ich bin gerade am Kopf."]
    assert "rr" in run.turns[1].refused and "rr" not in run.first


def test_unclear_measure_goes_to_you_when_colleague_is_bound(clf):
    run = play(clf, "basis-sturz", ["Kollege, halt bitte den Kopf", "Blutdruck?", "Decke"])
    assert run.turns[1].by == {"rr": hands.ME} and "rr" in run.first
    assert run.turns[2].by == {"decke": hands.ME}
    # du machst es selbst: keine Erzählung „Kollege: (holt die Rettungsdecke …)“
    assert not any(l.who == "Kollege" for l in run.turns[2].lines)


def test_unclear_measure_goes_to_colleague_by_default(clf):
    run = play(clf, "basis-sturz", ["Decke"])
    assert run.turns[0].by == {"decke": hands.COLLEAGUE}
    assert any(l.who == "Kollege" and l.text.startswith("(") for l in run.turns[0].lines)


def test_you_holding_the_head_cannot_do_measures(clf):
    run = play(clf, "basis-sturz", ["Ich halte den Kopf", "Ich fühle den Puls", "Puls?"])
    assert run.turns[0].by == {"hws_manuell": hands.ME}
    assert texts(run.turns[1]) == ["Du hältst gerade den Kopf."] and "puls" in run.turns[1].refused
    assert run.turns[2].by == {"puls": hands.COLLEAGUE}   # unklar → der freie Kollege


def test_taking_over_the_head(clf):
    run = play(clf, "basis-sturz", ["Kollege, halt bitte den Kopf", "Ich übernehme den Kopf, du holst die Decke",
                                    "Ich fühle den Puls", "Kollege, nimm wieder den Kopf", "Ich fühle den Puls"])
    assert run.turns[1].by == {"hws_manuell": hands.ME, "decke": hands.COLLEAGUE}
    assert "(Du übernimmst den Kopf, Lukas hat die Hände frei.)" in texts(run.turns[1])
    assert "Patient: Oh – muss das sein?" not in [f"{l.who}: {l.text}" for l in run.turns[1].lines]  # nur beim ersten Mal
    assert "puls" in run.turns[2].refused
    assert run.turns[3].by == {"hws_manuell": hands.COLLEAGUE}
    assert run.turns[4].by == {"puls": hands.ME}


def test_head_already_held(clf):
    run = play(clf, "basis-sturz", ["Kollege, halt bitte den Kopf", "Kollege, HWS stabilisieren"])
    assert texts(run.turns[1]) == ["Ich halte den Kopf schon."]


def test_head_is_released_at_handover():
    assert hands.bound({"kopf": hands.COLLEAGUE, "uebergeben": True}, hands.COLLEAGUE) is None
    assert hands.bound({"kopf": hands.COLLEAGUE, "rd_da": True}, hands.COLLEAGUE) == hands.KOPF  # erst bei der Übergabe


def test_no_binding_while_seizing(clf):
    run = play(clf, "dom-krampf", ["Kollege, halt den Kopf"])
    assert "Während des Krampfes geht das nicht" in " ".join(texts(run.turns[0]))
    assert not run.state.get("kopf")


# ---------- HLW ----------

def test_whoever_compresses_is_bound(clf):
    run = play(clf, "bw-reanimation", ["Ich beginne mit der Herzdruckmassage", "Ich hole den AED", "Kollege, hol den AED"])
    assert run.turns[0].by == {"hlw": hands.ME}
    assert texts(run.turns[1]) == ["Du drückst gerade."]
    assert run.turns[2].by == {"aed": hands.COLLEAGUE}


def test_colleague_compressing_refuses(clf):
    run = play(clf, "bw-reanimation", ["Kollege, du drückst!", "Kollege, mach die Absaugung bereit"])
    assert run.state["kollege_drueckt"]
    assert texts(run.turns[1]) == ["Geht nicht, ich drücke gerade."]


def test_helper_swap_has_a_direction(clf):
    run = play(clf, "bw-reanimation", ["Ich beginne mit der Herzdruckmassage", "Wechsel, du drückst",
                                       "Ich übernehme die Herzdruckmassage", "Wechsel, ich drücke"])
    assert run.turns[1].by.get("helferwechsel") == hands.COLLEAGUE
    assert run.turns[2].by.get("helferwechsel") == hands.ME
    assert texts(run.turns[3]) == ["Du drückst doch schon."] and "helferwechsel" in run.turns[3].refused
    assert not run.state["kollege_drueckt"]


def test_you_ventilate_when_colleague_compresses(clf):
    run = play(clf, "bw-reanimation", ["Kollege, du drückst!", "Ich mache Beutel und Maske fertig"] + ["Weiter drücken"] * 4
               + ["1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30"])
    assert run.state.get("beatmung_moeglich")
    last = run.turns[-1]
    assert not any(l.who == "Kollege" and "Beatmungen" in l.text for l in last.lines)
    assert any("zwei Beatmungen" in l.text for l in last.lines)


def test_cpr_releases_the_head(clf):
    state = {"kopf": hands.ME}
    hands.before("hlw", hands.ME, state)
    assert not state["kopf"] and hands.bound(state, hands.ME) is None


# ---------- Auswertung ----------

def test_evaluation_shows_who_did_it(clf):
    run = play(clf, "basis-sturz", ["Kollege, halt bitte den Kopf", "Ich übernehme den Kopf, du holst die Decke"])
    res = evaluate.evaluate(run)
    hws = next(it for sec in res["sections"] for it in sec["items"] if it["id"] == "hws")
    assert hws["by"] == "Lukas"
    assert any(c.startswith("Kopf (HWS) gehalten: Lukas ab 0:08, du ab 0:16") for c in res["course"])
    assert "(Lukas)" in evaluate.as_text(res)


# ---------- Sichtschutz: wer die Decke hochhält, ist gebunden ----------

def test_shield_binds_whoever_holds_it(clf):
    run = play(clf, "dom-krampf", ["Kollege, halt die Rettungsdecke als Sichtschutz hoch", "Kollege, mach die Absaugpumpe bereit",
                                   "Können Sie bitte den Sichtschutz übernehmen?", "Kollege, mach die Absaugpumpe bereit"])
    assert run.turns[0].by == {"abschirmen": hands.COLLEAGUE}
    assert texts(run.turns[1]) == ["Geht nicht, ich halte gerade den Sichtschutz."]
    assert run.turns[2].by == {"abschirmen": hands.BYSTANDERS}
    assert run.turns[3].by == {"absaugen": hands.COLLEAGUE}


def test_bystanders_hold_the_shield_and_hands_stay_free(clf):
    run = play(clf, "dom-krampf", ["Können Sie bitte die Rettungsdecke als Sichtschutz hochhalten?", "Ich messe den Blutzucker"])
    assert "Sichtschutz" in " ".join(texts(run.turns[0]))
    assert run.turns[1].by == {"bz": hands.ME}


def test_shield_can_be_dropped(clf):
    run = play(clf, "dom-krampf", ["Ich halte den Sichtschutz", "Ich messe den Blutzucker", "Sichtschutz kann weg", "Ich messe den Blutzucker"])
    assert texts(run.turns[1]) == ["Du hältst gerade den Sichtschutz."]
    assert texts(run.turns[2]) == ["(Der Sichtschutz ist weg.)"]
    assert run.turns[3].by == {"bz": hands.ME}


def test_shield_is_a_plus_not_a_must(clf):
    res = evaluate.evaluate(play(clf, "dom-krampf", ["Können Sie bitte die Rettungsdecke als Sichtschutz hochhalten?"]))
    assert res["praise"][0] == "Sichtschutz vor Schaulustigen"
    assert not any("Sichtschutz" in it["label"] for sec in res["sections"] for it in sec["items"])


@pytest.mark.parametrize("text, who", [
    ("Können Sie bitte die Rettungsdecke als Sichtschutz hochhalten?", hands.BYSTANDERS),
    ("Ihre Tochter soll bitte die Decke als Sichtschutz hochhalten", hands.BYSTANDERS),
    ("Lea, kannst du die Rettungsdecke als Sichtschutz hochhalten?", hands.BYSTANDERS),   # Angehörige/Freundin, geduzt
    ("Kannst du die Rettungsdecke als Sichtschutz hochhalten?", hands.COLLEAGUE),
    ("Kollege, halt die Rettungsdecke als Sichtschutz hoch", hands.COLLEAGUE),
    ("Okay, kannst du den Sichtschutz halten?", hands.COLLEAGUE),
    ("Ich halte den Sichtschutz", hands.ME),
])
def test_who_holds_the_shield(text, who):
    assert hands.shield_actor(normalize(text)) == who


# ---------- Der Kollege heißt Lukas (voices.yaml) ----------

@pytest.mark.parametrize("text", ["Lukas, hol bitte die Decke", "lukas kannst du die decke holen"])
def test_colleague_by_name(text):
    assert hands.actors(text)[-1][2] == hands.COLLEAGUE, hands.actors(text)


def test_other_names_are_still_bystanders():
    assert hands.actors("Uwe, holen Sie bitte die Decke")[-1][2] != hands.COLLEAGUE


# ---------- Dritte Person (Tim, Fiona oder Robyn), nur in Fällen mit `team: 3` ----------

def play3(sid, lines):
    clf = IntentClassifier(use_embeddings=False)
    log = [{"t": 8 * (i + 1), "text": t} for i, t in enumerate(lines)]
    return engine.replay(content.scenarios()[sid], "full", engine.Settings(), log, clf)


def test_tim_is_addressed_by_name():
    assert hands.actors("tim, hol bitte die decke")[-1][2] == hands.THIRD


def test_tim_only_where_the_case_has_him():
    run = play3("basis-sturz", ["Tim, übernimm bitte den Kopf"])
    assert run.turns[0].refused == ["hws_manuell"]
    assert any("nur zu zweit" in l.text for l in run.turns[0].lines)


def test_tim_holds_the_head_and_is_bound():
    run = play3("k-motorrad", ["Tim, übernimm bitte den Kopf", "Tim, leg ihm bitte eine Decke drüber"])
    assert run.turns[0].by == {"hws_manuell": hands.THIRD}
    assert run.turns[1].refused == ["decke"]


def test_tim_narrates_what_he_does():
    run = play3("k-motorrad", ["Tim, leg ihm bitte eine Decke drüber"])
    assert run.turns[0].by == {"decke": hands.THIRD}
    assert [l.who for l in run.turns[0].lines] == ["Helfer"]


def test_tim_fetches_the_vacuum_mattress_and_comes_back():
    run = play3("k-motorrad", ["Tim, hol bitte Schaufeltrage und Vakuummatratze vom Wagen", "Tim, leg ihm bitte eine Decke drüber"])
    assert run.turns[1].refused == ["decke"]            # Tim ist am Wagen
    log = [{"t": 8, "text": "Tim, hol bitte Schaufeltrage und Vakuummatratze vom Wagen"},
           {"t": 20, "text": "wir lagern ihn auf die vakuummatratze um"},
           {"t": 140, "text": "", "tick": True}]
    clf = IntentClassifier(use_embeddings=False)
    run = engine.replay(content.scenarios()["k-motorrad"], "full", engine.Settings(), log, clf)
    assert run.turns[1].refused == ["umlagern"]         # Material noch nicht da
    assert any(l.who == "Helfer" and "zurück" in l.text for l in run.turns[2].lines)


# ---------- Das Team wird ausgewürfelt (Lea, 02.12.2026) ----------

@pytest.mark.parametrize("text, who", [("Sarah, hol bitte die Decke", hands.COLLEAGUE), ("sara kannst du die decke holen", hands.COLLEAGUE),
                                       ("Noa, hol bitte die Decke", hands.COLLEAGUE), ("noah hol bitte die decke", hands.COLLEAGUE),
                                       ("Fiona, hol bitte die Decke", hands.THIRD), ("Robyn, hol bitte die Decke", hands.THIRD),
                                       ("robin hol bitte die decke", hands.THIRD)])
def test_every_team_name_is_recognised(text, who):
    assert hands.actors(normalize(text))[-1][2] == who


def seed_for(kollege, helfer):
    return next(s for s in range(1, 5000) if variation.team(s) == {"Kollege": kollege, "Helfer": helfer})


def test_team_is_drawn_per_run():
    assert variation.team(0) == {"Kollege": "Lukas", "Helfer": "Tim"}   # ohne Zufall: Tests, Musterlösungen
    drawn = {tuple(variation.team(s).values()) for s in range(1, 400)}
    assert len(drawn) == 9                                             # jede Kombination kommt vor


def test_names_in_the_case_follow_the_team():
    seed = seed_for("Noa", "Fiona")
    clf = IntentClassifier(use_embeddings=False)
    log = [{"t": 8, "text": "Fiona, hol bitte Schaufeltrage und Vakuummatratze vom Wagen"},
           {"t": 20, "text": "Fiona, leg ihr bitte eine Decke drüber"}]
    run = engine.replay(content.scenarios()["k-motorrad"], "full", engine.Settings(seed=seed), log, clf)
    assert run.team == {"Kollege": "Noa", "Helfer": "Fiona"}
    texts_ = [l.text for t in run.turns for l in t.lines]
    assert "Fiona ist noch am Wagen." in texts_
    assert not any("{" in t for t in texts_)
