# Inhalte

Alles, was die Simulation sagt und wie ausgewertet wird, steht hier in YAML. Code muss dafür nicht angefasst werden.
Nach Änderungen `uv run pytest` laufen lassen – die Tests prüfen u. a., dass jeder Fall die wichtigsten Befunde beantwortet.

## `intents.yaml` – was die Sanitäter:in tut

Jeder Intent ist ein Schritt („Puls“, „Decke“, „Rückenschläge“ …) mit

- `patterns`: Regex auf kleingeschriebenen Text (ß wird zu ss). Ein Treffer reicht. Spracheingaben kommen oft
  ohne Satzzeichen – Muster daher eher kurz halten.
- `examples`: Beispielsätze für die Embedding-Erkennung, falls kein Stichwort fällt („Frieren Sie?“ statt „kalt“).
- `default`: Antwort, wenn ein Fall selbst keine festlegt (typisch: Handgriffe des Kollegen).
- `hands: true`: ein Handgriff – wer gerade die HWS hält oder drückt, kann ihn nicht ausführen (siehe `backend/hands.py`).
  Wer ihn ausführt, entscheidet die Formulierung („ich …“ / „Kollege, …“); machst du es selbst, entfallen die
  Erzählzeilen `Kollege: (…)` der Antwort. Bleibt dann nichts übrig, gilt `self:` (z. B. `Befund: (Der sterile Verband sitzt.)`).
- `implies` / `overrides` / `exclusive`: siehe Kommentar am Dateianfang.

## `algorithm.yaml` – Checklisten

Punkte mit `any` / `all` / `of` / `min`, `only` (gilt nur, wenn …) und `extra` (zusätzliche Elemente, wenn …).
`override: {trauma: {any: null, all: [...]}}` ersetzt Felder für Fälle, auf die die Bedingung zutrifft (`null` entfernt
ein Feld) – so verlangt „Umfeld“ bei Trauma zusätzlich den Verletzungsmechanismus.

## Fälle: `orientation`

Wache Fälle beantworten die Orientierung in Teilen: `orientation: {person, ort, zeit, situation}` (je Zeilen oder
Varianten mit `when`). Die Engine gibt nur die gefragten Teile aus („Wie heißen Sie?“ → `person`), ohne erkennbaren Teil
alle. Alle vier Teile sind Pflicht.

## `smalltalk.yaml` – Antworten ohne fachliche Handlung

Greift nur, wenn kein Intent erkannt wurde, und zählt nicht in die Auswertung. Jede Regel hat `patterns` (auf den ganzen
Satz, mit `^…$` verankert, damit lange unklare Sätze weiter eine Rückfrage bekommen) und `say` (Varianten reihum) oder
`repeat: true` (wiederholt die letzte Antwort). `fallback` sind die Rückfragen, wenn gar nichts passt. Keine
fachlichen Tipps, nichts, was sich an Patient:innen richten könnte – außer Regeln mit `unconscious` (Antwort bei
Bewusstlosigkeit), z. B. `mitgefuehl` und `befinden`.

`befinden` („Geht es Ihnen besser?“, „Wie fühlen Sie sich jetzt?“) antwortet mit `better`, sobald eine der `measures`
erfolgt ist, sonst mit `say`. Mit `repeats: [beschwerden_fragen]` zählt das erste „Wie fühlen Sie sich?“ weiter als Frage
nach Beschwerden, jedes weitere ist Befinden. Fälle überschreiben einzelne Regeln mit `smalltalk:` (siehe unten).

Sonderfall HLW: `hlw`, Zählen und `schock_ausloesen` haben in `intents.yaml` eine `not_indicated`-Antwort. Sie gilt
immer, wenn keine Indikation besteht (wach oder normale Atmung) – vor allen Antworten der Fälle; die Maßnahme zählt dann
nicht. Eine Fall-Antwort kann mit `refused: true` ebenfalls „nicht ausgeführt“ bedeuten.

