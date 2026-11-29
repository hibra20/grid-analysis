# Numerische API

Die optionalen numerischen Antworten verwenden `application/vnd.gridlens.columns.v1` (GLC1).
Die vorhandenen JSON-Routen bleiben verfügbar. Das Übertragungsformat hat eine eigene Version und
ändert weder das persistente Layout 24 noch vorhandene Ergebnisdateien.

## Binärformat

Alle Ganzzahlen und Gleitkommazahlen sind Little Endian. Der Inhalt besteht aus:

1. Vier ASCII-Bytes `GLC1`.
2. Einer UInt32-Länge des folgenden UTF-8-JSON-Headers.
3. Dem Header `{version:1, meta:{...}, columns:[...]}` und Null-Padding bis zur nächsten 8-Byte-Grenze.
4. Je Spalte: Daten, Padding auf 8 Byte, optionale Gültigkeitsbytes, erneut Padding auf 8 Byte.

Ein Spaltendeskriptor enthält `name`, `type`, `length`, `bytes` und `validity_bytes`.
Typen sind `f64` (Float64), `i64` (Int64), `i32` (Int32) und `u8` (UInt8).
`validity_bytes=0` bedeutet, dass alle Einträge vorhanden sind. Andernfalls gibt es genau ein Byte
je Eintrag: 0 bedeutet NULL, 1 bedeutet vorhanden. Dies ist kein Bit-Array. Der Datenpuffer eines
NULL-Eintrags darf beliebige Bits enthalten und darf ohne Gültigkeitsprüfung nicht ausgewertet werden.

Damit bleiben eine tatsächliche Null, NULL, NaN und Unendlich unterscheidbar. Die numerischen
Puffer werden ohne Dezimalrundung übertragen. Int64 wird im Browser als `BigInt64Array` gelesen;
eine Umwandlung in JavaScript Number benötigt eine Prüfung auf sichere Ganzzahldarstellung.
Die Implementierung unterstützt Browser mit Little Endian und prüft Header, Typen und Puffergrenzen.

Der Encoder übernimmt Arrow-Puffer und erstellt zum Abschluss einen zusammenhängenden HTTP-Body.
`combine_chunks`, Gültigkeitsbytes, diese letzte Kopie und optionale gzip-Kompression können Speicher
allozieren. Der Browserdecoder legt Typed-Array-Ansichten auf den empfangenen ArrayBuffer an.

## Netzkarte

`GET /api/simulation/maps/{name}/block?scenario={id}&t={epoch_seconds}&steps=12&known_layout={token}`

Der API-Präfix entspricht dem vorhandenen Simulationsrouter. `steps` liegt zwischen 1 und 24;
höchstens 1.200.000 Kartenwerte werden je Antwort erzeugt. Große Karten erhalten entsprechend
weniger Studienzeitpunkte. Blöcke werden anhand der Reihenfolge der gespeicherten Studienzeitpunkte
ausgerichtet. `t` ist eine exakte UTC-Zeit in Sekunden. Fehlt sie im Studienkalender, enthält die Antwort
genau diesen Zeitpunkt mit fehlenden Werten; es gibt keine Interpolation oder automatische Zeitverschiebung.

`meta` enthält Analyse, Szenario, Lauf, Layouttoken, Elementanzahl, Schrittanzahl, `next_t`,
Zeit-/Sortierkonvention und Qualitätsbeschreibungen. Numerische Spalten:

| Spalte | Typ | Bedeutung |
|---|---|---|
| `t` | i64 | Studienzeitpunkte, UTC-Sekunden |
| `v` | f64 | Native Werte, flach in Reihenfolge Zeit → Kartenelement |
| `q` | u8 | 0: endlicher Wert; 1: ungültig/fehlend; 2: keine Reihe; 3: fehlender Studienzeitpunkt |
| `planned` | u8 | Geplante Freischaltung im jeweiligen Ausfallfenster, unabhängig vom Ergebniswert |
| `m` | i32 | Messgrößenindex je Kartenelement |
| `lo`, `up` | f64 | Untere/obere Grenze je Kartenelement, nullable |

