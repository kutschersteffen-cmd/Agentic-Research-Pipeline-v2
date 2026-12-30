# Übergabe an das ARPv2-Projekt: Zweig `ux/alles`

Stand: 29. Dezember 2026. Repo: `kutschersteffen-cmd/Agentic-Research-Pipeline-v2`
Zweig: `ux/alles`, abgezweigt von `main` bei `55595e492`. Kein PR. Probeweise mit `main` bei `67e26ad47` zusammengeführt: kein Konflikt. Die Tests liefen auf diesem neueren `main` noch nicht.

    git fetch origin && git switch ux/alles

`ux/alles` ersetzt `ux/rueckmeldungen` und `feat/originalseite`.

Steffen hat den Prototyp mit allen markierten Änderungen am 29. Dezember gesehen und für gut befunden: https://claude.ai/artifact/GUZak3V6Y1HLTKT6cgkW2U (privat). Eine Freigabe zum Mergen ist das nicht.

## Reihenfolge

1. PR #1312 zuerst nach `main`. Er hat denselben Inhalt wie Commit 1.
2. Dann `ux/alles` auf das neue `main` setzen, Commit 1 entfällt dabei weitgehend. Commit 4 ersetzt die Anzeige `RunningNow` aus #1312 durch die Insel (`RunIsland`).
3. Danach kleine PRs, ein Punkt je PR, wie `AGENTS.md` es verlangt. Vorschlag: Originalseite, Leiste, Insel (Commit 4 und 5), Halten, Inbox, Agent, Engagements, Portfolios. `DESIGN.md` jeweils mit dem Teil, den es beschreibt.

Diese Reihenfolge ist ein Vorschlag, Steffen hat sie nicht ausdrücklich bestätigt.

## Was drin ist

| Commit | Inhalt |
|---|---|
| 1 `821f842f9` | Was läuft, was endete, was neu ist. Ein Copy-Knopf. „Saved“ nur solange es stimmt |
| 2 `4387cc8f6` | Seite des Originaldokuments hinter jeder Quelle, `/api/originals/{kind}/{ref}` |
| 3 `3d1b4edc6` | Leiste nur mit Symbolen, Name bei Maus und Tastatur. Geräte ohne Maus behalten die Namen |
| 4 `68ea197ba` | Steffens Auswahl (Insel, Halten, Seite, Vergleich, Umbauen, Balken, Sammeln) und die 17 gemerkten Macro-Ideen |
| 5 `5a2221a96` | Insel verdeckt weder „Hold to approve“ noch am Telefon die Antwort des Agenten |

## Die 17 Macro-Ideen in ARPv2

| Idee | Wo | Anders als im Prototyp |
|---|---|---|
| Lebendige Links | Agent: Unternehmen mit offenem Engagement | Zeigt Stufe und Leitung. Aufgaben mit Priorität gibt es in ARPv2 nicht |
| Schritte in einer Zeile | Agent, über der Antwort | |
| Nach Zeit gruppiert | Inbox, Done, Recent runs | Überschriften erst ab zwei Gruppen |
| Wichtiges und Rest | Inbox: „For you“ und neuer Reiter „Recent runs“ | |
| Durch Filter verdeckt | Engagements, Companies, Portfolios, Holdings | Nicht bei Listen, die der Server filtert |
| Platzhalter nach 0,15 s | `RowsLoading` | Weicht von der alten Regel „nur Rad“ ab, `DESIGN.md` ist angepasst |
| In der Zeile ändern | Engagements: Leitung, mit Undo | Wird als Übergabe gespeichert. Undo ist eine zweite Übergabe |
| Regeltabelle | `DESIGN.md`, „Which component for what“ | Noch nicht vom Code geprüft |
| Liste oder Board | Engagements | Nicht ziehbar: Die Stufe folgt aus den erfassten Kontakten |
| Unternehmen mit @ | Eingabefeld des Agenten | |
| Freigabe am Original | Agent: neuer Wert blass, bis er freigegeben ist | |
| Vorher und jetzt | Inbox, wo der Server beide Werte liefert | |
| An ARP geben | Inbox: „Ask ARP about this“ im Teil | Kommentare unter Kollegen gibt es in ARPv2 nicht |
| Ring | Recent runs | |
| Kopieren ohne Meldung | `CopyButton` | |
| Blatt von unten | `Select` und `Menu` auf dem Telefon | |
| Suche und Befehle | Findet jetzt auch Inbox-Aufgaben | |

Von Macro (AGPL-3.0) wurden nur Ideen übernommen, kein Code.

## Geprüft

- 2742 Vitest-Tests und 498 Node-Tests grün. `argusMeridianWorkbench` fällt nur, wenn während `npm test` eine echte API auf Port 8000 läuft. Einzeln ohne API: 32 von 32.
- Typprüfung, `oxlint` und `ruff` ohne Fehler. `gen:api` ändert nichts.
- Browser-Tests vor dem letzten Zusammenführen mit `main`: 231 grün, 3 rot. Zwei davon klickten das alte „Release“, sie sind angepasst und grün. Der dritte braucht Deno, das fehlte in der Umgebung.
- Nach dem Zusammenführen liefen vier Browser-Testdateien. Ein Test fiel einmal (`open_edit_form … same key`), der Server lief da noch mit altem Code. Danach dreimal grün auf frischem Stand.
- `tests/e2e/journeys/test_journeys.py`: scheitert hier auf `main` und auf `ux/alles` an denselben Schritten, es fehlen Testdaten. `test_routes.py` ist nicht durchgelaufen. Bitte beides in der CI ansehen.
- Backend: `test_originals.py` grün. Die übrigen 382 betroffenen Tests liefen für Commit 2 auf dem älteren `main`.
- Angesehen: Inbox, Engagements und Agent in hell, dunkel und bei 390 px. Engagements, Läufe und Chat mit erfundenen Daten.
- Balken, Vergleich, Sammeln, Umbauen und Originalseite: im markierten Prototyp angesehen, das ist die gebaute App mit erfundenen Daten. Mit echten Daten noch nicht.

## Bewusst geänderte Tests

- „Release“ heißt jetzt „Hold to release“: `CaseStudies`, `GreenBondsImpact`, `ProxyUsaProject`, `dataRelease`, `schemaWorkbenchTest`, `schemaWorkbenchFormula`, `e2e/test_argus_showcase_fixes`, `e2e/test_schema_workbench`. Hilfe: `tests/hold.ts`.
- Eigene Auswahlliste oder Balken statt `<select>`: `portfolioList` (AC-28), `analyticsPage` (AC-51, AC-54).
- Leiste 52 statt 84 px: `e2e/test_app_smoke` (zwei Stellen).
- `inboxHome`: Die Zeilenhilfe zählt die Zeit-Überschriften nicht mit. `feedback`: Insel statt „Running now“.
- Für Commit 2: `ArgusSource` AC-27, zwei Tests in `CompanyLedger`.

Verdeckte Tests, die auf „Release“, 84 px oder native Auswahllisten warten, werden aus denselben Gründen fallen.

## Offen

1. Die Insel kann noch keine Fragen stellen: Ein Lauf kennt keinen Zustand „wartet auf Antwort“. Braucht Backend und Spec.
2. Regeltabelle durch einen Test absichern.
3. Rund 100 Dateien mit nativen Auswahllisten.
4. Webseiten, die die Taxonomie-Recherche gelesen hat, speichern (nach Rechteprüfung).
5. Word und Excel haben keine Originalseite. Der DocViewer in Transition nutzt noch den PDF-Betrachter des Browsers.
6. Undo in der Zeile der Inbox nach „All done“ (freigegeben, noch nicht gebaut).
