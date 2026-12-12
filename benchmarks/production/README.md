# Produktionsleser und Übertragung messen

Die Skripte verwenden vorhandene synthetische Quellen. Eingabedateien werden nicht geändert.
`run.py` erstellt einen SQLite-Snapshot, verknüpft unveränderliche Wertedateien und kopiert den
Backend-Quellstand in den neuen Arbeitsordner. Diesen Ordner für spätere Wiederholungen aufbewahren;
der Bericht speichert dessen Quellhash, aber kein vollständiges Quellarchiv. Frühere Arbeitsordner
unter `/tmp` sind nicht dauerhaft verfügbar. Historische Rohwerte lassen sich ohne den zugehörigen
Quellstand nicht allein aus einem Hash exakt reproduzieren.

Der Basisstand von `controlled-before.json` ist Git-Commit `e20f461`. Sein aus den sortierten
Python-Dateien unter `backend/app` gebildeter SHA-256 wurde gegen den Bericht geprüft:
`9fa708c4828af015d0a35b482c4c8ca1d2353c6fe38d6de8682be9ed596c84a1`.
Zwischenstände sind über ihre Berichtshashes beschrieben; der aktuelle Stand enthält zusätzlich
den Cache für Freischaltungszuordnungen. Für einen erneuten Vergleich den Basisstand in einen
eigenen Ordner exportieren und mit `--backend` übergeben.

```sh
backend/.venv/bin/python benchmarks/production/run.py \
  --database backend/data/network-stress-30000-year/network-stress.sqlite3 \
  --work /tmp/gridlens-production-new --out /tmp/production.json --index \
  --cases block_1 block_6 block_12 block_24 coverage panels chart histogram chart_all \
  --rounds 3 --repeats 3 --timeout 90 --conditions 'describe background load'
```

`--backend <checkout>/backend` erlaubt einen anderen Quellstand. `--index` ergänzt ausschließlich
den Snapshot. Ein Prozess pro Runde trennt erste Aufrufe von Wiederholungen mit Anwendungscaches;
der OS-Dateicache wird nicht geleert. Timeout gilt je Kindprozess einschließlich aller Wiederholungen.
Abfrage, Arrow-Übernahme und Verarbeitung sind hier zusammengefasst; HTTP und Rendering fehlen.
Fehler und Teilmessungen bleiben erhalten. Wenige Samples erlauben keine belastbare P95-/P99-Schätzung.

```sh
backend/.venv/bin/python benchmarks/production/encoding.py --help
backend/.venv/bin/python benchmarks/production/encoding.py \
  --data benchmarks/rust-vs-python/.data/full --work /tmp/gridlens-encoding-new \
  --out /tmp/encodings.json
node --experimental-strip-types frontend/scripts/benchmark-columns.mjs \
  /tmp/gridlens-encoding-new /tmp/decode-v8.json 7
```

Die Formatmessung nutzt 24 Stunden / 4,8 Millionen Werte des vorhandenen Jahresbenchmarks mit
50.000 Betriebsmitteln, P/Q/I/U und 200.000 Reihen. JSON, Arrow IPC und GLC1 enthalten denselben
nativen Datenblock; Quelle, Nullanzahl und Float64-Pufferhash werden protokolliert. Dekodierung in
Node/V8 schließt HTTP, UTF-8-Konvertierung und Rendering aus.

`browser-actions.js` kann auf einer geladenen Produktionskarte unter `/network?view=scenarios&perf=1`
mit `playwright-cli run-code --filename` ausgeführt werden. Es prüft Stundenwechsel, Filterwiederverwendung
und schnelle Zeitsprünge und erfasst Resource-/Server-Timing, Heap und Animation-Frame-Abstände.
Eine passende Datenbank/Karte und ein separat gestarteter Testserver sind erforderlich. Die ursprüngliche
vorläufige Browsermessung ist kein kontrollierter Vorher/Nachher-Vergleich.