Die Elementreihenfolge stammt aus dem vorhandenen Karten-Matching. `m`, `lo`, `up` und die
Messgrößenbeschreibungen werden bei übereinstimmendem `known_layout` weggelassen. Der Client muss
diese statischen Informationen zum Layouttoken bereits besitzen. Ein fehlendes Layout darf nicht
mit Daten aus einem anderen Layout ergänzt werden.

Historische Daten enthalten keine verlässliche Anschlussdimension: `terminal_side=null`, `sides=[]`.
`electrical_state=unknown_in_legacy_results` kennzeichnet die fehlende Information. Geplante
Freischaltungen werden nur über eindeutige lokale Betriebsmittelpfade derselben Analyse zugeordnet.
`planned_coverage=partial` und `unresolved_planned_outages` zeigen ungelöste Zuordnungen an.
Eine Nullspannung oder eine geplante Freischaltung beweist keinen tatsächlichen elektrischen Zustand.

Antworten unterstützen ETag/304 und optional gzip. `Server-Timing` trennt Metadaten, Abfrage,
Zuordnung, Planungsflags, Serialisierung, Blockgesamtzeit und gzip. Cachetreffer führen zu einer
Abfrage-/Zuordnungszeit von null. Die JSON-Einzelstundenroute `/maps/{name}/values` bleibt erhalten;
deren historische Rundung ist kein Referenzmaß für native Float64-Bitgleichheit.

## Native Ergebniszeitreihe

`GET /api/simulation/gridlens/results/{id}/series?column_id={id}&contingency_id={id}&format=columns`

Der konkrete Routerpräfix ist in `backend/app/main.py` registriert. Ohne `format=columns` liefert
die Route weiterhin JSON. `start` ist inklusive, `end` exklusiv; `limit` ist höchstens 5.000,
`offset` unterstützt weitere Seiten. QDS-Reihen haben keine zusätzliche Kontingenz.

`t:i64`, `v:f64`, `code:i64` und `state:i32` übertragen Zeitpunkt, nativen Wert, nativen
PowerFactory-Rückgabecode und einen Index in `meta.states`. Für n-1 kommen `row_present:u8` und
`column_present:u8` hinzu. Zeilenpräsenz, Spaltenpräsenz, Zellzustand und Rückgabecode sind unabhängig.
Insbesondere bleiben `missing_row`, `missing_column`, `not_recorded` und impliziter Code 3 erhalten.
Die vorhandenen Ergebnis-/Spaltenendpunkte liefern statische Betriebsmittel- und Variablenmetadaten.

Die n-1-Abfrage nutzt heute SQLite. Die QDS-Seitenabfrage ist begrenzt, verwendet intern jedoch noch
den bestehenden Python-Punktpfad. Eine allgemeine binäre Chart-API ist noch nicht implementiert.

## Formatentscheidung

Der [Formatvergleich](../benchmarks/production/results/encodings.json) misst dieselben 4,8 Millionen
nativen Werte einschließlich Qualität bei gleicher statischer Layoutreferenz. Arrow IPC benötigt
43,64 MB, GLC1 48,00 MB und JSON 99,93 MB unkomprimiert. Mit gzip 3 sind es 19,98, 19,97 und
41,09 MB. Arrow IPC ist kompakter und bietet ein umfangreicheres standardisiertes Schema; seine
Browserintegration benötigt einen zusätzlichen Decoder. GLC1 nutzt die vorhandenen Typed Arrays und
einen kleinen eigenen Decoder, dessen Versionierung und Validierung weiterhin gewartet werden müssen.
JSON bietet die einfachste allgemeine Kompatibilität. Der Vergleich rechtfertigt keine Aussage zur
gesamten Dashboard-Antwortzeit; Kompression, Netz und Rendering sind getrennte Kosten.
