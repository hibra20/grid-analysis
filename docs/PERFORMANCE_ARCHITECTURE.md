# Produktive Datenverarbeitung und Messungen

Stand: 29.11.2026. SQLite, Parquet, DuckDB, Python, FastAPI, React und SVG bleiben erhalten.
Das persistente Layout bleibt 24. Layout 25 und dessen Importvertrag werden hier nicht vorweggenommen.

**Nachtrag:** Inzwischen gilt Layout 28 (Betriebsmittel einmal gespeichert, [DATABASE.md](DATABASE.md#equipment-stored-once-layout-28)); Layout 27 hat die n-1-Zellen nach Parquet verlegt. Layout 25 hat die Tabelle `element_terminals` ergänzt, Layout 26 die
Tabellennamen ohne Softwarepräfix eingeführt, siehe [DATABASE.md](DATABASE.md#table-names-layout-26).

## Datenfluss

```mermaid
flowchart LR
    PF[PowerFactory: native Werte und Codes] --> Import[Serialisierter Import]
    Import --> SQLite[SQLite: Metadaten, Indizes, n-1 und Präsenz]
    Import --> Parquet[Parquet: QDS je Lauf]
    SQLite --> Reader[Historischer Leser / Metadaten]
    Parquet --> DuckDB[DuckDB: Filter und Statistik]
    Reader --> DuckDB
    DuckDB --> Arrow[Arrow: numerische Spalten]
    Arrow --> Mapping[Vektorisierte Kartenindizes]
    Mapping --> Block[Begrenzter Blockcache]
    Block --> FastAPI[FastAPI: GLC1 / bestehendes JSON]
    DuckDB --> Charts[Aggregation und ereigniserhaltende Geometrie]
    Charts --> FastAPI
    FastAPI --> Typed[Typed Arrays / Browsercache]
    Typed --> SVG[Geänderte SVG-Attribute]
    FastAPI --> ChartUI[Custom Charts]
```

Der bisherige JSON-Kartenpfad bleibt verfügbar. Der neue Blockpfad übernimmt große SQL-Ergebnisse
direkt als Arrow, bildet kompakte Reihen-/Zeitindizes und richtet Werte vektorisiert auf die
Kartenreihenfolge aus. Für historische SQLite-Werte werden begrenzte Tupelbatches in Arrow übernommen.
Es entstehen keine Python-Dictionaries je numerischer Kartenzelle. Die geplante n-1-Parquet-Ablage
ist noch kein produktiver Rohdatenleser.

## Bestand und Änderungen

Bereits vorhanden waren Parquet-QDS, DuckDB-Aggregationen, vorbereitete n-1-Zusammenfassungen,
Arrow-Anbindung, JSON-Einzelstunden, SVG-Matching und mehrere Ergebnis-/Abfragecaches. Der bereits
implementierte Index `result_columns_element` wird beim kontrollierten Import angelegt und kann über
`scripts/add_indexes.py` ausdrücklich geprüft/ergänzt werden. Das Öffnen erzeugt diesen Index nicht.

Die Ergänzungen konzentrieren sich auf folgende Engpässe:

| Bereich | Verhalten |
|---|---|
| Kartenwerte | Arrow-Übernahme, kompakte vektorisierte Zuordnung, native Float64-Werte |
| Übertragung | Optionale [numerische API](NUMERIC_API.md), Layoutmetadaten wiederverwendbar |
| Zeitnavigation | Standardblock mit 12 Studienzeitpunkten, vorausschauend ein Nachbarblock, exakte Zeitsprünge |
| Browser | Typed-Array-Ansichten, veraltete Anfragen abbrechen/verwerfen, Darstellung ohne erneuten Wertabruf |
| SVG | Nur geänderte Farb-/Sichtbarkeits-/Deckkraftattribute schreiben |
| n-1-Vergleich | Filter in SQLite, begrenzte Arrow-Batches, numerische Auswertung in DuckDB |
| Statistik | Abdeckung algebraisch pro Reihe/Lauf; reguläre Kalendersegmente statt großer Metadaten×Zeit-Zwischenprodukte |
| Diagrammgeometrie | Fehlstellen und Grenzübertritte zusätzlich zu Extrema erhalten; Punktbudget ist dafür weich |
| Historische Dateien | Verbindungsbezogene TEMP-Adapter statt Migration beim Öffnen; Persistenz erst im kontrollierten Schreibpfad |

Verteilungen, Histogramme, Dauerlinien, Fächer und Rampen können kompakte Kalendersegmente verwenden.
Lückenabhängige Ansichten behalten ihre vollständige Zeitrastersemantik. Die Statistik verwendet
weiterhin alle fachlich gültigen Rohdaten; Geometrieverkleinerung erfolgt erst für die Darstellung.
Gemeinsame Referenzläufe werden bei der Abdeckung nicht mehrfach gezählt. Ein zeitliches Segment
bewahrt Schrittweite, exakte Zeitpunkte, Randbeschneidung und Lücken; es interpoliert keine Werte.

## Cache und Parallelität

Der numerische Backend-Kartencache ist auf 64 MB/32 Einträge begrenzt, der kleine historische
Wertecache auf geschätzte 32 MB Python-Objekte. Gruppierte Arrow-Zeitpunktwerte sind auf 64 MB,
Abdeckungsresultate auf 4 MB/48 Einträge begrenzt. Statische Freischaltungsmasken haben einen eigenen
8-MB-/64-Einträge-Cache mit Datenrevision, Szenario und Kartenlayout im Schlüssel. Diese Masken
werden zeitpunktgenau auf die jeweiligen Ausfallfenster angewandt. Die Browserkarte besitzt einen eigenen 32-MB-LRU.
Diese Grenzen sind Einzelcachegrenzen, keine globale Prozess-/Tab-RAM-Garantie. Der allgemeine
Frontend-API-Cache ist weiterhin nach Eintragsanzahl begrenzt; mehrere offene Ansichten addieren Speicher.

Schlüssel berücksichtigen Datenbank-/WAL-Revision, Lauf, Quelldateiidentität, Layout, exakte Zeiten
und den jeweils ausgewählten Metadaten-/Filterkontext. Das verhindert Wiederverwendung über
unterschiedliche Datenbanken mit zufällig gleichen IDs. Layout 25 muss zusätzlich seine neuen
Modellrevisionen und Anschluss-/Qualitätsdimensionen in diese Kontexte aufnehmen.

Identische laufende Cacheberechnungen werden zusammengeführt. Cachelöschung hat eine Generation,
damit alte Berechnungen keinen gelöschten Bestand erneut veröffentlichen. Ein abbrechender
Browserabonnent verwirft nicht die Antwort eines anderen Abonnenten. Bis zu vier Kartenblock-
Berechnungen laufen parallel; der geteilte Rohdaten-DuckDB-Reader nutzt höchstens vier Threads und
512 MB mit eigenem Spillverzeichnis. Eine gewichtete globale Priorisierung zwischen Charts und
Karten sowie ein belastbarer paralleler Durchsatzvergleich stehen aus.

## Messaufbau und Ergebnisse

Die Produktionsleser wurden auf SQLite-Snapshots der synthetischen Jahresdatenbank gemessen:
30.000 Betriebsmittel, 8.760 Stunden, sechs Szenarien, gemeinsamer Referenzlauf, 2,753 Milliarden
QDS-Werte und rund 2,7 Millionen n-1-Zellen. Die Quelle und ihre Parquet-Dateien blieben unverändert.
Die kontrollierten Läufe verwendeten einen ruhenden separaten Rust/Python-Benchmark, keinen eigenen
Testserver und einen leeren eigenen Browser. Betriebssystem-Dateicache und normale Hintergrunddienste
waren nicht kontrolliert. Die Formatmessung verwendet separat den vorhandenen 50.000er-Benchmark
mit 200.000 Reihen und 1,752 Milliarden Jahreswerten.

| Messung | Ergebnis | Aussagegrenze |
|---|---:|---|
| n-1-Vergleichsteil, ein Szenario, vorher mit Index | 1,885 s | Median erster Aufrufe, drei Prozesse |
| Derselbe Vergleichsteil, optimiert | 1,409 s | Gleicher Ergebnisdigest, rund 25 % weniger Laufzeit |
| Gesamte Vergleichsanfrage vorher | DuckDB-Speicherfehler | Bereits mit Vergleichsindex |
| Vergleichsanfrage nach Abdeckungsoptimierung | 2,268 s | Zwischenstand vor Kalendersegment-Ergänzung; kein finaler End-to-End-Wert |
| Kartenblock 1 / 6 / 12 / 24 Zeitpunkte | 356 / 363 / 375 / 383 ms | Median erster Aufrufe; Backend einschließlich Kodierung, ohne HTTP/gzip |
| Histogramm vor Kalendersegmenten | DuckDB-Speicherfehler | 512-MB-Grenze |
| Histogramm mit Kalendersegmenten | 7,896 s | Drei Prozesse; größter beobachteter Wert 8,594 s |
| Gesamter Vergleich über sechs Szenarien mit Segmenten | 13,809 s | Drei Prozesse; größter Wert 14,075 s |
| 4,8 Mio. Werte: GLC1 / Arrow IPC / JSON serialisieren | 5,1 / 8,5 / 1.090 ms | Median aus drei Wiederholungen; gzip separat etwa 0,56 / 0,56 / 1,17 s |

Die Einzelschritte sind in `controlled-before.json`, `controlled-after.json`, `controlled-final.json`
und `clock-segments.json` dokumentiert. Die spätere Segmentergänzung verbessert nicht jede
Abfrage: der Sechs-Szenarien-Vergleich lag zuvor bei 11,006 s. Sie beseitigt den nachgewiesenen
Histogramm-Speicherfehler; daraus folgt keine allgemeine Beschleunigung sämtlicher Chartarten.
Die stündliche JSON-Schleife in `map_hours` enthält wiederholte Layoutmetadaten und misst keine
JSON-Serialisierung. Sie ist daher kein fairer Wire- oder HTTP-Vergleich zur Blockroute.

`before.json`, `before-indexed.json`, `after.json` und `browser-provisional.json` entstanden unter
konkurrierender Last. Sie sind diagnostische Rohwerte und werden nicht für Verbesserungsquoten benutzt.
Auch `decode-v8.json` ist eine vorläufige Node/V8-Messung mit vorab geladenen Bytes/Text, keine
Browser-/Netz-/GPU-Messung. Bei drei Prozessen sind ausgegebene P95/P99 nur Ordnungsstatistiken
kleiner Stichproben und keine belastbaren Aussagen über seltene Latenzen.

Die vorläufige Browserprüfung zeigte die Wiederverwendung geladener Stunden, keine neue Blockabfrage
beim Darstellungsfilter und das korrekte letzte Ziel nach schnellen Zeitsprüngen. Opt-in `?perf=1`
misst Abruf, Dekodierung, Zuordnung, SVG-Schreibzeit und zwei Animation Frames getrennt. Zwei
Animation Frames sind ein Näherungswert für sichtbare Aktualisierung, keine GPU-Fertigmeldung.
Belastbare FPS-/Dropped-Frame-, Langzeit-Heap- und Parallel-Chart-Vergleiche fehlen noch.

Der abschließende Ablauf am 29.11. auf der gebauten 30.000er-Karte ist in `browser-final.json`
gespeichert: acht Stundenwechsel, Wiederverwendung beim Filter, vier schnelle Zeitsprünge und
Prüfung des tatsächlich gezeichneten letzten Zeitpunkts. Seitenfehler, Konsolenfehler und Alarme
blieben leer. Der Median der 161 beobachteten rAF-Abstände lag bei 16,7 ms, drei Abstände lagen
über 33,33 ms (Maximum 50,1 ms). Das sind beobachtete Abstände eines Ablaufs, keine verlässliche
GPU-Framerate oder exakt gezählte ausgelassene Frames. Die letzte nicht geladene Stunde benötigte
in diesem Ablauf 1.006 ms HTTP-Zeit; die Messung verdeckt auch langsamere Sprünge nicht.
Eine zweite Interaktionsfolge bestätigte Datenwiederverwendung bei Zoom/Kontrast, Hoveröffnung
und den gezeichneten Szenariowechsel. Die Hoverdetaildaten waren bei der Aufnahme noch im Abruf.

`http-before-planning-cache.json` und `http-final.json` messen separat 20 wiederholte vollständige
HTTP-Antworten je Blockgröße sowie 20 Anfragen mit vier parallelen Verbindungen. Der letzte
Cache-Schritt entstand aus der dort beobachteten wiederholten Zuordnung statischer Freischaltungen.
Der Server wurde zwischen den Ständen neu gestartet; „erster Aufruf“ bedeutet nur erster Aufruf
des jeweiligen Clientfalls. Die Betriebssystemcaches blieben unkontrolliert. JSON-Einzelstunde und
Mehrstundenblock sind keine gleiche Arbeitsmenge; die Zahlen dürfen nicht als direkter allgemeiner
Format-Speedup interpretiert werden. P95/P99 aus jeweils 20 Antworten bleiben kleine Stichproben.

| HTTP-Fall | Warmer P50 vorher / nach Maskencache | P95 bei vier parallelen Anfragen vorher / nachher |
|---|---:|---:|
| Block mit 1 Zeitpunkt | 29,99 / 3,81 ms | 604,77 / 24,26 ms |
| Block mit 6 Zeitpunkten | 35,29 / 10,17 ms | 661,47 / 26,91 ms |
| Block mit 12 Zeitpunkten | 35,49 / 15,17 ms | 568,50 / 30,88 ms |
| Block mit 24 Zeitpunkten | 39,07 / 16,44 ms | 661,62 / 28,34 ms |
| JSON-Einzelstunde als Kontrollfall | 42,00 / 79,76 ms | 141,10 / 187,12 ms |

Beim 12-Zeitpunkte-Block wurden 7,22 bzw. 166,17 Antworten/s mit vier Verbindungen beobachtet.
Dies misst bewusst identische, bereits geladene Daten. Der unveränderte JSON-Kontrollpfad schwankte
gegenläufig; Betriebssystemzustand und Hintergrundlast waren nicht vollständig kontrolliert.
Deshalb sind weder diese Durchsätze noch die einzelnen Latenzquoten allgemeine Kapazitätszusagen.
Die Invalidierungsregression prüft zusätzlich, dass der Maskencache nach einer neuen Datenrevision
keine alten Freischaltungsflags liefert und seine Speichergrenze einhält.

## n-1-Speicherexperiment

`n1_stream.py` schreibt begrenzte 50.000-Zeilen-Batches mit kompakten Kontingenz-/Zustandsschlüsseln.
Native Float64-Werte, vorzeichenbehaftete Codes, Sparse-Zellen, Zeilen-/Spaltenpräsenz und
Zusammenfassungen werden nach dem Lesen vollständig verglichen.

| Zellen | Dateien gesamt | Schreiben | Peak-RSS beim Schreiben |
|---|---:|---:|---:|
| 2.705.302 | 37.327.709 Byte | 8,409 s | 209.600.512 Byte |
| 10.821.208 | 98.532.289 Byte | 17,897 s | 235.487.232 Byte |

Je Größe wurde einmal gemessen. Faktor vier vervielfacht die nativen Werte zu versetzten Zeiten;
die Verteilung entspricht nicht dem älteren verrauschten Speicherbenchmark. Auch Metadaten liegen
im Experiment in Parquet. Die Größen sind deshalb nicht unmittelbar mit dem geplanten SQLite-
Metadatenlayout vergleichbar. Datei-Kopie, Wiederherstellung und Prüfsummen wurden getestet; dies
ist kein importierbares Multi-Source-Intelligence-Dashboard-Archiv und kein Nachweis produktiver Archiv-/Parallelzugriffe für
eine künftige n-1-Parquet-Ablage. APFS-/Dateicacheeffekte begrenzen Kopierzeit-Aussagen.

## Abhängigkeiten und verbleibende Arbeit

1. Den layoutunabhängigen Vergleichsindex und die getesteten Leser/Transport-/Cachepfade nutzen.
   Vorhandene Dateien nur ausdrücklich oder während eines kontrollierten Imports ergänzen.
2. Anschlussseiten, zusätzliche Größen und Ergebnisqualität gemeinsam im Layout-25-Importvertrag
   einführen. Die Transportfelder anschließend mit tatsächlichen, belegten Zuständen füllen.
3. Den n-1-Parquet-Writer an denselben Dimensionsvertrag anbinden; Präsenz, Codes, Zusammenfassungen,
   Archivierung, Wiederherstellung und gleichzeitige Leser gemeinsam abnehmen.
4. Dauerhafte Asset-Identität und Figma-Verknüpfungen mit expliziter Modellrevision einführen.
   Lokale Pfade und Layouttokens ersetzen keine analyseübergreifende Identität.
5. Erweiterte Topologie und Vergleichbarkeitsregeln ergänzen. Erst dann mehrere Modellrevisionen,
   Anschlussseiten und ungeplant spannungslose Zustände im großen Benchmark bewerten.
6. Unter identischen Bedingungen finale Browser-/HTTP-/Parallelmessungen mit genügend Wiederholungen
   durchführen. Globale Speicherbudgets und Ressourcenprioritäten anhand dieser Ergebnisse festlegen.

Es wurde keine neue Parquet-Sortierung, Row-Group-Größe oder Kompression produktiv eingeführt.
Ein kontrollierter Vergleich von Zeitreihen-, Zeitpunkt-, Long-/Wide- und Blockorganisation steht
aus. Ebenso fehlen großskalige Messungen der künftigen Topologie-/Anschluss-/Qualitätsdimensionen.
Die vorhandenen Daten enthalten diese Informationen nicht ausreichend, um sie nachträglich abzuleiten.
Bekannte Nullwerte bleiben Zahlen; geplant, ausgefallen, spannungslos und nicht konvergiert werden
nicht durch Performancecode gleichgesetzt. Regressionstests sichern historische Leser, native Werte,
Sparse-Zustände, Abdeckung, Grenzübertritte, Cachegenerationen und JSON-Kompatibilität ab.

Abschließende Validierung am 29.11.2026: Die vollständige Backend-Suite bestand mit 462 Tests;
die Frontend-Prüfung mit Typprüfung, ESLint, 145 Tests und Produktionsbuild war erfolgreich.
Ruff und `git diff --check` waren erfolgreich. Die Backend-Suite meldet eine bestehende
Starlette-Testclient-Abkündigungswarnung. Die Browserfolgen und die HTTP-Rohmessungen sind oben
getrennt von diesen Regressionen dokumentiert. Die ursprünglichen Ergebnisdateien wurden nicht migriert.

Benchmarkskripte und Rohwerte: [Anleitung](../benchmarks/production/README.md),
[n-1-Experimente](../benchmarks/data-model/README.md).

### Equipment plot availability and connections

Availability queries aggregate finite OUTAGE samples by element and metric in the existing SQLite/Parquet
reader. Clocks return timestamps only; complete regular clocks are losslessly compacted. Bounded caches
retain at most 8 MiB of availability metadata and 32 MiB of clocks and include SQLite/WAL and external
Parquet revisions. The exact-clock endpoint refuses more than 1,000,000 timestamps explicitly. The browser
keeps UTC-day index spans and renders only the selected day's time options, without formatting a year's
samples into one enormous dropdown. Native connections use an `(assessment_id,bus_id)` index and paginated
responses; unrelated equipment is never scanned on pointer movement.
