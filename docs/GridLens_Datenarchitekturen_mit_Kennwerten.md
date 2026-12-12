# Multi-Source Intelligence Dashboard – Datenarchitekturen im Vergleich

**Stand:** 28. November 2026  
**Bezugsstand:** [Multi-Source Intelligence Dashboard, Commit `8c4a955`](https://github.com/hibra20/grid-analysis/tree/8c4a95580b84709aa0ca26ea9837aa8390a32e17)  
**Zweck:** Technische Diskussionsgrundlage für das bestehende lokale Netzanalysewerkzeug und mögliche zukünftige Architekturen. Keine Migrationsentscheidung.

## Ausgangslage

Das Multi-Source Intelligence Dashboard verwaltet PowerFactory-Simulationsergebnisse (QDS, n-1 und (n-1)′), geplante Freischaltungen, Stammdaten, Grenzwerte, Bewertungen, Redispatch-Lieferungen und Figma-Netzkarten. Die aktuelle Datenhaltung trennt SQLite-Metadaten von Parquet-QDS-Rohdaten; DuckDB führt analytische Abfragen aus. Die native n-1-Rohdatenhaltung befindet sich in SQLite. SVG und aktive Mapping-CSV liegen separat vor; die ältere SQLite-Mappingtabelle dient der aktuellen Kartenimplementierung nicht als verbindliche Zuordnungsquelle.

Die Architekturentscheidung ist unabhängig von der Wahl Python/Rust und vom API-Format. Die nachfolgenden Varianten sind technisch denkbar; ihre Leistungsfähigkeit ist für den vollständigen Multi-Source-Intelligence-Dashboard-Datensatz nicht durchgehend gemessen.

# A – Lokale Datenarchitekturen

## 1. Ausschließlich SQLite

**Prinzip:** Eine lokale Datenbankdatei für sämtliche strukturierten Daten und numerischen Zeitreihen. SVG und Mapping könnten ebenfalls integriert werden. Eine geöffnete Datenbank kann zusätzliche WAL-/SHM-Dateien besitzen; eine konsistente Sicherung muss diese berücksichtigen.

```mermaid
flowchart TD
    PF["PowerFactory · Python"] --> DB[("SQLite")]
    DB --- A["Stammdaten · Topologie"]
    DB --- B["QDS- und n-1-Rohdaten"]
    DB --- C["Bewertungen · Figma-Mapping"]
    DB --> API["Python / FastAPI"]
    API --> UI["React Dashboard"]
```

| Vorteile | Nachteile |
|---|---|
| Eine zentrale Datenbankdatei | Hoher Speicherbedarf bei sehr vielen Einzelwerten möglich |
| Einfache Weitergabe und konsistente Sicherung | Zusätzlicher Indexbedarf je Zugriffsmuster |
| Relationale Datenintegrität und Transaktionen | Begrenzte native Kompression |
| Schnelle indizierte Einzelabfragen | Umfangreiche Aggregationen können aufwendig sein |
| Kein Datenbankserver | Nur ein gleichzeitiger Schreiber |

**Eignung:** Gute lokale Option, insbesondere für indizierte Zeitreihenabfragen. Skalierbarkeit und Speicherbedarf für mehrere Milliarden Werte müssen konkret gemessen werden.

## 2. SQLite + Parquet + DuckDB

**Aktuelle Multi-Source-Intelligence-Dashboard-Architektur.** SQLite verwaltet relationale Daten; Parquet speichert QDS-Rohdaten, DuckDB übernimmt analytische Abfragen. Ältere QDS-Importe können weiterhin in SQLite liegen.

```mermaid
flowchart TD
    PF["PowerFactory · Python"] --> SQL[("SQLite")]
    PF --> PQ[("Parquet")]
    SQL --- M["Stammdaten · Zuordnungen · n-1"]
    PQ --- V["QDS-Zeitreihen"]
    SQL --> D["DuckDB / Python"]
    PQ --> D
    D --> API["FastAPI"]
    API --> UI["React Dashboard"]
    F["Figma SVG + Mapping-CSV"] --> API
```

| Vorteile | Nachteile |
|---|---|
| Sehr gute Kompression möglich | Mehrere zusammengehörige Dateien |
| Skalierbare Zeitreihenspeicherung | Aufwendigere Archivverwaltung |
| Effiziente analytische Abfragen | Integrität über Dateigrenzen absichern |
| Unveränderliche Ergebnisdateien pro Lauf | Unterschiedliche Speichertechnologien |
| Kein Datenbankserver | Parquet nicht für einzelne Änderungen optimiert |
| Bereits produktiv implementiert | Sicherung muss SQLite, Werteordner und ggf. Karten/Kriterien umfassen |

**Eignung:** Sehr gut für große, überwiegend lesende Netzanalysen. Der bestehende QDS-Wertepfad nutzt ZSTD und Row Groups von bis zu 1.000 Zeitreihen × sieben Tagen. Ein einzelnes Archivpaket kann die Weitergabe vereinfachen, ohne die produktive Speicherung zu ändern.

## 3. SQLite mit komprimierten binären Datenblöcken

**Prinzip:** Ganze Zeitreihen bzw. Zeitblöcke werden als komprimierte BLOBs innerhalb einer SQLite-Datei gespeichert; Metadaten und Blockindizes bleiben relational.

```mermaid
flowchart TD
    PF["PowerFactory · Python"] --> DB[("SQLite")]
    DB --> M["Relationale Tabellen"]
    DB --> B["Komprimierte BLOBs"]
    B --> N["Arrow / NumPy"]
    M --> API["FastAPI"]
    N --> API
    API --> UI["React Dashboard"]
```

Illustratives Blockmodell:

| run_id | Zeitblock | Asset-Gruppe | Daten |
|---|---|---|---|
| REF | Woche 1 | 1–1.000 | Binary BLOB |
| REF | Woche 1 | 1.001–2.000 | Binary BLOB |
| REF | Woche 2 | 1–1.000 | Binary BLOB |

| Vorteile | Nachteile |
|---|---|
| Eine Datenbankdatei | Keine direkten Standard-SQL-Abfragen innerhalb der BLOBs |
| Komprimierte Rohdaten | Eigene Blockverwaltung erforderlich |
| Weniger einzelne Tabellenzeilen | Dekompression und Blockauswahl notwendig |
| Direkte numerische Verarbeitung möglich | Höherer Entwicklungs- und Testaufwand |
| Effizienter blockweiser Zugriff möglich | Komplexere statistische Abfragen |

**Eignung:** Interessant, wenn eine einzige SQLite-Datei zwingend erforderlich ist und dennoch komprimierte Zeitreihen gewünscht sind. Ein eigenes Containerformat benötigt einen dokumentierten, versionierten Datenvertrag und Integritätsprüfungen.

## 4. Ausschließlich DuckDB

**Prinzip:** Alle Ergebnis- und Verwaltungsdaten werden in einer nativen DuckDB-Datenbank gespeichert. Ein koordinierender Backend-Prozess übernimmt im lokalen eingebetteten Betrieb die Lese- und Schreibzugriffe.

```mermaid
flowchart TD
    PF["PowerFactory · Python"] --> BE["Zentraler Backend-Prozess"]
    BE <--> DB[("GridLens.duckdb")]
    DB --- A["Stammdaten · Topologie"]
    DB --- B["QDS · n-1 · Redispatch"]
    DB --- C["Bewertungen · Figma"]
    BE --> AR["Arrow / NumPy"]
    AR --> UI["React Dashboard"]
```

| Vorteile | Nachteile |
|---|---|
| Eine persistente Datenbankdatei | Migration des bestehenden Backends |
| Spaltenorientierte Speicherung | Weniger auf einzelne kleine Transaktionen spezialisiert |
| Native Kompression | Mehrprozesszugriffe müssen koordiniert werden |
| Vektorisierte analytische SQL-Abfragen | Neue Import-, Sicherungs- und Archivlogik |
| Direkte Arrow-Anbindung | Kompatibilität historischer SQLite-Datenbanken absichern |
| Kein separater Datenbankserver im eingebetteten Betrieb | WAL-Datei während des Betriebs möglich |

DuckDB unterstützt im eingebetteten Modus mehrere Threads innerhalb eines schreibenden Prozesses oder mehrere rein lesende Prozesse. Für unabhängige Schreibprozesse ist eine koordinierende Architektur nötig; neuere DuckDB-Versionen bieten zusätzlich das Quack-Client-Server-Protokoll. Dessen Verfügbarkeit und Reife für den vorgesehenen Einsatz sind gesondert zu prüfen.

**Eignung:** Besonders interessante Alternative, wenn sämtliche Daten in einer einzigen portablen Datenbankdatei liegen sollen.

## 5. SQLite + native DuckDB-Datenbank

**Prinzip:** SQLite bleibt für die Verwaltung zuständig; eine native DuckDB-Datei übernimmt QDS und gegebenenfalls n-1-Rohdaten.

```mermaid
flowchart TD
    PF["PowerFactory · Python"] --> BE["Koordinierender Backend-Prozess"]
    BE <--> S[("SQLite")]
    BE <--> D[("DuckDB-Datei")]
    S --- A["Stammdaten · Topologie · Figma"]
    D --- B["QDS · n-1 · Analytik"]
    BE --> AR["Arrow / NumPy"]
    AR --> UI["React Dashboard"]
```

| Vorteile | Nachteile |
|---|---|
| Zwei spezialisierte Speichertechnologien | Zwei Datenbanksysteme |
| Komprimierte analytische Tabellen | Keine automatisch gemeinsame Transaktion über beide Systeme |
| SQL-Zugriff auf sämtliche Rohdaten | Synchronisation und Wiederanlauf erforderlich |
| SQLite-Struktur teilweise erhalten | DuckDB-Schreibzugriff koordinieren |
| Weniger separate Ergebnisdateien | Migration der Parquet-Datenhaltung |

**Eignung:** Zwischenlösung, wenn SQLite beibehalten, aber eine native analytische Datenbank bevorzugt werden soll.

## 6. SQLite + multidimensionale Arrays (HDF5 oder Zarr)

**Prinzip:** Numerische Simulationsergebnisse als mehrdimensionale, blockweise gespeicherte Arrays anstatt einzelner relationaler Messwertzeilen.

```mermaid
flowchart TD
    PF["PowerFactory · Python"] --> S[("SQLite")]
    PF --> Z[("HDF5 / Zarr")]
    S --- A["Stammdaten · Topologie · IDs"]
    Z --- B["Numerische Datenblöcke"]
    S --> BE["Python Backend"]
    Z --> N["NumPy / Xarray"]
    N --> BE
    BE --> UI["React Dashboard"]
```

Beispiel für einen synthetischen Jahresdatensatz:

```mermaid
flowchart LR
    A["50.000 Assets"] --> T["8.760 Stunden"]
    T --> M["4 Messgrößen: P, Q, I, U"]
    M --> V["1,752 Milliarden Werte"]
    V --> R["Weitere Achsen: Lauf · Anschluss · Kontingenz"]
```

Die Achsen lassen sich je nach Anwendung unterschiedlich blocken. Reale Daten können je Betriebsmittelklasse unterschiedliche Messgrößen aufweisen; dünn besetzte Kontingenzdaten sind gesondert zu behandeln.

| Vorteile | Nachteile |
|---|---|
| Natürliche Darstellung numerischer Simulationen | Keine native relationale Datenbank |
| Komprimierte Datenblöcke | Aufwendigere SQL-Integration |
| Direkte NumPy-Verarbeitung | Eigene Zuordnungslogik |
| Flexible Blockgrößen | Sparse n-1-Ergebnisse benötigen besondere Behandlung |
| Effiziente numerische Teilbereichsabfragen möglich | Größerer Umbau der Custom Charts |

**Eignung:** Interessant für die Netzkarte und dichte numerische Ergebnisse, weniger unmittelbar geeignet für frei kombinierbare relationale SQL-Abfragen. HDF5 und Zarr sind unterschiedliche Technologien und hinsichtlich Dateiorganisation und gleichzeitiger Zugriffe separat zu prüfen.

# B – Zentrale Datenbankarchitekturen

## 7. PostgreSQL / TimescaleDB

**Prinzip:** Eine zentrale Datenbank für mehrere Arbeitsplätze, Projekte, Modellrevisionen und historische Analysen. TimescaleDB ist eine optionale PostgreSQL-Erweiterung für Zeitreihen.

```mermaid
flowchart TD
    P1["PowerFactory · Arbeitsplatz 1"] --> API["Multi-Source Intelligence Dashboard Backend"]
    P2["PowerFactory · Arbeitsplatz 2"] --> API
    API <--> DB[("PostgreSQL / TimescaleDB")]
    API --> D1["Dashboard · Nutzer 1"]
    API --> D2["Dashboard · Nutzer 2"]
    API --> D3["Dashboard · Nutzer 3"]
```

| Vorteile | Nachteile |
|---|---|
| Mehrbenutzerfähigkeit | Datenbankserver erforderlich |
| Zentrale Datenhaltung | Administrationsaufwand |
| Berechtigungsverwaltung | Netzwerkanbindung |
| Parallele Transaktionen | Komplexere Installation |
| Gemeinsame Analysehistorie | Kein einfacher Austausch einer lokalen Datenbankdatei |
| Professionelle Backup-Konzepte | Größerer Architekturumbau |

**Eignung:** Relevant für einen zentralen, unternehmensweiten Einsatz. Speicher-, Lizenz- und Betriebsanforderungen der gewählten Erweiterungen prüfen.

## 8. PostgreSQL + ClickHouse

**Prinzip:** PostgreSQL übernimmt die transaktionale Verwaltung (OLTP), ClickHouse die umfangreiche analytische Auswertung (OLAP).

```mermaid
flowchart TD
    PF["PowerFactory-Installationen"] --> BE["Zentrales Backend"]
    BE <--> PG[("PostgreSQL")]
    BE <--> CH[("ClickHouse")]
    PG --- A["Assets · Modelle · Topologie · Rechte"]
    CH --- B["QDS · n-1 · Historische Ergebnisse"]
    BE --> UI["Mehrbenutzer-Dashboard"]
```

| Vorteile | Nachteile |
|---|---|
| Sehr große Datenmengen | Zwei Servertechnologien |
| Hochgradig parallele Analytik | Hoher Betriebsaufwand |
| Komprimierte Zeitreihen | Synchronisationslogik |
| Zentrale Auswertung vieler Projekte | Komplexere systemübergreifende Datenintegrität |
| Skalierbare Serverarchitektur | Hoher Migrationsaufwand |
| Trennung von Verwaltung und Analytik | Für lokale Einzelnutzung häufig überdimensioniert |

**Eignung:** Perspektivisch für eine zentrale Netzanalysedatenbank mit umfangreichen historischen Beständen und vielen Nutzern.

# C – Gesamtvergleich

Qualitative Einschätzung, **kein gemessener Benchmark**. Skala 1 (geringe Eignung) bis 5 (hohe Eignung). Bewertungen beziehen sich auf das aktuelle lokale Multi-Source-Intelligence-Dashboard-Anwendungsszenario. Sie sind keine Produktbewertungen und hängen von Implementierung, Abfragen und Hardware ab.

| Architektur | Einzeldatei | Große Datenmengen | Analytisches SQL | Kartenpotenzial | Integration | Mehrbenutzer |
|---|---:|---:|---:|---:|---:|---:|
| SQLite | 5 | 2 | 2 | 5 | 5 | 2 |
| SQLite + Parquet + DuckDB | 3 | 5 | 5 | 4 | 5 | 2 |
| SQLite + BLOBs | 5 | 4 | 3 | 3 | 2 | 2 |
| DuckDB | 5 | 5 | 5 | 4 | 3 | 2 |
| SQLite + DuckDB | 4 | 5 | 5 | 3 | 3 | 2 |
| SQLite + HDF5/Zarr | 3 | 5 | 3 | 5 | 2 | 2 |
| PostgreSQL / TimescaleDB | 1 | 4 | 4 | 4 | 2 | 5 |
| PostgreSQL + ClickHouse | 1 | 5 | 5 | 4 | 1 | 5 |

Die Punktwerte übernehmen die bisherige qualitative Diskussionsmatrix. Insbesondere das Kartenpotenzial ist nicht als nachgewiesene Geschwindigkeit zu lesen. Eine hohe Bewertung für Einzeldateien setzt voraus, dass SVG, Mapping und Kriterien bei Bedarf ebenfalls enthalten sind und eine konsistente Sicherung erzeugt wird.

## Unabhängige Architekturentscheidungen

| Ebene | Mögliche Varianten |
|---|---|
| Backend | Python, Rust, hybrides Python/Rust |
| Datenorganisation | Long Format, Wide Format, multidimensionale Arrays |
| Datenverarbeitung | Zeilenorientiert, Arrow, NumPy |
| Übertragung | JSON, komprimiertes JSON, Binärformat, Arrow IPC |
| Cache | RAM, vorberechnete Tabellen, Zeitblöcke, Redis |
| Netzkarte | SVG, Canvas, WebGL |
| Netztopologie | Relationale Knotentabellen, Graphmodell, separate Graphdatenbank |
| Archivierung | Datenbankdatei, ZIP-Container, Parquet-Archiv |
| Betrieb | Lokal, zentraler Server, verteilter Betrieb |

DuckDB kann über seine SQLite-Erweiterung auch eine SQLite-Datenbank direkt abfragen. Die Daten bleiben dabei physisch in SQLite; DuckDB übernimmt die analytische Verarbeitung. Das ist eine zusätzliche Untervariante von Architektur 1 und ersetzt keine Messung der tatsächlichen Datenbankperformance.

# D – Was ist DuckDB?

DuckDB ist ein relationales SQL-Datenbankmanagementsystem, das auf analytische Arbeitslasten (OLAP) ausgelegt ist. Wie SQLite kann es direkt in einen Anwendungsprozess eingebettet werden. DuckDB verarbeitet große Mengen typgleicher Werte in Vektoren und speichert native Tabellen spaltenorientiert und komprimiert. Dadurch eignet es sich für Aggregationen, Filter und Joins großer Datenbestände.

| Eigenschaft | SQLite | DuckDB |
|---|---|---|
| Primärer Einsatz | Transaktionale Verwaltung, indizierte Zugriffe | Analytische Abfragen, umfangreiche Auswertungen |
| Native Speicherung | Zeilenorientiert | Spaltenorientiert, komprimiert |
| SQL | Ja | Ja |
| Lokale Datenbankdatei | Ja | Ja |
| Serverpflicht | Nein | Nein im eingebetteten Modus |
| Parquet-Abfragen | Nicht nativ | Direkt |
| Mehrprozess-Schreibzugriff | Ein Schreiber, koordinierte Sperren | Koordinierung bei direktem nativen Dateizugriff |

## Drei mögliche Rollen von DuckDB im Multi-Source Intelligence Dashboard

```mermaid
flowchart TD
    D["DuckDB"] --> A["A: Abfrage-Engine"]
    D --> B["B: Native Datenbank"]
    D --> C["C: Analytik über SQLite"]
    A --> P[("Parquet-Dateien")]
    B --> N[("GridLens.duckdb")]
    C --> S[("GridLens.sqlite3")]
```

**A – Abfrage-Engine (aktueller Einsatz):** DuckDB liest die Parquet-Rohdaten direkt. SQLite liefert Zuordnungen und Metadaten. Eine persistente DuckDB-Datei ist dafür nicht erforderlich.

**B – Native Datenbank:** Alle Tabellen und Rohdaten könnten dauerhaft in einer `.duckdb`-Datei gespeichert und mittels SQL ausgewertet werden. PowerFactory-Import und Dashboard müssten ihren Dateizugriff koordinieren.

**C – Analytik über SQLite:** Die Daten verbleiben in SQLite; DuckDB bindet die SQLite-Datei über seine Erweiterung an. Dies kann einen zusätzlichen analytischen Zugriffspfad eröffnen. Die SQLite-Daten werden dadurch nicht automatisch spaltenorientiert gespeichert.

## Beispiel: analytische Abfrage

Schematisches SQL für eine gespeicherte Zeitreihe:

```sql
SELECT min(value), max(value), avg(value)
FROM read_parquet('REF.parquet')
WHERE series_id = 101;
```

Die Abfrage verarbeitet die Werte im Datenbankmodul. Das Backend muss nicht jede einzelne Messwertzeile für die Berechnung als Python-Objekt übernehmen. In einer nativen DuckDB-Datei würde die Abfrage stattdessen auf eine gespeicherte Tabelle zugreifen.

DuckDB ist weder ein Dateiformat wie Parquet noch eine Programmiersprache wie Python oder Rust. Es ist eine Datenbank und zugleich eine analytische Abfrage-Engine. Beide Backend-Sprachen können DuckDB nutzen.

# E – Priorisierte Varianten für das Multi-Source Intelligence Dashboard

| Variante | Untersuchungsgegenstand |
|---|---|
| A | Bestehendes SQLite + Parquet + DuckDB mit Arrow, Binärübertragung und Zeitblock-Cache optimieren |
| B | Vollständiges SQLite mit passenden Indizes; optional DuckDB als analytischer Leser |
| C | Vollständiges natives DuckDB als komprimierte analytische Datenbankdatei |
| D | SQLite mit komprimierten BLOBs für blockweise numerische Speicherung |

Die vier lokalen Varianten stehen im Vordergrund. PostgreSQL und ClickHouse werden insbesondere dann interessant, wenn ein zentraler Mehrbenutzerbetrieb gefordert wird.

## Entscheidungsgrundlagen

- Gleichwertige fachliche Daten: Asset-Identität, Anschlüsse, Modellrevisionen, Zeitachse, Einheiten, Ergebniszustände, NULL-Werte und Kontingenzidentität.
- Identische Abfragefälle: Einzelzeitreihe, P/Q/I/U, Netzzustand zu einem Zeitpunkt, 24-Stunden-Blöcke, Jahresstatistik, Filter, n-1 und analyseübergreifende Abfragen.
- Speicherbedarf, Importzeit, Abfragezeit, Datenübergabe, Arbeitsspeicher, parallele Nutzung, Backup und Wiederherstellung getrennt betrachten.
- Datenhaltung, Backend-Sprache, physische Datenorganisation und Antwortformat nicht gleichzeitig unkontrolliert verändern.
- Keine vorgegebenen Leistungszielwerte oder vorweggenommene Migrationsentscheidung.

Der vorhandene Jahresbenchmark mit 50.000 Assets, 8.760 Stunden und vier Messgrößen (1,752 Milliarden Werte) untersucht primär Backend- und Verarbeitungsvarianten. Er weist keinen vollständigen Vergleich der hier beschriebenen Speicherarchitekturen nach.

# F – Quantitative Einordnung und Kennwerte

Die qualitative Architekturmatrix wird hier durch konkrete Größenordnungen ergänzt. Es wird bewusst zwischen **M = Messung**, **H = Hochrechnung** und **R = Rechenmodell / Annahme** unterschieden. Ein **–** bedeutet, dass für den betreffenden Fall noch kein vergleichbarer Messwert vorliegt. Die Werte sind keine Leistungsziele.

## F.1 – Referenzdatensatz und Datenvolumen

Basis ist der übermittelte Rust-vs.-Python-Jahresbenchmark vom 28.11.2026 (Apple M5, 10 Kerne, 24 GB RAM, Python 3.12.13, Rust 1.100.1, DuckDB 2.0.1). Der Datensatz ist synthetisch und beinhaltet einen QDS-Lauf, nicht das vollständige native PowerFactory-Ergebnis inklusive n-1.

| Kennwert | Wert | Herkunft |
|---|---:|---|
| Betriebsmittel | 50.000 | M: Testkonfiguration |
| Stunden pro Lauf | 8.760 | M: Testkonfiguration |
| Messgrößen | P, Q, I, U | M: Testkonfiguration |
| Zeitreihen | 200.000 | M: Testkonfiguration |
| Ergebniswerte | 1.752.000.000 | M: Testkonfiguration |
| Reine Float64-Werte (8 Byte je Wert) | 14,016 GB | R: ohne Schlüssel, Zeitachse, NULL-Maske |
| Long-Format unkomprimiert (3 × 8 Byte: series_id, t, value) | 42,048 GB | R: ohne Tabellen-/Index-Overhead |
| Parquet-Rohdatendatei | 9,922 GB | M |
| SQLite-Metadaten | 40,124 MB | M |
| SVG | 6,098 MB | M |
| Parquet + SQLite + SVG | 9,968 GB | H: Summe, ohne weitere Dateien |
| Datensatzerzeugung | 328,5 s (5 min 29 s) | M: synthetischer Generator, keine PF-Rechenzeit |
| Effektive Parquet-Größe je Ergebniswert | 5,66 Byte | H: Dateigröße / Ergebnisanzahl |

Alle Größen in dezimalen Einheiten: 1 GB = 1.000 MB = 10⁹ Byte. Der Float64-Wert von 14,016 GB ist die unkomprimierte reine Zahlenmenge, keine mathematische Untergrenze für verlustfreie Kompression.

## F.2 – Speicherbedarf: acht Architekturen auf derselben Basis

Für die Alternativen ohne eigene Messung zeigt die Tabelle eine **bedingte Größenordnung**: Wenn der jeweilige Speicher die genannten effektiven Byte je Wert erreicht, ergibt sich der angegebene Platzbedarf. Die Annahmen für ungetestete Systeme sind keine Herstellerangaben oder gemessenen Kompressionsraten.

| Architektur | Rechenbasis pro QDS-Wert | QDS je Jahreslauf | 7 volle Läufe (REF + 6) | Status |
|---|---|---:|---:|---|
| 1. SQLite, Long-Format | 24–25 B, historisch gemessene Wertetabelle | 42,05–43,80 GB | 294,34–306,60 GB | H |
| 2. SQLite + Parquet + DuckDB | 5,66 B, gemessene Parquet-Datei | 9,92 GB | 69,45 GB | M (1 Lauf), H (7) |
| 3. SQLite + komprimierte BLOBs | wenn 4–8 B inkl. Blockpayload erreicht werden | 7,01–14,02 GB | 49,06–98,11 GB | R |
| 4. Native DuckDB | wenn 4–8 B inkl. komprimierter Schlüssel erreicht werden | 7,01–14,02 GB | 49,06–98,11 GB | R |
| 5. SQLite + native DuckDB | wie 4, plus separate Metadaten | 7,01–14,02 GB | 49,06–98,11 GB | R |
| 6. SQLite + HDF5/Zarr | wenn numerische Blöcke 4–8 B effektiv erreichen | 7,01–14,02 GB | 49,06–98,11 GB | R |
| 7. PostgreSQL / TimescaleDB | Zeilenspeicher beispielhaft 32–64 B; komprimierter Speicher bei 4–8 B | 56,06–112,13 GB bzw. 7,01–14,02 GB | 392,45–784,90 GB bzw. 49,06–98,11 GB | R |
| 8. PostgreSQL + ClickHouse | wenn analytische Spalten 4–8 B effektiv erreichen | 7,01–14,02 GB | 49,06–98,11 GB | R |

**Wichtig:** Die 4–8 B sind ein bewusst einheitlicher Sensitivitätskorridor um den tatsächlich beobachteten Parquet-Wert von 5,66 B, keine Prognose, dass DuckDB, ClickHouse, TimescaleDB oder Zarr diese Kompression tatsächlich erreichen. 32–64 B ist ein frei gewähltes Rechenbeispiel für Zeilen-Overhead, keine PostgreSQL-Größenmessung. Indizes, Stammdaten, SVG, Qualitätszustände, n-1-Daten, temporäre Dateien, WAL, Replikation und Backups sind in dieser Tabelle nicht enthalten. Die 7 Läufe unterstellen jeweils ein vollständiges Jahr und vergleichbare Kompression; Multi-Source Intelligence Dashboard kann Referenzläufe teilen und verkürzte Zeitfenster nutzen.

### Speicher-Sensitivität: Was bedeutet ein Byte pro Wert?

| Effektive Byte / Wert | 1 Jahreslauf | 7 Jahresläufe | 21 Jahresläufe |
|---:|---:|---:|---:|
| 2,00 | 3,50 GB | 24,53 GB | 73,58 GB |
| 4,00 | 7,01 GB | 49,06 GB | 147,17 GB |
| 5,66 | 9,92 GB | 69,45 GB | 208,35 GB |
| 6,00 | 10,51 GB | 73,58 GB | 220,75 GB |
| 8,00 | 14,02 GB | 98,11 GB | 294,34 GB |
| 12,00 | 21,02 GB | 147,17 GB | 441,50 GB |
| 16,00 | 28,03 GB | 196,22 GB | 588,67 GB |
| 24,00 | 42,05 GB | 294,34 GB | 883,01 GB |
| 25,00 | 43,80 GB | 306,60 GB | 919,80 GB |
| 32,00 | 56,06 GB | 392,45 GB | 1.177,34 GB |
| 48,00 | 84,10 GB | 588,67 GB | 1.766,02 GB |
| 64,00 | 112,13 GB | 784,90 GB | 2.354,69 GB |

Jedes zusätzlich benötigte Byte pro Wert kostet **1,752 GB je Lauf** beziehungsweise **12,264 GB bei sieben vollen Läufen**.

```mermaid
xychart-beta
    title "QDS-Speicher pro Jahreslauf – Messung und Rechenmodelle"
    x-axis ["Parquet M", "4 B R", "8 B R", "SQLite 24 B H", "SQLite 25 B H", "32 B R", "64 B R"]
    y-axis "GB" 0 --> 120
    bar [9.92, 7.01, 14.02, 42.05, 43.8, 56.06, 112.13]
```

Das Diagramm vergleicht **keine gemessenen acht Datenbanksysteme**. Es zeigt, wie stark sich das Speicherformat auf den Bedarf auswirken kann.

## F.3 – Gemessener Vergleich SQLite gegen Parquet

Quelle: [STORAGE.md – historischer Speicherbenchmark](https://github.com/hibra20/grid-analysis/blob/8c4a95580b84709aa0ca26ea9837aa8390a32e17/docs/STORAGE.md). Apple M5, 10 Kerne, 24 GB RAM, SQLite 3.50.4, DuckDB 2.0.0, OS-Dateicache warm. Zeiten sind P50 in ms; keine HTTP- oder Browserzeiten. 100.000 Zweige/Sammelschienen, 3 Läufe, 73 Zeitpunkte (72 h), 43,8 Mio. Werte insgesamt.

| Abfrage | SQLite (M) | DuckDB + Parquet (M) | Einordnung |
|---|---:|---:|---|
| Einzelzeitreihe, 73 Werte | unter 0,1 ms | 8,2 ms | SQLite schneller; Rundung verhindert präzisen Faktor |
| Alle 100.000 Elemente zu einem Zeitpunkt | 127 ms | 38 ms | Parquet 3,34× |
| Höchste Auslastung je Zweig | 227 ms | 41 ms | Parquet 5,54× |
| Top 100 Zweige nach maximaler Auslastung | 360 ms | 26 ms | Parquet 13,85× |
| Auslastungsstatistik je Zeitpunkt | 3.675 ms | 35 ms | Parquet 105× |
| Gesamtdatei bzw. gesamtes Archiv | 2.070 MB | 126 MB | 16,4× kleineres Archiv, synthetisch besonders gut komprimierbar |
| Peak-RAM des Benchmark-Prozesses | 396 MB | 290 MB | Kontextabhängig |

Zweiter historischer Datensatz (200 Elemente, 4 Läufe, 4.873 Stunden, 7,8 Mio. QDS-Werte und 136.000 n-1-Zellen):

| Abfrage | SQLite (M) | DuckDB + Parquet (M) |
|---|---:|---:|
| Einzelzeitreihe, 4.873 Werte | 0,8 ms | 2,3 ms |
| Alle 200 Elemente zu einem Zeitpunkt | 0,1 ms | 4,4 ms |
| Top 100 Zweige | 30 ms | 4,2 ms |
| Auslastungsstatistik je Zeitpunkt | 257 ms | 8,4 ms |
| n-1: Extremwert und auslösende Kontingenz je Spalte | 8,2 ms | 1,2 ms |
| Gesamtdatei bzw. gesamtes Archiv | 231 MB | 60 MB |

Die Archivmessung beinhaltet auch n-1-Daten. In der produktiven Datenhaltung bleiben n-1-Rohzellen aktuell in SQLite; das Archiv ist nicht mit der produktiven Speicherstruktur gleichzusetzen.

### Produktiver Vorher-Nachher-Vergleich (15.11.2026)

Gleicher historischer Datensatz mit 100.000 Elementen, 43,8 Mio. Werten, gleicher Code, einmal SQLite und einmal direkt gespeicherte Parquet-Rohwerte:

| Operation | SQLite (M) | Parquet (M) |
|---|---:|---:|
| Import über die Bridge | 142 s | 98 s |
| Datenbank und Rohdaten | 2.080 MB | 991 MB SQLite + 82 MB Parquet |
| Bewertung bei geänderten Grenzen | 9,5 s | 3,6 s erstmals / 3,1 s danach |
| Netzkarte, neuer Zeitpunkt | 960 ms | 380 ms |
| Werte eines Laufs zu einem Zeitpunkt | 335 ms | 117 ms |
| Einzelzeitreihe | unter 1 ms | 6 ms |
| Loading Profile | 950 ms | 490 ms |
| Peak-RAM beim Import | 0,95 GB | 1,6 GB |

Hier ist auch der verbleibende SQLite-Anteil sichtbar: Ein reiner Vergleich der komprimierten Rohwerte ist nicht gleichbedeutend mit der Größe des gesamten Ergebnisprojekts.

### Import als Hochrechnung

Historisch wurden für den SQLite-Import rund 300.000 Werte/s erreicht. Würde dieser Durchsatz beim Jahresdatensatz konstant bleiben, ergäben sich 1.752.000.000 / 300.000 = 5.840 s, also **97,3 Minuten pro Lauf**. Das ist keine neue Importmessung. Die tatsächliche Laufzeit hängt von Datenträger, Transaktionen, Indexaufbau, PowerFactory-Export und Parallelisierung ab. Der Jahresgenerator mit 328,5 s ist ein anderer Arbeitsablauf und darf nicht direkt dagegen gerechnet werden.

## F.4 – Aktuelle API-Messungen am großen Jahresdatensatz

Quelle: vom Nutzer übermitteltes JSONL-Protokoll `Pasted text(20261128-180226).txt` (690 gültige Datensätze: Umgebung, Startup, Cold, Latency, Concurrency, Settings). Hier werden ausschließlich `phase=latency`-Messungen mit identischer Variante gegenübergestellt. P50 ist der Median der protokollierten HTTP-Zeiten; P95 ist die empirische nearest-rank-Perzentile. Beide Backends verwenden denselben SQLite-/Parquet-Datensatz; keine Messung von nativer DuckDB- oder PostgreSQL-Speicherung. Die Varianten sind experimentell, nicht die produktive API.

| API-Abfrage | Python P50 / P95 | Rust P50 / P95 | Anzahl Python / Rust | Antwortgröße |
|---|---:|---:|---:|---:|
| Eine Jahreszeitreihe | 123,1 / 128,5 ms | 124,1 / 146,3 ms | 34 / 34 | 140,36 kB |
| P/Q/I/U, ein Asset, Jahr | 189,9 / 233,3 ms | 182,8 / 189,8 ms | 34 / 34 | 350,76 kB |
| P/Q/I/U, ein Asset, 24 h | 121,7 / 175,3 ms | 121,4 / 128,3 ms | 34 / 34 | 1,30 kB |
| 50.000 Assets, 1 Messgröße, Zeitpunkt | 123,3 / 129,9 ms | 122,1 / 128,1 ms | 34 / 34 | 400,12 kB |
| 50.000 Assets, 4 Messgrößen, Zeitpunkt | 143,3 / 145,8 ms | 135,4 / 136,7 ms | 5 / 5 | 1,600 MB |
| 50.000 Assets, 1 Messgröße, 24 h | 129,7 / 131,5 ms | 222,7 / 259,7 ms | 5 / 5 | 9,600 MB |
| 50.000 Assets, 4 Messgrößen, 24 h | 189,5 / 192,1 ms | 249,8 / 254,7 ms | 2 / 2 | 38,400 MB |
| 50.000 Assets, 1 Messgröße, 168 h | 182,5 / 183,7 ms | 226,8 / 231,2 ms | 2 / 2 | 67,200 MB |
| Jahresstatistik, 100 Assets | 919,9 / 945,9 ms | 876,9 / 968,1 ms | 5 / 5 | 0,23 kB |
| Jahresstatistik, 10.000 Assets | 1.927,1 / 2.030,2 ms | 2.424,5 / 2.522,9 ms | 2 / 2 | 0,23 kB |
| Jahreshistogramm, 10.000 Assets | 541,4 / 547,8 ms | 635,6 / 637,5 ms | 2 / 2 | 0,56 kB |
| P/Q/I/U-Korrelation, 100 Assets | 3.698,9 / 3.719,6 ms | 3.745,7 / 4.033,5 ms | 5 / 5 | 0,23 kB |

Bei den numerischen Datenpaketen wird die spaltenorientierte Binärvariante verwendet, bei den Statistiken die spaltenorientierte SQL-/JSON-Variante. Für sehr kleine Wiederholungszahlen ist P95 praktisch der größte beobachtete Wert und keine robuste Aussage über Tail-Latency. Der Rechner war zu Beginn bereits ausgelastet (Load Average 7,80 / 9,32 / 9,34); Browser-Rendering und vollständige Ergebnisgleichheit sind im übermittelten Protokoll nicht nachgewiesen.

## F.5 – 24-Stunden-Block: Datenverarbeitung und Übertragung

50.000 Assets × 24 Stunden × 4 Größen = 4,8 Mio. Werte. P50 der beiden Wiederholungen je Variante:

| Python/Rust-Verarbeitung | Python (M) | Rust (M) | HTTP-Body Python (M) |
|---|---:|---:|---:|
| Zeilen + JSON | 2.408,11 ms | 742,16 ms | 90,45 MB |
| Zeilen + Binär | 1.374,17 ms | 422,39 ms | 38,40 MB |
| Spalten + JSON | 293,73 ms | 480,73 ms | 90,45 MB |
| Spalten + Binär | 189,52 ms | 249,77 ms | 38,40 MB |

Python: 2.408,11 ms / 189,52 ms ≈ **12,7-fach**. Das ist der kombinierte Effekt aus spaltenorientierter Ergebnisübernahme, vektorisierter Zuordnung und Binärübertragung, kein Beleg für einen Speicherarchitekturwechsel. Die Antwort wird rund 57,5 % kleiner. Beide Backends haben im jeweiligen Test dieselbe Rohdatenquelle.

| Betriebskennwert (5 Starts je Backend) | Python | Rust |
|---|---:|---:|
| Backend bereit, P50 | 302,15 ms | 131,05 ms |
| RAM im Leerlauf, P50 | 123,2 MB | 57,6 MB |

## F.6 – Figma-Netzkarte: Größenordnung für RAM und Datentransfer

Reine Float64-Nutzdaten ohne Header, IDs, Zustände, REF-Vergleich oder JavaScript-Objektoverhead:

| Umfang | Eine Messgröße | Vier Messgrößen |
|---|---:|---:|
| 50.000 Assets × 1 Stunde | 0,40 MB | 1,60 MB |
| 50.000 Assets × 24 Stunden | 9,60 MB | 38,40 MB |
| 50.000 Assets × 168 Stunden | 67,20 MB | 268,80 MB |
| 50.000 Assets × 8.760 Stunden | 3,504 GB | 14,016 GB |

Ein Referenz- und ein Outage-Datenblock mit vier Messgrößen benötigen zusammen rechnerisch 76,8 MB pro Tag bzw. 537,6 MB pro Woche. Bei sechs Outage-Szenarien plus einmal REF wären es 268,8 MB pro Tag bzw. 1.881,6 MB pro Woche. Dazu kommen Metadaten, temporäre Arrays, Kompressionspuffer und die SVG-DOM-Struktur. Deshalb sollte eine Cache-Grenze in Bytes und nicht nur in Anzahl von Zeitpunkten definiert werden.

| Beispiel: ungepufferte Übertragung eines Tagesblocks | 38,4 MB binär | 90,45 MB JSON |
|---|---:|---:|
| 100 Mbit/s, theoretisch | 3,07 s | 7,24 s |
| 1 Gbit/s, theoretisch | 0,307 s | 0,724 s |

Reine Übertragungsdauer = Bytes × 8 / Bitrate, ohne Protokollaufwand, Latenz, Kompression oder Verarbeitung. Bei lokalem Loopback ist die nominelle Netzwerkrate nicht der relevante Engpass. Der theoretische Vergleich ist insbesondere für eine zentrale Serverlösung interessant.

## F.7 – Blockgröße, Anschlussdimension und n-1-Daten

Aktuelles QDS-Layout: maximal 1.000 Zeitreihen pro Row Group und sieben Tage (168 Stunden) pro Zeitblock. Bei regelmäßigen stündlichen Daten entspricht ein voller Block 168.000 Werten, 1,344 MB Float64-Nutzdaten beziehungsweise 4,032 MB im unkomprimierten Long-Format. Bei 200.000 Serien und 53 Wochenblöcken ergibt das überschlägig 10.600 Row Groups (abhängig von Blockgrenzen und Laufzeitraum). Dieses Prinzip lässt sich auch für BLOBs oder Array-Chunks nutzen, allerdings mit anderen Index- und Abfragekosten.

Die Annahme von vier Messgrößen pro Asset ist eine Benchmark-Vereinfachung. In einer realen Netzmodellierung können unterschiedliche Betriebsmittelklassen verschiedene Messgrößen und Anschlussseiten besitzen. Ein zusätzlicher vollständiger Messwertkanal bei 50.000 Assets und 8.760 h bedeutet 438 Mio. Werte, 3,504 GB Float64 oder bei 5,66 B/Wert rund 2,48 GB Speicher. Beispielsweise würden drei zusätzliche Kanäle P/Q/I an einer zweiten Anschlussseite (falls für alle 50.000 Assets vorhanden) rund 1,314 Mrd. zusätzliche Werte erzeugen.

n-1 benötigt eine zusätzliche Kontingenzdimension. Rechenbeispiel, keine Messung: 50.000 überwachte Elemente × 100 Kontingenzen × 24 Studienzeiten × 2 Messgrößen = 240 Mio. potenzielle Zellen. Vollständig dicht gespeichert entsprechen allein die Float64-Werte 1,92 GB; ein sparsamer Ergebnissatz mit 1 % tatsächlich gespeicherten Zellen hätte 2,4 Mio. Zellen bzw. 19,2 MB reine Float64-Werte. Zeit-, Kontingenz-, Spalten-ID, Rückgabecodes, Zustände und Nachweise über nicht aufgezeichnete Zellen kommen hinzu. Ob ein sparse-Modell sinnvoll ist, muss fachlich anhand der nativen Ergebnissemantik beurteilt werden; fehlende Werte dürfen nicht durch 0 ersetzt werden.

## F.8 – Welche Zahlen fehlen für einen vollständigen Architekturvergleich?

| Architektur | Speicher auf Jahresdatensatz | API auf Jahresdatensatz | Noch erforderliche vergleichbare Messung |
|---|---|---|---|
| SQLite | 42–44 GB QDS (H) | – | Indexvarianten, Long/Wide, vollständige Import-/Abfragemessung |
| SQLite + Parquet + DuckDB | 9,92 GB Rohdaten (M) | siehe F.4 (M, experimentell) | Produktivpfad inkl. Browser, n-1, Datenqualität |
| SQLite + BLOBs | 7–14 GB bei 4–8 B/Wert (R) | – | Chunk-Größe, Dekompression, SQL-Aggregation |
| Native DuckDB | 7–14 GB bei 4–8 B/Wert (R) | – | Native Kompression, Sortierung, Import, Schreibkoordination |
| SQLite + native DuckDB | 7–14 GB + Metadaten (R) | – | Abfragekosten, Synchronisation, Recovery |
| SQLite + HDF5/Zarr | 7–14 GB bei 4–8 B/Wert (R) | – | Array-Slicing, Sparse-Verarbeitung, SQL-Integration |
| PostgreSQL / TimescaleDB | siehe F.2 (R) | – | Server- und Netzwerkzeit, Kompression, Indizes, parallele Nutzer |
| PostgreSQL + ClickHouse | siehe F.2 (R) | – | Import, Kompression, Materialisierung, Mehrbenutzerlast |

Für alle Varianten: gleicher fachlicher Datensatz, gleichwertige Indizes bzw. Sortierung/Partitionierung, gleiche Antwortmenge, gleiche Hardware und identische numerische Resultate. Speicherbedarf (inkl. Indizes), Peak-RAM, Importzeit, P50/P95/P99, Durchsatz, Sicherungs-/Wiederherstellungszeit und Browser-Rendering getrennt erfassen. Keine erfundenen Latenzen für ungemessene Systeme. Die qualitativen Bewertungen in Abschnitt C werden dadurch nicht zu quantitativen Benchmarks.

**Einordnung:** Die heutige Parquet-Datei ist bereits rund 4,2–4,4-mal kleiner als die für denselben Jahresdatensatz hochgerechnete SQLite-Wertetabelle. Eine native DuckDB-Datei ist eine interessante Ein-Datei-Alternative, aber noch nicht direkt vermessen. Eine Technologieentscheidung zwischen den acht Architekturen lässt sich aus den bisherigen Daten nicht abschließend ableiten.

# Quellen und Grenzen

- [Multi-Source Intelligence Dashboard – DATABASE.md](https://github.com/hibra20/grid-analysis/blob/8c4a95580b84709aa0ca26ea9837aa8390a32e17/docs/DATABASE.md)
- [Multi-Source Intelligence Dashboard – STORAGE.md](https://github.com/hibra20/grid-analysis/blob/8c4a95580b84709aa0ca26ea9837aa8390a32e17/docs/STORAGE.md)
- [Multi-Source Intelligence Dashboard – values.py](https://github.com/hibra20/grid-analysis/blob/8c4a95580b84709aa0ca26ea9837aa8390a32e17/backend/app/simulation/values.py)
- [Multi-Source Intelligence Dashboard – maps.py](https://github.com/hibra20/grid-analysis/blob/8c4a95580b84709aa0ca26ea9837aa8390a32e17/backend/app/simulation/maps.py)
- [DuckDB – Why DuckDB](https://duckdb.org/why_duckdb)
- [DuckDB – FAQ](https://duckdb.org/faq)
- [DuckDB – Concurrency](https://duckdb.org/docs/current/connect/concurrency)
- [DuckDB – SQLite Extension](https://duckdb.org/docs/2.0/core_extensions/sqlite)
- Weiterführende Produktdokumentation: [SQLite](https://sqlite.org/docs.html), [HDF5](https://www.hdfgroup.org/solutions/hdf5/), [Zarr](https://zarr.dev/), [PostgreSQL](https://www.postgresql.org/docs/), [Timescale](https://docs.timescale.com/), [ClickHouse](https://clickhouse.com/docs).

Die Architekturvarianten und die qualitative Matrix sind Vorschläge zur technischen Diskussion. Die bisherige Beschreibung wurde um die DuckDB-Einführung und präzisere Hinweise zu Dateisicherung und Schreibkoordination ergänzt. Die Mermaid-Diagramme sind editierbarer Markdown-Quelltext; ein Markdown-Renderer mit Mermaid-Unterstützung ist für die grafische Darstellung erforderlich. Es wurden keine Änderungen am Repository vorgenommen.
