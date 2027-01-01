# ADR-001: Metadaten je Lauf in SQLite

**Status:** Angenommen und umgesetzt (Layout 28), 01.01.2027
**Datum:** 31.12.2026
**Entscheidung durch:** Betreiber des Dashboards

## Kontext

Die Rohwerte liegen seit Layout 14 (QDS) und Layout 27 (n-1) in Parquet, siehe [STORAGE.md](STORAGE.md). Das bleibt so.
Offen ist, was in SQLite übrig bleibt: Vier Tabellen wiederholen für jeden Lauf bzw. jedes Ergebnis dieselben Stammdaten
mit 64 Zeichen langen Element-IDs und 32 Zeichen langen Lauf-IDs.

Gemessen an `network-stress-30000-year` (30.000 Betriebsmittel, 7 QDS-Läufe, 12 n-1-Ergebnisse):

| Tabelle | Zeilen | davon verschieden | Größe mit Indizes |
|---|---:|---:|---:|
| `result_columns` | 671.900 | 44.900 | 242 MB |
| `analysis_series` | 314.300 | 44.900 | 103 MB |
| `analysis_elements` | 210.000 | 30.000 | 71 MB |
| `element_limits` | 208.600 | 29.800 | 49 MB |

Das sind 465 von 672 MB. Die 672 MB enthalten nicht die n-1-Zellen in SQLite (738 MB), die es nur in Dateien vor Layout 27
gibt. Weitere 58 MB belegt `scenario_cells`: rund 10 MB JSON je Szenario.

Zwei Ursachen lassen sich trennen:

1. **Doppelte Schlüssel.** Tabellen mit zusammengesetztem Textschlüssel ohne `WITHOUT ROWID` speichern den Schlüssel zweimal,
   in der Tabelle und im automatischen Index. `analysis_series` hat zusätzlich zwei Indizes mit fast gleichem Inhalt.
2. **Wiederholung je Lauf.** Name, Klasse und Pfad stehen in jedem Lauf erneut.

Außerdem führte kein Schreibpfad `ANALYZE` aus. SQLite wählte deshalb für einzelne Abfragen einen schlechten Plan.

## Entscheidung