`browser-interactions.js` ergänzt Zoom, Kontrast, Hoveröffnung, Auswahl und Szenariowechsel.
`results/browser-final.json` und `browser-interactions.json` enthalten je einen abschließenden Ablauf,
keine wiederholte statistische Browsermessung. Bei der Hoveraufnahme waren die Detaildaten noch im Abruf.

```sh
backend/.venv/bin/python benchmarks/production/benchmark_http.py \
  --base http://127.0.0.1:8873 --map stress-30000 \
  --scenario 45076ad79ac84d63813965fba56a98e2-C1 --time 1738216800 \
  --samples 20 --parallel 4 --out /tmp/http.json
```

Der Server muss zuvor mit `ANALYSIS_DB_PATH` auf einen SQLite-Snapshot und `OA_MAP_DIR` auf dessen
Karten gestartet werden. Der Client misst vollständiges Lesen des HTTP-Bodys, gzip-Volumen,
separate Dekompression sowie gleichzeitige identische Anfragen. Kein Browserrendering und keine
kalten OS-Caches werden simuliert. JSON-Einzelstunden und Blöcke enthalten unterschiedliche
Arbeitsmengen; deren Antworten sind wegen der bisherigen JSON-Rundung kein Gleichheitsnachweis.
`http-before-planning-cache.json` und `http-final.json` trennen den letzten Cache-Schritt.

Die Dateien `controlled-*.json`, `clock-segments.json` und `encodings.json` dokumentieren kontrollierte
Teilversuche. Die übrigen frühen Messungen liefen unter konkurrierender Last und sind diagnostisch.
Ein später unterbrochener Rust/Python-API-Lauf ist separat in dessen `results/disturbed.json` markiert;
er liefert keinen abgeschlossenen neuen Sprachvergleich.

Interpretation, Grenzen und nächste Vergleichsschritte: [Messbericht](../../docs/PERFORMANCE_ARCHITECTURE.md).

## Liquid Precision: Funktionspfade und große Matrix

`liquid-ui-flow.js` prüft in einer isolierten Browser-Sitzung die Matrixauswahl,
den Inspector mit nativen Werten, Chart-Handoff, Wiederherstellung der Auswahl,
Netzkartenfokus, UTC-Wiedergabe und Themewechsel. Der Browser muss bereits einen
lokalen Multi-Source-Intelligence-Dashboard-Testserver geöffnet haben. Die verwendete Beispieldatenbank bleibt
unverändert; Diagrammlayouts werden in der Testsitzung gespeichert.

```sh
playwright-cli -s=gridlens-ui --raw run-code --filename benchmarks/production/liquid-ui-flow.js
playwright-cli -s=gridlens-matrix --raw run-code --filename benchmarks/production/liquid-matrix.js
```

`liquid-matrix.js` lädt optional den vollständigen Überblicksbestand, scrollt an
das Tabellenende und erfasst gelistete/gerenderte Zeilen, Seitenabrufe, Heap und
120 anschließende **inaktive** Animation-Frame-Abstände. Es misst keine Animations-
oder Exportleistung und ist kein statistischer Vorher/Nachher-Benchmark.

`results/liquid-ui.json` enthält den erfolgreichen Funktionsablauf und die mobile
Prüfung; `results/liquid-matrix.json` den einzelnen Lauf des vorhandenen synthetischen
30.000-Betriebsmittel-Bestands. Die Auslastungsansicht umfasst darin 14.900 Zweige
statt 5.920 aus der Relevanzauswahl, bei 30 gleichzeitig gerenderten Zeilen.
180 Seitenabrufe für alle sechs Szenarien dauerten zusammen rund 24,7 Sekunden;
der JS-Heap lag danach bei rund 81 MiB. Das ist der zusätzliche vollständige
Bulk-Abruf, kein Messwert für Stundenwechsel oder Standardabfragen. Der OS-Dateicache
wurde nicht geleert. Die Rohdateien dokumentieren diese Grenzen und den Quellhash.