## `algorithm.yaml` – wie ausgewertet wird

Checklisten für die 1. Minute (wach / bewusstlos) und den ganzen Fall, plus Beispielsätze für die Befundsprache.

## `scenarios/*.yaml` – die Fälle

```yaml
id: basis-sturz              # eindeutig, Reihenfolge in der App = Dateiname
group: Grundlagen
letter: "1."
title: Sturz auf nasser Treppe
teaser: Kurzbeschreibung
dispatch: "Funkmeldung: …"   # wird vorgelesen
leitstelle: RotkreuzDOM      # wen man anfunkt: RotkreuzHamburg (Standard), RotkreuzDOM, Leitstelle Pauli
debrief_notes: >             # worauf es ankommt – erscheint erst nach der Auswertung, nie während des Einsatzes
  …
conscious: true              # false → Checkliste „bewusstlos“
breathing: normal            # bei Bewusstlosigkeit: normal (Seitenlage) | abnormal (HLW)
trauma: true                 # HWS und Trauma-Check werden erwartet
bleeding: false              # bedrohliche Blutung → Blutstillung wird erwartet
request: {required: [RTW], optional: [NEF]}   # passende Nachforderung im Funkspruch
skip: [hws]                  # Checklistenpunkte, die hier nicht gelten („–“)
funk_early: [was_passiert]   # zeitkritisch: Funk früh absetzen – sobald einer dieser Intents erledigt ist, schlägt der
                             # Kollege den Funk vor; früher Funk ist nicht „außer der Reihe“, „… Ende“ beendet die 1. Minute nicht
state: {geloest: false}      # Anfangszustand eigener Flags
team: 3                      # optional: dritte Person (Ersthilfe, Rolle `Helfer`: Tim, Fiona oder Robyn) – „Fiona, hol …“; Standard 2
                             # Die dritte Person übernimmt Handgriffe nur auf Ansage, kann den Kopf halten und ist mit `helfer_weg: true` unterwegs
# Wird jemand im Verlauf bewusstlos ohne normale Atmung: im Ereignis `set: {bewusstlos: true, keine_normale_atmung: true}`
# (bzw. `kreislaufstillstand: true`) – sonst lässt die App keine HLW zu

responses:                   # Intent → Antwort
  puls:
    - Befund: Puls 78.       # einfache Form: Liste von Zeilen
  hautfarbe:                 # Varianten: die erste passende gilt
    - when: {decke: false}   # jeder erkannte Intent ist automatisch ein Flag (true, sobald er vorkam)
      say:
        - Befund: Haut kühl.
    - say:
        - Befund: Haut wird wärmer.
  heimlich:
    - when: {rueckenschlaege: true}
      say:
        - Befund: Der Fremdkörper löst sich.
      set: {geloest: true}   # eigene Flags setzen

events:                      # zeitgesteuert (Nettozeit der Sanitäter:in in Sekunden), feuern einmal – mit repeat wiederholt
  - at: 75
    when: {decke: false}
    say:
      - Patient: Mir wird kalt …
  - at: 480
    since: nachforderung     # relativ zum ersten Auftreten eines Intents oder zum Setzen eines Flags
    say: [...]
  - at: 15
    since: hlw
    repeat: 120              # danach alle 120 s erneut, solange `when` passt (z. B. AED-Analyse)
    when: {rd_da: false}
    say: [...]
  - at: 40
    when: {geloest: false}
    say:
      - Befund: Er wird zunehmend blau.
    expect: {any: [rueckenschlaege, heimlich], within: 15}   # Warnzeichen: erwartete Reaktion, siehe unten
  - at: 150
    when: {blutung_stillen: false}
    say: [...]
    set: {bewusstlos: true}  # ab jetzt antwortet der Patient nicht mehr („keine Reaktion“)
  - at: 270
    when: {blutung_stillen: false}
    say: [...]
    set: {verstorben: true}  # Patient verstorben: Einsatz endet, Urteil „Nicht erfüllt“ – nur wo das realistisch ist
    request: [NEF]           # ab diesem Ereignis zusätzlich nachzufordern (vorher optional)

silence:                     # optional: was bei 30 s Stille gesagt wird (Standard: smalltalk.yaml; false = nichts)
  - when: {blutung_stillen: false}
    say: [Patient: Macht doch was!, Umstehende: Das blutet immer weiter!]   # erste passende Variante, Zeilen reihum
alone: [...]                 # optional: Hilferufe, wenn das Team weggeht (Flag `allein`), gleiches Format
patient_smalltalk:           # optional: Antwort des Patienten auf Smalltalk („Oh, das ist ja doof“), wenn er nicht
  - when: {geloest: false}   # normal sprechen kann (Bolus, Atemnot, Schlaganfall …), gleiches Format
    say: [Befund: (Herr Weber würgt und kann nicht antworten)]
smalltalk:                   # optional: fallspezifische Antworten auf Regeln aus smalltalk.yaml, vor patient_smalltalk
  befinden:                  # z. B. wenn es trotz Maßnahme nicht besser wird; gleiches Format
    - when: {blutung_steht: false}
      say: [Patient: Nein! Das blutet immer noch!]

key_actions:                 # fallspezifische Schlüsselmaßnahmen für die Auswertung
  - label: Blutstillung vor allem anderen
    any: [blutung_stillen]   # oder all: […] / min: n + of: […]
    critical: true           # fehlt sie, ist der Algorithmus „nicht erfüllt“
    within: 45               # sonst ⚠️ „erst nach …“
    before: [puls, atmung_fragen]   # sonst ⚠️ „zu spät“ (dieselbe Äußerung zählt als rechtzeitig)
  - label: Ab Beatmungsmöglichkeit laut bis 30 gezählt
    all: [hlw_zaehlen, hlw_30]
    after: beatmung_moeglich        # gilt erst ab diesem Flag/Intent; nie gesetzt → „–“
  - label: Blutverdünner erfragt
    any: [sample_medikamente]
    phase: full                     # gehört ins E des ABCDE – im Modus „1. Minute“ nicht geprüft (Standard: minute)
```