**Option B umsetzen und am Ende jedes Imports `ANALYZE` ausführen.** Vorgeschlagen war Option A; der Betreiber hat sich für B
entschieden. Aufbau und Regeln stehen in [DATABASE.md](DATABASE.md#equipment-stored-once-layout-28).

## Optionen

### Option A: gleiche Tabellen, andere Schlüsselablage

- `WITHOUT ROWID` für `analysis_elements`, `element_limits`, `result_columns`, `elements` und `branch_ends`.
- `analysis_series`: `UNIQUE (run_id, element_id, metric_id)` statt `(run_id, metric_id, element_id)`. Der Index
  `analysis_series_element` entfällt, weil der neue Schlüssel ihn abdeckt.

| Kriterium | Bewertung |
|---|---|
| Aufwand | Gering: 7 DDL-Zeilen in drei Dateien |
| Größe | 672 → rund 568 MB (−15 %) |
| Verträglichkeit | Spalten, Namen und Layoutnummer bleiben; bestehende Dateien bleiben unverändert lesbar |

### Option B: Ganzzahlschlüssel, Stammdaten einmal

Betriebsmittel, Läufe, Ergebnisse und Messgrößen erhalten je eine Tabelle mit Ganzzahlschlüssel. Die bisherigen Namen
bleiben als Views bestehen.

| Kriterium | Bewertung |
|---|---|
| Aufwand | Hoch: Import, Archiv, Wiederherstellung, Prüfung, Leser für alte Dateien, neue Layoutnummer |
| Größe | 672 → 247 MB (−63 %) |
| Verträglichkeit | Ältere Dashboards sind für dieses Layout nicht ausgelegt; SQL-Schreibzugriffe auf die alten Namen brechen |

### Option C: nichts ändern

Kein Aufwand. Doppelte Schlüssel und die fehlenden Planerstatistiken bleiben.

## Messung des Prototyps vor der Entscheidung

Median in ms bei wiederholtem Aufruf, alle Varianten mit `ANALYZE`. Alle Varianten lieferten in jeder Abfrage dieselben Zeilen.

| Abfrage | Heute | A | B |
|---|---:|---:|---:|
| Kartenlayout: Reihen und Grenzen eines Laufs | 66 | 55 | 244 |
| Eine Messgröße eines Laufs | 5,4 | 8,5 | 9,8 |
| Alle Elemente eines Laufs | 31 | 27 | 27 |
| Verschiedene Elemente mit Pfad | 149 | 90 | 93 |
| 100 Elemente nach Name | 0,07 | 0,04 | 4,9 |
| Spalten eines n-1-Ergebnisses | 43 | 41 | 65 |
| n-1-Vergleich, Spaltenzuordnung | 44 | 44 | 122 |

- **Schreiben:** Die Metadaten eines Laufs brauchen mit A 0,77 s statt 0,96 s. B wurde nicht gemessen.
- **`ANALYZE`** dauert 0,3 bis 0,4 s (`analysis_limit=1000`). Im heutigen Schema fallen damit „Messgrößen eines Elements“ von 3,0
  auf 0,01 ms und „Element nach Name“ von 2,7 auf 0,01 ms.
- **Tests:** Die Backend-Suite lief mit A auf einer Kopie: 657 bestanden, 3 übersprungen, 1 fehlgeschlagen. Der Fehlschlag
  verlangt nur, `docs/data-contract/schema.sql` neu zu erzeugen. Ohne Änderung bestehen 658.

Grenzen der Messung: ein Rechner, synthetische Daten, warmer Dateicache. Gemessen wurden SQL-Abfragen, keine HTTP-Antwortzeiten.
Der Prototyp stellte auch `n1_columns` um; das brachte nur 5 MB und machte die Rangliste etwas langsamer (12 → 15 ms).
Die Tabelle ist deshalb nicht Teil von A, die 568 MB sind entsprechend umgerechnet.

## Abwägung

B spart viel mehr Platz als A und beseitigt die Wiederholung selbst, nicht nur die doppelten Schlüssel. Der Preis ist mehr Aufwand
und ein neues Layout. Im Prototyp waren Kartenlayout und n-1-Vergleich über die Sichten drei- bis viermal langsamer. Die Ursache war
nicht die Form der Tabellen: SQLite baut eine Sicht rechts von einem `LEFT JOIN` vollständig auf. Die betroffenen Abfragen
wählen ihre Zeilen deshalb jetzt vorher aus.

Bei der Zielgröße bleibt der Platzgewinn klein gegenüber den Rohwerten: Hochgerechnet auf 100.000 Betriebsmittel mit 3 Messgrößen
belegten die vier Tabellen rund 260 MB je QDS-Lauf, die Rohwerte 10 bis 21 GB (Schätzung aus STORAGE.md).

## Ergebnis nach der Umsetzung

Die Zahlen „vorher“ und „nachher“ stammen aus demselben Programmstand, einmal mit einer Datei in alter, einmal in neuer Form.
Alle Abfragen lieferten in beiden Formen dieselben Zeilen.

| | Vorher (Tabellen) | Nachher (Sichten) |
|---|---:|---:|
| Die vier Tabellen der Demo-Datei mit 30.000 Betriebsmitteln | 465 MB | rund 50 MB |
| Neuer Import: 5.000 Zweige, 6 Fälle | 215 MB, 96–97 s | 98 MB, 96–98 s |
| Kartenlayout: Reihen und Grenzen eines Laufs (zwei Abfragen) | 67 ms | 50 ms |
| n-1-Vergleich, Spaltenzuordnung | 48 ms | 46 ms |
| Eine Messgröße eines Laufs | 6,0 ms | 8,1 ms |
| 100 Elemente nach Name | 0,08 ms | 4,5 ms |
| Rangliste `n1_columns`, 50 Zeilen | 7,9 ms | 13,9 ms |

Zusätzlich wurden 21 API-Endpunkte auf beiden Formen der Demo-Datei verglichen. Die Ergebnisse stimmen überein; in
`/across-scenarios` weicht bei einzelnen Summen die letzte Nachkommastelle ab, auch zwischen zwei Läufen derselben Datei.
Dabei fiel auf, dass `/scenarios/{id}/n1-states` bei n-1-Zellen in SQLite (Importe vor Layout 27) ohne Statistik 186 s brauchte. Die Abfrage
geht jetzt über den Primärschlüssel und braucht 2,5 s, auch auf alten Dateien. `ANALYZE` läuft nur über die Metadatentabellen: Mit
Stichprobenwerten für die großen Wertetabellen wählte SQLite denselben schlechten Plan.

Grenzen: ein Rechner, synthetische Daten, warmer Dateicache; kein Lauf in PowerFactory.

## Folgen

- Neue Dateien enthalten jedes Betriebsmittel einmal; der Import dauert gleich lang.
- Bestehende Dateien behalten ihre Tabellen. Es gibt also dauerhaft zwei Formen; beide werden getestet.
  `scripts/compact_database.py` überträgt eine Datei in eine neue Kopie.
- Dashboards vor Layout 28 sind für neue Dateien nicht ausgelegt. Dashboard und PowerFactory-Skript gemeinsam aktualisieren.
- Eigene SQL-Abfragen lesen die alten Namen weiter. `UPDATE` darauf, `rowid`, `lastrowid` und `RETURNING` gehen nicht mehr.
- Neue Abfragen dürfen eine der vier Sichten nicht unbeschränkt per `LEFT JOIN` anhängen.

## Offen

- `scenario_cells.payload` mit zlib komprimieren (58 → 8 MB, 10 ms zusätzlich beim Lesen je Szenario gegenüber 142 ms
  JSON-Dekodierung). Braucht eine neue Layoutnummer.
