# Über dieses Projekt

Dies ist eine Trainings-App für Sanitäter:innen in Ausbildung (DRK): Fallbeispiele nach dem xABCDE-Schema durchspielen, mit
Fokus auf die **1. Minute nach DRK-SANmemo** – Lage, bedrohliche Blutung, Ansprechen, Schnellcheck, Teambesprechung,
Funkspruch. Man spricht (Web Speech API) oder tippt; die App antwortet als Patient:in, Kollege, Umstehende,
Leitstelle, AED und Rettungsdienst. Am Ende gibt es eine Auswertung. Modus „Ganzer Fall“ geht über die 1. Minute
hinaus bis zum vollständigen ABCDE, zur Reevaluation und zur Übergabe.

Stand: November 2026. Hauptbranch `main` (Gastmodus ist gemergt, PR #2); aktuelle Arbeit auf `feat/reverse-proxy-port` (Caddy raus, APP_PORT) und `feat/smalltalk-tips`.

## Wie es funktioniert

```
Browser (public/)  ── Protokoll [{t, text}] bei jeder Äußerung ──▶  FastAPI (backend/)
                   ◀── Antwortzeilen + next_event_at ──────────────   classifier → engine → evaluate
                                                                       Inhalte: content/*.yaml
```

- **Keine KI, keine Anmeldung, keine Datenhaltung.** Alles läuft deterministisch auf dem eigenen Server.
  Das einzige Modell ist ein kleines Satz-Embedding-Modell (`paraphrase-multilingual-MiniLM-L12-v2`, lokal über
  transformers) für die Intent-Erkennung.
- **Zustandslos:** Der Browser schickt bei jeder Äußerung das ganze Protokoll mit Nettozeit; der Server spielt es
  deterministisch nach (`engine.replay`). Dieselbe Wiederholung ist die Grundlage der Auswertung.
- **Nettozeit:** Die Zeit, in der die App antwortet oder vorliest, zählt nicht mit.
- **Takte:** Der Server meldet `next_event_at`; ist die Zeit erreicht, schickt der Browser einen Eintrag ohne Text
  (`tick: true`). So passieren Dinge auch, wenn niemand spricht (Patient kühlt aus, AED analysiert alle 2 Minuten).
- **Verborgene Fakten bleiben auf dem Server.** `/api/scenarios` liefert nur Titel, Teaser, Einsatzmeldung.

### Intent-Erkennung (`backend/classifier.py`, `content/intents.yaml`)

Eine Äußerung wird auf einen oder mehrere **Intents** abgebildet (rund 85, z. B. `puls`, `decke`, `rueckenschlaege`,
`hlw_30`). Reihenfolge der Positionen im Satz = Reihenfolge der Antworten.

1. **Regex-Muster** zuerst (präzise, auf kleingeschriebenem Text, ß → ss). Muster nie `.lower()`en – das machte aus
   `\W` ein `\w` (war ein echter Bug).
2. **Embeddings** nur für Teilsätze ohne Regex-Treffer, gegen die `examples` der Intents. Ein Treffer zählt nur bei
   Ähnlichkeit ≥ 0,72 **und** ≥ 0,05 Abstand zum zweitbesten Intent. Die Gruppe `smalltalk` („Okay“, „Moment“ …)
   konkurriert mit, wird aber nie selbst Treffer. Kurze Wortfenster sind aus (zu viele Fehltreffer).
3. `implies` / `overrides` / `exclusive` (nur bei Regex-Treffern) bereinigen das Ergebnis.

Leitlinie: **Lieber nachfragen als raten.** Wird nichts erkannt, fragt der Kollege nach („Was genau machst du?“, weitere
Varianten reihum). Davor greift `content/smalltalk.yaml`: kurze, mit `^…$` verankerte Sätze ohne Handlung („Danke“,
„Moment“, „Mist“, „Was soll ich machen?“, „Wie bitte?“ → wiederholt die letzte Antwort) bekommen eine passende Antwort
– ohne Intent, also ohne Einfluss auf die Auswertung. Mitgefühl an den Patienten („Oh, das ist ja unglücklich“,
„Das tut mir leid“) und Fragen zum Befinden („Geht es Ihnen besser?“ – nach einer Maßnahme in irgendeiner Form ja,
fallspezifisch überschreibbar) beantwortet der Patient selbst (bewusstlos: „keine Reaktion“), der Kollege bleibt still. Als
Beruhigen zählt es erst mit Ausblick („… wir kümmern uns jetzt um Sie“).

**Tipps auf Nachfrage** („Hast du einen Tipp?“, „Was fehlt noch?“, „Was soll ich machen?“): Der Kollege nennt den
ersten offenen Punkt der Checkliste (1. Minute, im ganzen Fall danach xABCDE) mit dem `tip`-Text aus
`content/algorithm.yaml`. Abschaltbar in den Einstellungen (Prüfungssituation). In der Auswertung steht am Punkt
„erst nach Tipp vom Kollegen“ und unter „Verbessern“; das Urteil ändert sich nicht. Tipps verraten keine
verborgenen Befunde (z. B. gleicher Tipp für Seitenlage und HLW).

### Antworten (`backend/engine.py`, `content/scenarios/*.yaml`)

Jeder Fall ist ein kleines Expertensystem: Intent → Antwortvarianten mit Bedingungen (`when`), Flags (`set`),
zeitgesteuerte `events` (`at`, `since`, `repeat`). Jeder erkannte Intent ist automatisch ein Flag.

Antwortsuche je Intent, in dieser Reihenfolge:

1. Antwort des Falls
2. bei Bewusstlosen die allgemeine `unconscious`-Antwort des Intents („(keine Reaktion)“, „nichts in den Mund“)
3. Antwort des Falls auf einen `fallback`-Intent („Atmung?“ beim Bewusstlosen → Atemkontrolle)
4. `default` des Intents
5. sonst fragt der Kollege nach – **niemals einen Befund erfinden** (früher kam pauschal „Dabei fällt nichts
   Besonderes auf“; ein Test prüft jetzt jede Kombination aus Fall × Intent).

Funkverkehr mit der Leitstelle (Anruf, Meldung, „… Ende“) und das Eintreffen des Rettungsdienstes ~8 Minuten nach
der Nachforderung übernimmt die Engine selbst. Den eigenen Rufnamen wählt man in den Einstellungen (EVT1–9,
Streife 1–9), die Leitstelle hängt vom Fall ab (RotkreuzHamburg, beim DOM RotkreuzDOM, am Millerntor Leitstelle Pauli).

**Eskalation** (alle Fälle, Stellen mit `# ENTWURF Eskalation` markiert – fachlich gegenlesen). Tod ohne Hilfe nur bei
Kettensäge (4:30), Bolus (5:30), Reanimation ohne HLW (5:00), Asthma und Pyro-Asthma (7:30); sonst Verschlechterung bis
Eintrübung/Bewusstlosigkeit.

- **Allein lassen:** „Wir holen was aus dem Auto“, „Kollege, komm mit“ → Flag `allein`; wache Patient:innen bzw.
  Umstehende rufen um Hilfe (nach 10 s, dann alle 15 s, ab dem 4. Ruf alle 45 s). Wer danach etwas am Patienten macht,
  ist automatisch zurück. „Ich gehe kurz zum Auto“ = nur ich, der Kollege bleibt. Auswertung: „Patient nie allein
  lassen“ ganz oben, Dauer unter „Verlauf“.
- **Wer macht's / Hände gebunden** (`backend/hands.py`, Rückmeldung Lea, 27.11.2026): Die Formulierung entscheidet, wer
  einen Handgriff (`hands: true` in `intents.yaml`) ausführt – „ich …“ → du, „Kollege, …“ / „du …“ / „kannst du …“ /
  Imperativ („hol …“) → Kollege, je Teilsatz; ohne Angabe gilt der davor Genannte, sonst wie bisher der Kollege, außer er
  ist gebunden. „wir“ / „sollen wir …?“ bleibt offen. **Gebunden** ist, wer manuell die HWS hält (Flag `kopf`, bis zur
  Übergabe; Ablösen: „Ich übernehme den Kopf, du holst die Decke“) und bei der HLW, wer drückt (`kollege_drueckt`;
  Helferwechsel mit Richtung: „du drückst“ / „ich übernehme“, sonst Tausch; HLW-Beginn lässt den Kopf los). Gebunden +
  Handgriff → „Geht nicht, ich bin gerade am Kopf.“ bzw. „Du hältst gerade den Kopf.“, zählt nicht. Machst du es selbst,
  entfällt die Erzählung „Kollege: (…)“ (sonst `self:`). Auswertung unverändert, aber am Punkt „(du)“ / „(Kollege)“ und
  unter „Verlauf“, wer wann den Kopf gehalten bzw. gedrückt hat. Die Anbau-Ereignisse im Reanimationsfall („AED ist dran“)
  spricht weiter der Kollege, auch wenn er drückt.
- **Gefahr bannen, Sichtschutz, Umfeld** (Entscheidung Lea, 30.11.2026): `gefahr_beseitigen` (wegräumen, absichern,
  austreten, Verkehr warnen – „Ist die Säge aus?“ ist nur eine Frage) ist in Fällen mit offener Gefahr eine nicht kritische
  Schlüsselmaßnahme: Kettensäge (liegt neben dem Bein), Fischmarkt (Lieferwagen am Bordstein), Stadion (Menschenstrom,
  auch `platz_schaffen`), Pyro-Brand (glühender Fackelrest, auch `aus_gefahr_bringen`). Wo keine Gefahr ist: „Hier gibt
  es nichts, was ihr wegräumen oder absichern müsstet.“ `abschirmen` (Sichtschutz, z. B. Rettungsdecke hochhalten;
  verdrängt `decke`) ist ein Plus, kein Muss: steht unter „Gut gemacht“, nie unter „Verbessern“. Wer die Decke hält, ist
  gebunden wie am Kopf; „Können Sie …?“, „Ihre Tochter …“, „Lea, kannst du …?“ → Umstehende bzw.
  Angehörige halten sie (gibt ihnen eine Aufgabe), eure Hände bleiben frei; nur „Kollege, …“ / „kannst du …“ ohne Namen → Kollege; „Sichtschutz kann weg“ beendet. **Umfeld** im Schnellcheck: Frieren, Decke, Liegedauer
  oder Mechanismus reicht; bei Trauma muss zusätzlich der **Verletzungsmechanismus** erfragt sein (`override` in
  `algorithm.yaml`). `mechanismus`/`liegedauer` antworten ohne eigene Fallantwort wie „Was ist passiert?“.
- **Mit dem Patienten reden** (Rückmeldung Lea, 30.11.2026 – der Patient hört alles mit):
  - Ein schon erhobener Wert, nur genannt oder kommentiert („Blutzucker 112, das ist doch schön“, ohne Messverb und ohne
    „?“), ist **kein neues Messen** (`engine.value_report`): Der Patient reagiert (`kommentar_gut` → „Da bin ich ja
    beruhigt.“, auffällig/neutral → `kommentar_frage` → „Ist das schlimm?“). Kommentare ohne Stichwort („Das sieht gut
    aus“) beantwortet ebenfalls der Patient. „112“ zählt nur mit „anrufen/wählen“ als Notruf.
  - Beunruhigendes in Hörweite („Das sieht aber übel aus“, `kommentar_sorge`) → der Patient wird unruhig; Auswertung:
    „Vor dem Patienten nichts Beunruhigendes sagen“ unter „Verbessern“, ohne Einfluss aufs Urteil.
  - Befundsprache: Sätze an den Patienten („**Ihr** Blutzucker ist in Ordnung“) werden nicht als vage angemerkt –
    die Regel gilt für Kollegen, Teambesprechung und Übergabe.
  - **Orientierung in Teilen** (`orientation:` je wachem Fall: person, ort, zeit, situation, mit `when`): „Wie heißen
    Sie?“ → nur der Name; ohne erkennbaren Teil alle. Ergänzte Teile sind als ENTWURF markiert.
  - **Plaudern** (`plaudern`, nur in der Sie-Form: DOM, Fußball, Beruf, Hobbys …) und `wohnort`: freundlich, aber
    unverbindlich – keine erfundenen Fakten; Fälle können eigene Antworten setzen. In der Du-Form geht es an den Kollegen
    (`nebenbei`: „Erzähl ich dir nach dem Einsatz“).
- **Stille:** 30 s ohne Äußerung → der wache Patient meldet sich einmal je Pause (Fälle: `silence:`).
- **Bewusstlos im Verlauf** (`set: {bewusstlos: true}`): Patientenzeilen werden zu „(keine Reaktion)“.
- **Tod** (`set: {verstorben: true}`) nur, wo er in Minuten realistisch ist (Entscheidung Lea, 21.11.2026). Der Einsatz
  endet, weitere Äußerungen bekommen „(Der Patient ist verstorben.)“, Urteil „Nicht erfüllt“.

### Auswertung (`backend/evaluate.py`, `content/algorithm.yaml`)

- **Checkliste 1. Minute** (wach oder bewusstlos) und im ganzen Fall zusätzlich **xABCDE** inkl. SAMPLER,
  Reevaluation, Übergabe. Status ✅ / ⚠️ / ❌ / – (nicht relevant, z. B. `skip: [waerme]`).
- **Reihenfolge:** tatsächliche Abfolge; was nicht in die längste korrekt geordnete Folge passt, kam „außer der Reihe“.
- **Schlüsselmaßnahmen je Fall** mit `critical`, `within`, `before`, `after` und `phase` (`full` = nur im ganzen Fall).
- **Funkspruch:** beide Rufnamen, auf „Hier …“ gewartet, Patient (Geschlecht, ungefähres Alter), Reaktion/Bewusstsein,
  Verdacht, passende Nachforderung, „kommen“, „… Ende“. „… Ende“ beendet die 1. Minute – außer in Fällen mit
  `funk_early` (zeitkritisch): Dort darf/soll früh gefunkt werden, das ist nicht „außer der Reihe“, die 1. Minute
  endet erst, wenn alle Punkte erledigt sind, und der Kollege schlägt auf Nachfrage früh den Funk vor.
  Bei **offenem Funk** geht alles an die Leitstelle („Verstanden.“), auch ohne „kommen“; eine Meldung in mehreren
  Stücken wird zusammen ausgewertet. „RTW kommt, verstanden“ und die Nachforderung gibt es nur bei einer Anforderung
  („wir brauchen / benötigen / bitte / einmal RTW“), nicht bei einer Erwähnung („RTW ist schon alarmiert“).
  Nach „… Ende“ ohne Ende der 1. Minute (früher Funk, ganzer Fall) sagt der Kollege „Gut. Dann machen wir mit der
  Untersuchung weiter.“; ein zweites „Ende“ → „Der Funkspruch ist schon beendet.“ Rufnamen werden unscharf erkannt
  (ohne Vokale, f = v: „Eva T1“, „Efau Tee eins“ = EVT1; „evtl.“/„eventuell“ = EVT), „End“ gilt wie „Ende“.
  Beim **Vorlesen** buchstabiert die App Kürzel im Rufnamen („EVT1“ → „E Fau Te 1“) und einige Abkürzungen (RTW,
  DRK, AED, HWS, SHT, GCS, EKG …; NEF bleibt ein Wort), „RotkreuzHamburg“ → „Rotkreuz Hamburg“ (`forSpeech` in app.js).
  **Nachforderung im Verlauf:** Ein zweiter Funkspruch („… zusätzlich einen NEF“) zählt mit. Ereignisse können
  `request: [NEF]` setzen – ab dann wird der NEF erwartet („NEF nach der Verschlechterung nicht nachgefordert“),
  vorher ist er optional. Gesetzt bei Bewusstlosigkeit bzw. ernsten Atemproblemen in Bolus, Hypo, Seitenlage,
  Elbstrand, Krampf, Alkohol, Pyro-Asthma und Schlaganfall. Der Rettungsdienst kommt weiter ~8 min nach der ersten
  Nachforderung (RTW und NEF zusammen). Ein klarer Satz an jemanden vor Ort („ich …“, „Sie …“, „Kollege …“) ohne Funkbegriffe verlässt den
  Funk wieder (Berichtsformen wie „Tourniquet angelegt“ bleiben Teil der Meldung);
  die Leitstelle mahnt dann „EVT1 von RotkreuzHamburg, bitte Funkdisziplin, beenden Sie das Gespräch.“ (in der
  Auswertung angemerkt, „EVT1 Ende“ danach geht noch).
- **Teambesprechung** (an den Kollegen, mehrteilig): beginnt mit „Teambesprechung“ / „Verdacht …“ / „kurz
  zusammengefasst“; der Kollege bestätigt jeden Teil („Ja.“, „Verstanden.“, „Okay.“, „So korrekt.“), während der
  Besprechung wird nichts ausgeführt („wir brauchen RTW“ ist keine Nachforderung). Abschluss mit „Siehst du das auch
  so?“ und Varianten – Regex `TEAM_CLOSE` plus Embedding des letzten Teilsatzes gegen `team_close` in
  `algorithm.yaml` (Schwelle 0,6, Abstand 0,08 zu Aussagesätzen; gemessen: Aussagen ≤ 0,40). Verlassen auch per Funk
  oder Satz an den Patienten („Hallo …“, „Haben Sie …“, „Ich messe …“). Auswertung: Patient, Reaktion, Verdacht,
  Nachforderung, Abschlussfrage (`team_talk`).
- **Übergabe** (ganzer Fall): nach dem Eintreffen des Rettungsdienstes mehrteilig („(nickt)“ je Teil), Abschluss mit
  „Habt ihr noch Fragen?“ / „Das wär's“ / „Übernehmt ihr?“ oder 15 s Stille → „Danke, wir übernehmen.“ Während der
  Übergabe werden keine Maßnahmen ausgeführt. Geprüft werden die gemeinsamen Bausteine von **ISOBAR** und
  **SINNHAFT** (`handover` in `algorithm.yaml`): Patient, Ereignis, Befunde (mind. 2), Anamnese, Maßnahmen,
  Einschätzung/Verdacht, Rückfragen/Verantwortung. Ob die genannten Werte stimmen, wird (noch) nicht geprüft.
- **Warnzeichen:** Wurde auf ein Ereignis (z. B. „Mir wird kalt“) rechtzeitig reagiert? Zählt nicht ins Urteil,
  steht aber oben bei „Verbessern“.
- **Befundsprache:** Mitgeteilte Befunde nur als „normal/ok/passt“ werden angemerkt (Regex + Embeddings mit
  maskiertem Themenwort).
- **„Worauf es in diesem Fall ankommt“** (`debrief_notes`) erscheint nach der Auswertung, nie vorher.

### Spicker und Musterlösungen

- **Spicker** (`public/spicker.html`, statisch): 1. Minute, xABCDE, Betreuung, Notarzt-Indikation, Sätze, Teambesprechung,
  Funk, Übergabe, häufige Fehler. Die Beispielsätze unter „Sätze, die funktionieren“ sind in `tests/regressions.yaml` abgesichert.
- **Musterlösungen** (`public/loesungen.html`, `content/solutions/`, `backend/solutions.py`, `/api/solutions`): je Fall ein
  „Erfüllt“-Lauf bis zur Übergabe, Antworten durch Nachspielen erzeugt. Verraten bewusst die verborgenen Befunde (Spoiler,
  zugeklappt); in der App erst nach der Auswertung verlinkt (neuer Tab). Siehe `content/README.md`.

## Fachliche Regeln aus der Praxis

Diese Punkte kamen aus Rückmeldungen einer erfahrenen Sanitäterin und sind in Inhalten und Tests verankert.
Bitte nicht „wegoptimieren“ – im Zweifel nachfragen.

**Allgemein**

- **Befunde konkret benennen**, nicht „normal“: „Puls regelmäßig, gut/schlecht/nicht tastbar“, „Puls schnell“,
  „Rekap unter 2 s“ / „Rekap verzögert“. Die Fälle selbst formulieren ihre Befunde genauso.
- **Fragen sind keine Befunde:** „Puls?“, „Rekap?“ fragen Werte ab – das ist richtig und wird nicht angemerkt.
  „Normale Atmung“ bei der Atemkontrolle Bewusstloser ist der Begriff des Algorithmus und auch in Ordnung.
- **Atmung beurteilen ≠ Patienten fragen:** „Atmung?“ liefert einen Befund (Frequenz, Atemarbeit, Geräusche);
  „Bekommen Sie gut Luft?“ beantwortet der Patient.
- **Atemwege freimachen = Kopf überstrecken, Kinn anheben** – auch bei Verdacht auf HWS-Verletzung. Der
  Esmarch-Handgriff wird im Sanitätskurs nicht mehr gelehrt (zu kompliziert in der Stresssituation; Rückmeldung Lea,
  01.12.2026) und soll in Musterlösungen und Auswertung nicht verlangt werden.
- **Neurologie in der 1. Minute = nur „Reaktion angemessen?“.** Fällt schon beim ersten „Hallo“ auf. In
  **Teambesprechung und Funkspruch** wird sie nur genannt, wenn sie **auffällig** ist (Fall: `reaction: abnormal`,
  Bewusstlose immer) – sonst ⚠️ dort. Eine unauffällige Reaktion („wach, reagiert angemessen“) muss nicht genannt werden
  (Rückmeldung Lea, 22.11.2026, nach Recherche „10 für 10“: Problem, Fakten, Plan, Verteilen – keine Befundliste).
  Auch im Funk nur Auffälliges; bei Zustandsänderung (bewusstlos, reanimationspflichtig) erneut funken. Kein eigener Schritt für die Reihenfolge.
  **Orientierung** (Name, Ort, Tag) und **BE-FAST** gehören ins **D** des ABCDE (nur bei Ansprechbaren).
- **Zeitkritische Fälle** (Schlaganfall, Reanimation, Asthma/Pyro-Asthma, Kettensäge, Polytrauma): Funkspruch so früh
  wie möglich, mit den kritischen Problemen.
- **Die 1. Minute ist nur ein erstes Bild:** kurz schauen, fragen, tasten (Puls nicht zählen), nichts messen.
  SpO2, RR, BZ, GCS, Atemfrequenz und Co. kommen erst in den Buchstaben des ABCDE (Rückmeldung Lea, 22.11.2026).
- **Teambesprechung kurz halten:** nur Probleme (auffällige Befunde) und Verdachtsdiagnose nennen, nicht alles
  aufzählen, was in der Norm ist (Rückmeldung Lea, 22.11.2026). Patient, Reaktion und Nachforderung gehören trotzdem dazu.
- **Alter:** ungefähr reicht („älterer Mann“, „Mitte vierzig“); die Lagebeschreibung gibt es her.
- **SAMPLER** (Symptome, Allergien, Medikamente, Patientenvorgeschichte, Letzte Mahlzeit/Stuhlgang, Ereignis,
  Risikofaktoren) gehört ins **E** des ABCDE, **nicht** in die 1. Minute – z. B. „Blutverdünner erfragt“ ist `phase: full`.
- **Wärmeerhalt** nur, wo jemand auskühlen kann (Kälte, Nässe, Schock, Boden – auch im Sommer auf feuchtem Sand).
  Nicht bei wachen Patient:innen im Warmen (Restaurant, Wohnung) und **nicht während einer HLW**.
- **Der Kollege** führt aus, was man ansagt („Kollege, verbinde die Wunde“) – er reicht nicht nur Material.
  Fachliche Tipps gibt er **nur auf Nachfrage** (Entscheidung Lea, 21.11.2026: im echten Einsatz hilft man sich auch),
  ungefragt nie. Delegieren zählt in der Auswertung wie Selbermachen.
- **Material:** Auf den Rucksäcken sind Kühlpacks (Verbrennungen aber mit Wasser von etwa 20 °C kühlen).
- **Verbrennungen kühlen** (DRK-Lehrbuch, Lea 01.12.2026): nur kleinflächige Verbrennungen (unter 5 % KOF)
  kurzzeitig mit Wasser von etwa 20 °C kühlen (Lea, 02.12.2026) – größere gar nicht (Auskühlung). Nicht das ERC-Vorgehen (≥ 20 min kühles Wasser).

**Reanimation**

- **Ablauf zu zweit** (Rückmeldung Lea, 22.11.2026): Person bewusstlos aufgefunden → einer funkt („RotkreuzHamburg
  von EVT1, kommen“ – „Person bewusstlos“), der andere macht Atemwege frei und prüft die Atmung, sagt „keine Atmung“ und
  drückt. Dann per Funk: „Keine Atmung. Reanimation.“ → Leitstelle: „Verstanden, RTW und NEF kommen.“ (ohne eigene
  Anforderung, ohne „kommen“/„… Ende“). Absprachen vor Ort bei offenem Funk sind dann erlaubt, keine Funkdisziplin-Mahnung.
- **Während der HLW gibt es kein xABCDE und keine Anamnese:** Einer drückt und zählt, der andere beatmet und baut
  zwischendurch an. **Nach jedem Schock tauschen die Rollen** (Flag `kollege_drueckt`, Rückmeldung Lea, 01.12.2026):
  Hat der Kollege beatmet, übernimmt er das Drücken von selbst; hat er gedrückt, ruft er „Wechsel – du drückst!“ und
  du übernimmst (wer dann zählt, drückt). Schlüsselmaßnahme „Helferwechsel bei jeder Analyse“ (`each_analysis`, auch
  die automatischen Wechsel zählen). Im Fall sind A–E, SAMPLER und
  Reevaluation ausgeblendet. **Das x bleibt:** Eine kritische Blutung wird immer gestillt, auch bei HLW. Sauerstoff kommt beim nächsten Beatmungsdurchlauf an den Beutel.

- **HLW nur bei Bewusstlosigkeit ohne normale Atmung** (Rückmeldung Lea, 22.11.2026). Sonst stoppt der Kollege
  („Stopp! Ansprechbar und atmet …“ bzw. „Da ist noch normale Atmung …“), die HLW zählt nicht, und die Auswertung ist
  „Nicht erfüllt“. Indikation (`engine.cpr_indicated`): Fall `breathing: abnormal` oder Flag `kreislaufstillstand` bzw.
  `keine_normale_atmung`. **Fälle, in denen jemand im Verlauf Schnappatmung bekommt, müssen eines dieser Flags setzen**
  (Asthma, Pyro-Asthma, Bolus bei Bewusstlosigkeit, Kettensäge); dann antworten auch Atemkontrolle und Puls passend.

- **Kein ROSC.** Es wird durchreanimiert, bis RTW + NEF übernehmen (die haben z. B. Adrenalin). Ohne Nachforderung
  kommt niemand.
- **Der Kollege fragt nicht** nach Druckpunkt/Tiefe/Frequenz – er geht davon aus, dass es sitzt. **Wer nicht drückt,
  baut an:** **AED → Beatmung (Beutel + Maske, Raumluft) → Absaugbereitschaft → Sauerstoff → ggf. Guedel-Tubus**.
  Der Kollege macht das von selbst, solange er nicht drückt („Absaugbereitschaft hergestellt“); drückt er, musst du es
  ansagen („Ich klebe die Elektroden“, „Ich mache Beutel und Maske fertig“), sonst passiert nichts. Der AED analysiert,
  sobald die Elektroden kleben, dann alle 2 Minuten.
- **Übergabe bei laufender Reanimation:** Der Rettungsdienst sagt „Drückt bitte während der Übergabe weiter. Was habt
  ihr?“ – kurz: „Bewusstlos, laufende Reanimation, 4 Schocks abgegeben.“ Geprüft werden nur „laufende Reanimation“ und
  „Anzahl der Schocks“ (`only: cpr` in `algorithm.yaml`). Kein „kein Puls“ (Pulskontrolle gehört nicht zur
  Basisreanimation), keine Rhythmus-Diagnose (der AED sagt nur „Schock empfohlen“).
- **AED-Ansagen:** „Patient nicht berühren! Herzrhythmus wird analysiert …“ – dann „Schock empfohlen. Blinkende
  Taste drücken.“ (oder „Kein Schock empfohlen“). Darauf **„Schock! Alle weg!“** – ein Kommando, die Warnung in
  derselben Äußerung ist rechtzeitig. Alle 2 Minuten neu.
- **Wer drückt, zählt laut** – Pflicht, sobald beatmet werden kann. Kurzform „… 10 … 20 … 5, 6, 7, 8, 9, 30“
  oder „28, 29, 30“; dann 2 Beatmungen durch den Kollegen.

**Einzelne Fälle**

- **Kettensäge / starke Blutung:** **beide Wege gelten** (Entscheidung Lea, 01.12.2026): schrittweise nach DRK-Lehre –
  zuerst abdrücken und Druckverband, Tourniquet, wenn es nicht anders geht (hier: Druckverband blutet nach 20 s durch) –
  oder bei spritzender Extremitätenblutung sofort das Tourniquet (ERC, PHTLS, S3 Polytrauma). Keiner der beiden Wege
  gibt Abzug. Schocklage bleibt hier erwartet (Schnittwunde ohne Hinweis auf Fraktur); Beine hoch nicht bei Verdacht auf
  Fraktur am Bein, Becken- oder Wirbelsäulenverletzung. Eigene Intents `abdruecken`, `druckverband`, `tourniquet`
  (alle `implies: blutung_stillen`). Die **Uhrzeit wird auf das Tourniquet geschrieben** („Schreib die Uhrzeit aufs
  Tourniquet“ → Kollege: „10:47“) und gehört in die Übergabe (Baustein mit `if_intent: tourniquet`).
- **Fact-Check vom 30.11.2026, entschieden mit Lea am 01.12.2026:**
  - **Nasenbluten:** Vorbeugen (Aspirationsschutz) hat Vorrang vor einer HWS-Stabilisierung, beides zusammen geht nicht
    (`skip: [hws]`). Erwartet: Nasenflügel zusammendrücken; Kühlpack im Nacken geht, ist aber kein Muss.
  - **Sturz Fahrgeschäft:** erst x, dann der frühe Funk; Thorax im B ansehen und abtasten (`thorax`); bei
    Spannungspneu (gestaute Halsvenen) Nachmeldung an die Leitstelle.
  - **Pyro-Brand:** etwa 2–3 % KOF; Heiserkeit nach Funken ins Gesicht = Verdacht auf Inhalationstrauma → NEF Pflicht.
  - **Asthma** (Wohnung und Pyro-Rauch): NEF in beiden Fällen Pflicht.
  - **Unterkühlung:** Temperatur messen geht, wird aber nicht erwartet – in Altona und Mitte gibt es keine Thermometer
    auf den Rucksäcken.
  - **Kühlen bei Verbrennungen:** nach DRK-Lehrbuch nur unter 5 % KOF und kurzzeitig (siehe „Allgemein“).
- **Schlaganfall (Entwurf, gegenlesen):** Herr Brandt (72), Supermarkt, Symptombeginn 10:42 (Ehefrau weiß es genau).
  Früher Funk mit Verdacht Schlaganfall als kritische Schlüsselmaßnahme `within: 90`; BZ als Hypo-Ausschluss.
- **Komplexe Fallbeispiele (Entwurf, gegenlesen, 01.12.2026):** eigene Gruppe mit Fällen, deren erster Eindruck
  in die Irre führt. Titel, Teaser und Fall-ID verraten die Diagnose nicht. Maßstab (Lea): Die San muss die Diagnose
  nicht kennen (steht nicht im San-Buch), sondern erkennen, dass es kein harmloser Fall ist, und nach ABCDE handeln.
  Die Diagnose steht nur als „Hintergrund für Neugierige“ in der Auswertung; Hinweise darauf sind nie Pflicht.
  - **Atemnot am Weihnachtsmarkt** (`k-atemnot`, Übungsfall aus dem San-Kurs, dahinter eine Lungenembolie): wirkt wie
    eine Panikattacke, aber SpO2 89 % → B-Problem, Sauerstoff, nicht laufen lassen, Notarzt. Die
    Hyperventilationsmaske lehnt der Kollege ab (`rueckatmung`, zählt nicht).
  - **„Aua, mein Rücken“** (`k-ruecken`, dahinter eine Aortendissektion): Den reißenden, wandernden Schmerz hört nur,
    wer nach dem Schmerz fragt (`schmerz_beschreiben`) → C-Problem mit Schockgefahr, absolute Ruhe, Notarzt.
    „Blutdruck“ misst nur rechts; `rr_beidseits` zeigt die Differenz, ist aber keine Pflicht.
  - **Gestürzter Motorradfahrer** (`k-motorrad`, dahinter ein Schlaganfall als Unfallursache): bewusstlos in Bauchlage,
    Helm auf, Motor läuft. Absichern/Zündung aus → achsengerecht drehen (`drehen`, Zeuge hilft am Becken) → Helm zu
    zweit ab (`helm_abnehmen`; „ich halte den Kopf“ gehört dazu und bindet nicht) → Atemwege, Atemkontrolle,
    Seitenlage. Vorher lehnt der Fall Atemkontrolle, Atemwege und Seitenlage ab. Im D: rechts schlaff, Mundwinkel
    hängt; „ohne zu bremsen umgekippt“ gehört in Funk und Übergabe. Offen (Lea): Schaufeltrage/Vakuummatratze vom Wagen
    und eine zweite Streife als Verstärkung nachfordern.
- **Weitere komplexe Fälle (Entwurf, 02.12.2026):**
  - **Kribbeln und Atemnot im Stadion** (`k-kribbeln`): echte Hyperventilation als Gegenstück zur Atemnot am
    Weihnachtsmarkt. Erst Sättigung (99 %), dann beruhigen, Atemanweisung, Hyperventilationsmaske, Behandlungsraum.
    RTW nur optional (offen: darf man ohne Nachforderung betreuen?).
  - **Kopfschmerzen am Imbisswagen** (`k-imbiss`, CO): Gasheizer im geschlossenen Wagen, zwei Betroffene, Rauchmelder
    still. Nicht hinein (`reingehen` – Lukas hält dich zurück), Feuerwehr nachfordern (trifft über
    `since: angefordert_feuerwehr` ein), Sauerstoff hochdosiert, SpO2 trügerisch.
  - **Nach der Schlägerei auf dem Kiez** (`k-kiez`): „der ist nur voll“, kurz bewusstlos, nach 3 min Eintrübung,
    nach 5 min rechte Pupille weit (NEF nötig), nach 7 min bewusstlos. Pupillen prüfen und wiederholen.
  - **Schwindel im Kassenhäuschen** (`k-herz`): kardiogener Schock bei einer Frau mit untypischen Beschwerden
    (Übelkeit, Oberbauch, Kiefer). Schocklage ist die Falle (30-s-Regel), Oberkörper hoch, O2, NEF früh.
  - **Behandlungsraum** (`behandlungsraum`): DOM- und Millerntor-Fälle haben `behandlungsraum_da`. Antwort je Fall,
    bei „Hexenschuss“ und Herz abgelehnt (nicht laufen lassen).
  - Patientinnen: Lea fand die App zu männerlastig (19 von 25). Motorrad, CO-Imbiss und Herz haben jetzt eine Patientin;
    bestehende, schon vertonte Fälle bleiben vorerst.
- **Zufall, Entlassen, Streife (Lea, 02.12.2026, Entwurf):**
  - **Zufall pro Durchlauf** (`backend/variation.py`): Der Browser würfelt beim Fallstart einen Seed. Gewürfelte Flags
    im Fall (`random: {begleitung: [true, false]}`, bisher nur Hyperventilation). Vitalwerte in Befund-Zeilen um eine
    Stufe verschoben (Puls ±6, RR ±8/5, SpO2 ±1, AF ±2, BZ ±8) – alle drei Fassungen werden vertont. SpO2 steigt unter
    Sauerstoff langsam (`trend`), wo Sauerstoff richtig ist (beide Asthma-Fälle, Sturz Fahrgeschäft, Atemnot am
    Weihnachtsmarkt, Herz). Seed 0 (Tests, Lösungen): kein Zufall.
  - **Vor Ort entlassen** (`entlassen`): beendet den Fall statt der Übergabe. Bewertet werden Meldung an die
    Einsatzleitung (Funk mit „entlassen“), Aufklärung mit Hinweisen, Dokumentation (`dokumentation`) und Einweisung der
    Begleitperson (`begleitung_einweisen`). Ohne Begleitung lehnt Lukas ab, dann ist ein RTW Pflicht (`request: if:`).
  - **Streife:** „Streife“ allein, „zweiter Trupp“, „Verstärkung“ = eigener San-Trupp (nie überflüssig);
    „Polizei(streife)“ = Polizei.
  - **Gestoppte gefährliche Versuche** (`mistake:` an einer Variante): „Vermeiden: …“ ganz oben unter „Verbessern“ und
    im Verlauf, das Urteil bleibt.
  - **Atemnot am Weihnachtsmarkt:** ohne Nachforderung nach 7 min Kreislaufstillstand, dann HLW (Lea).
- **Trupp mit Namen, ausgewürfelt (Lea, 01./02.12.2026):** Wer mitkommt, würfelt jeder Durchlauf aus dem Seed
  (`voices.yaml` `team:`, `variation.team`): als Kollegin/Kollege (San) **Lukas, Sarah oder Noa**, in Fällen mit
  `team: 3` als dritte Person (Ersthilfe) **Tim, Fiona oder Robyn**. Noa und Robyn sind nichtbinär: in Texten der
  Name statt Pronomen, Stimmen androgyn beschrieben. Seed 0 (Tests, Musterlösungen) = Lukas und Tim. Intern bleiben
  die Rollen `Kollege` und `Helfer`; Namen in Fall-Texten als `{kollege}`/`{helfer}`. Jeder Name wird erkannt
  („Sarah, …“, „Robin, …“ wie „Kollege, …“), auch wenn heute jemand anderes dabei ist. Jede Person hat eine eigene
  Stimme, deshalb wird jeder Satz der Rolle in allen drei Stimmen vertont, Lukas' Clips bleiben gültig. Die Einleitung
  holt das Team über `GET /api/team?seed=`. Die dritte Person kann den Kopf halten (dann gebunden), holt Material vom
  Wagen (`helfer_weg`, ca. 2 min) und macht keine HLW; ohne `team: 3`: „Heute sind wir nur zu zweit.“ Motorradfall:
  dritte Person am Becken beim Drehen, holt Schaufeltrage und Vakuummatratze, dann zu dritt in Seitenlage auf die
  Vakuummatratze (`vakuummatratze_holen`, `umlagern`, Entwurf).
- **Ungünstige Lagerung (Lea, 01.12.2026, Entwurf):** Schocklage bei Atemnot (Asthma, Pyro-Asthma, Atemnot am
  Weihnachtsmarkt), beim Schlaganfall (Schluckstörung) und bei Bewusstlosen mit normaler Atmung wird ausgeführt, der
  Patient meldet sich aber sofort. Wer innerhalb von 30 s umlagert (Oberkörper hoch bzw. Seitenlage), hat nichts falsch
  gemacht; sonst verschlechtert er sich (Warnzeichen „Ungünstige Lagerung korrigiert“, 20 s Reaktionszeit). Umsetzung
  ohne Engine-Änderung: Flag `flach`, Ereignis `since: schocklage` mit `expect`.
- **Sturz auf nasser Treppe:** Herr Petersen will nach Hause → Aufklärung (Kopfanprall unter Blutverdünner). Kennt
  man den Blutverdünner, willigt er sofort ein, sonst beim zweiten Anlauf.
- **Bolus:** Husten kann im Einzelfall noch möglich sein – „zum Husten auffordern“ bleibt eine (nicht kritische)
  Schlüsselmaßnahme. Eine Änderung in die andere Richtung wurde bewusst zurückgenommen.

## Wichtige Entscheidungen

| Entscheidung                                       | Warum                                                                                                                                                                                    |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Netlify-Funktion → Python-Backend (FastAPI)        | eigener Server, lokale Modelle, verborgene Fakten bleiben serverseitig                                                                                                                   |
| Kein LLM-Rollenspiel, sondern Expertensystem       | kleine lokale Modelle (Qwen 0.5B/1.5B) hielten das Format nicht und waren auf CPU zu langsam (~50 s/Antwort)                                                                             |
| KI-Bewertung am Ende gebaut – und wieder ausgebaut | kostete Geld und brauchte deshalb Login; die regelbasierte Auswertung reicht. **Keine LLM-Aufrufe und keinen Login wieder einführen**; Auswertung stattdessen mit Heuristiken verbessern |
| Regex vor Embeddings, Abstand + Smalltalk-Gruppe   | Embeddings rieten bei kurzen Sätzen („ich taste sie ab“ → Blutzucker)                                                                                                                    |
| Themenwort maskieren bei der Befundsprache         | sonst verglich das Modell „Puls“ mit „Puls“ statt „ist im Rahmen“ mit „gut tastbar“                                                                                                      |
| Statische Dateien mit `Cache-Control: no-cache`    | der Service Worker lieferte sonst alte CSS/JS aus                                                                                                                                        |
| Barrierefreiheit                                   | semantisches HTML (fieldset/legend, h1–h3, Listen, `role="log"`/`status`), natives `<dialog>`, Fokusring bei Tastatur immer sichtbar, Fokus-Management, reduzierte Bewegung              |

## Arbeiten am Projekt

```sh
uv sync
uv run uvicorn backend.main:app --reload --reload-include '*.yaml'   # YAML-Änderungen ohne Neustart
uv run pytest                        # alles (~15 s, mit Embedding-Modell)
INTENT_EMBEDDINGS=0 uv run pytest    # schnell, nur Regex
```

- **Gemeldeter Fehler → Regressionstest** in [tests/regressions.yaml](tests/regressions.yaml): Satz, erwartete und
  verbotene Intents, erwartete Antwort. Läuft mit Regex und mit Embeddings.
- **Fälle ändern** = nur YAML, siehe [content/README.md](content/README.md). Die Tests prüfen Struktur, Abdeckung
  aller Intents je Fall und typische Abläufe.
- Wird ein Satz falsch verstanden: im Browser unter F12 → Netzwerk → `turn` zeigt `intents`, was erkannt wurde.
- Oberfläche, Inhalte und Doku sind auf Deutsch; Commit-Nachrichten auf Englisch.

### Hinweise für Claude-Sessions

- **Nie auf `main` pushen**; auf Feature-Branches arbeiten. Commits nur, wenn darum gebeten wird.
- **Mehrere Sessions arbeiten parallel** am Repo. Vor dem Commit `git status` lesen und **nur eigene Änderungen**
  committen.
- Den aktuellen Stand aus den Dateien lesen, nicht aus Erinnerung – Inhalte ändern sich oft.
- Fachliche Änderungen (Abläufe, Befunde, was „richtig“ ist) mit Lea abstimmen; die Regeln oben sind Praxiswissen.
- Keine Befunde erfinden, keine ungefragten Hinweise während des Einsatzes; Tipps nur auf Nachfrage (abschaltbar).
- Beim Ausprobieren im Browser: Chromium/Chrome headless + Playwright (`uv run --with playwright …`) funktioniert;
  Skripte von CDNs laden ist hier nicht erlaubt.

## Offene Punkte

- **Echte Sprachdaten fehlen.** Getestet wurde mit getippten bzw. ausgedachten Sätzen; was die Spracherkennung
  liefert (z. B. beim Zählen bis 30), ist ungeprüft. Idee: Durchläufe mit Einwilligung protokollieren und
  falsch erkannte Sätze in `regressions.yaml` übernehmen.
- **Bekannte Grenzfälle** (als `xfail` markiert): „Puls fühlt sich gut an“ (Befundsprache), „Können Sie das bitte
  halten“ (landet bei „nicht aufstehen“).
- **Fachlich gegenlesen:** Komplexe Fallbeispiele (Befunde, Eskalation, Schlüsselmaßnahmen; Satz des Kollegen zur
  Hyperventilationsmaske); Schlaganfall-Fall (Befunde, Zeitziel 90 s, ob Symptombeginn in die 1. Minute gehört);
  ab wann der Kollege in den `funk_early`-Fällen den Funk vorschlägt; Atembefunde (`atmung_beurteilen`) aller Fälle; Phase von Sauerstoffgabe und Kühlen
  (derzeit „ganzer Fall“); Decke bei „Verwirrte Person“ und „Pyro-Rauch“ (derzeit gefordert).
- Erzählte Handlungen sagen immer „Patient …“, auch bei Patientinnen.