Sprecher: `Patient`, `Kollege` (Lukas, Sarah oder Noa, pro Durchlauf gewürfelt, `voices.yaml` `team:`), `Helfer` (dritte Person: Tim, Fiona oder Robyn, nur mit `team: 3`), `Umstehende`, `Befund`, `Leitstelle`, `AED`, `Rettungsdienst`.
Text in Klammern ist eine Handlung oder Regieanweisung. Besteht eine Zeile nur daraus, wird sie erzählt
(„Kollege: (übernimmt die HWS)“ → „Sarah übernimmt die HWS“); neben gesprochenem Text entfällt sie beim Vorlesen
(„(aufgelöst) Er ist umgefallen!“ → „Er ist umgefallen!“). Handlungen daher als eigene Zeile schreiben.
Namen aus dem Team im Text als Platzhalter: `"{helfer} ist noch am Wagen."` (in Anführungszeichen, sonst liest YAML `{…}`
als Objekt). Nie „Lukas“ oder „Tim“ fest hineinschreiben – wer mitkommt, wird gewürfelt; für Noa und Robyn keine Pronomen.
Enthält ein Text `: `, muss er in Anführungszeichen stehen: `- Befund: "Lage: sicher"`.

**Zufall pro Durchlauf** (`backend/variation.py`, Seed aus dem Browser; Tests und Lösungen: kein Zufall):
- `random: {begleitung: [true, false]}` würfelt Flags, die Varianten dann mit `when` nutzen (erste Option ohne Zufall).
- Vitalwerte in Befund-Zeilen (Puls, RR, SpO2, AF, BZ) verschieben sich pro Durchlauf um eine Stufe (−1/0/+1); alle drei
  Fassungen werden vorab vertont.
- `trend: {since: sauerstoff, from: 90, to: 94, every: 30}` an einer Variante: `{wert}` im Text steigt alle 30 s um 1.

**Warnzeichen:** Die Auswertung prüft, ob auf ein Ereignis rechtzeitig reagiert wurde (Abschnitt „WARNZEICHEN“,
✅ / ⚠️ zu spät / ❌ keine Reaktion). Ohne `expect` wird die Reaktion aus `when` abgeleitet: Kommt das Ereignis,
weil ein Intent fehlt (`when: {decke: false}`), ist dieser Intent die erwartete Reaktion, innerhalb von 30 s.
Ereignisse mit `since` oder `repeat` (Abläufe wie der AED-Rhythmus) werden nicht bewertet, ebenso `expect: false`.
`expect` angeben, wenn `when` an einem eigenen Flag hängt (`geloest`) oder mehrere Reaktionen passen:
`expect: [nicht_aufstehen, schocklage]` oder `expect: {any: […], within: 15, label: "…"}`.
Folgen mehrere Warnzeichen mit derselben Erwartung, erscheint nur das erste, die weiteren als Verlauf.
Warnzeichen zählen nicht ins Urteil, stehen aber in „Verbessern“ weit oben.

Ereignisse feuern auch, wenn niemand spricht: Der Server meldet dem Browser, wann das nächste fällig ist,
und der Browser schickt dann einen „Takt“.

Jede nachgeforderte Kraft setzt ein Flag `angefordert_<kraft>` (`angefordert_feuerwehr`, `angefordert_nef` …) – so
kann ein Fall z. B. die Feuerwehr mit `since: angefordert_feuerwehr` eintreffen lassen.

Die Leitstelle (Anruf, Meldung, „Ende“) und das Eintreffen des Rettungsdienstes ca. 8 Minuten nach der
Nachforderung übernimmt die Engine; `{callsign}` und `{dispatcher}` werden in Texten ersetzt. Wen man anfunkt,
steht im Fall: `leitstelle: RotkreuzDOM` (erlaubt: `RotkreuzHamburg` (Standard), `RotkreuzDOM`, `Leitstelle Pauli`;
`content.LEITSTELLEN`). Den eigenen Rufnamen wählt man in den Einstellungen aus EVT1–9 und Streife 1–9
(`content.CALLSIGNS`). Die Auswahl ist fest, damit alle Funksätze vorab vertont sind.

## `solutions/*.yaml` – Musterlösungen

Je Fall ein Lauf, der im ganzen Fall und in der 1. Minute „Erfüllt“ ergibt (Seite `loesungen.html`, API
`/api/solutions`). Es steht nur drin, was die Sanitäter:in sagt; die Antworten erzeugt der Server durch Nachspielen
(`backend/solutions.py`), sie passen also immer zum aktuellen Fall.

```yaml
id: basis-sturz
intro: Ein, zwei Sätze, worum es geht
react:                      # im ganzen Fall: auf eine Ansage sofort reagieren (jede genau einmal)
  Schock empfohlen: Schock! Alle weg! Ich löse den Schock aus.
steps:
  - phase: Sicherheit und Lage            # Zwischenüberschrift
  - say: Ist die Einsatzstelle sicher?
    why: Warum dieser Schritt (optional, wird angezeigt)
    t: 52                                 # Nettozeit (optional; sonst nach der Sprechdauer des vorigen Satzes)
  - wait: Rettungsdienst                  # warten, bis jemand spricht (oder `until: 200`)
    meanwhile: [Betreuung/Kontrollen reihum]
    pause: 20                             # Sekunden zwischen den meanwhile-Sätzen
```

`tests/test_solutions.py` spielt jede Lösung mit Regex und mit Embeddings durch: Urteil „Erfüllt“, nichts offen,
keine vagen Befunde, Patient lebt, nie allein, und kein Satz führt zur Rückfrage des Kollegen. Schlägt der Test nach
einer Änderung an Fall, Erkennung oder Auswertung an, die Lösung anpassen – oder die Änderung überdenken.
