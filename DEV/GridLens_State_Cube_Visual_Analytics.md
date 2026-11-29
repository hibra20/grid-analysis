# GridLens – State Cube & Visual Analytics Architecture

**Arbeitsentwurf v0.2 | 28.11.2026 | Zielbild zur gemeinsamen Abstimmung**

Schwerpunkt: 2×2-State-Matrix, n-1-Analyse, Wiederverwendung von Netzberechnungen und mehrstufige analytische Speicherarchitektur nach den Prinzipien von imMens und Falcon. Dieser Entwurf erweitert `GridLens_State_Cube_Architektur.md` (v0.1) und konkretisiert die bereits dokumentierte GridLens-Datenarchitektur. Er ist kein Implementierungsauftrag und beschreibt keine bereits vollständig realisierte Funktionalität.

## 1. Entwicklungsziel

**Einmal berechnen. Einmal autoritativ speichern. Gemeinsam auswerten. Interaktiv visualisieren.**

GridLens soll aus den vorhandenen PowerFactory-Ergebnissen ein einheitliches Analysemodell bilden. Die 2×2-State-Matrix bleibt die fachliche Leitstruktur. Der State Cube ist der gemeinsame multidimensionale Ergebnisraum hinter dieser Matrix; er ist keine zusätzliche physische Vollkopie der Ergebnisse.

| Ebene | Ziel | Veränderung löst aus |
|---|---|---|
| Netzberechnung | Identische Netzberechnungen wiederverwenden | Neue physikalische Eingangsdaten oder fehlende Berechnungsabdeckung |
| Rohdaten | Autoritative native Werte und Zustände erhalten | Neue bzw. ergänzende Ergebnisrevision |
| Analytik | Gleiche fachliche Auswertung nur einmal ableiten | Neue Ergebnisse, geänderte Kriterien oder neue Fragestellung |
| Interaktion | Nur benötigte Datenblöcke übertragen und darstellen | Auswahl, Filter, Zoom, Wechsel der aktiven Ansicht |

Keine Rust-Migration, kein zusätzlicher OPF-Optimierer, keine zwingend neue Datenbanktechnologie. SQLite, Parquet, DuckDB, Arrow/NumPy, FastAPI und React bleiben die Ausgangsarchitektur. Eine gezielte Erweiterung von n-1 nach Parquet ist das Ziel aus DATA-05, nicht als bereits abgeschlossen zu verstehen.

## 2. State-Matrix: vier Netzzustände, vier Vergleichskanten

![State-Matrix als Ergebnisraum](GridLens_State_Cube_Bilder/01-state-matrix.svg)

*Eigene schematische Darstellung; die vier Zustände haben nicht zwingend dieselbe Zeit- oder Ergebnisabdeckung.*

```mermaid
flowchart TD
  A["n-0: REF · QDS"] -->|"Freischalteffekt"| B["n-0′: OUTAGE · QDS"]
  A -->|"Kontingenzeffekt REF"| C["n-1: REF · Sweep"]
  B -->|"Kontingenzeffekt OUTAGE"| D["(n-1)′: OUTAGE · Sweep"]
  C -->|"Freischalteffekt bei gleicher Kontingenz"| D
  A & B & C & D --> E["Ein gemeinsamer logischer State Cube"]
  E --> F["Gemeinsame Vergleichs- und Qualitätslogik"]
```

| Zustand | Physikalische Bedeutung | Bei fester Messgröße und festem Szenario |
|---|---|---|
| n-0 | Referenz, ohne zusätzliche geplante Freischaltung | Matrix: Asset × Zeit |
| n-0′ | Planungsfall mit geplanter Freischaltung | Matrix: Asset × Zeit |
| n-1 | Referenz unter zusätzlicher Kontingenz | 3D-Cube: Asset × Zeit × Kontingenz |
| (n-1)′ | Planungsfall unter zusätzlicher Kontingenz | 3D-Cube: Asset × Zeit × Kontingenz |

Feste Hintergrundfreischaltungen gelten entsprechend der jeweiligen Berechnungsdefinition. Die Pfeile sind fachliche Vergleiche, keine weiteren physikalischen Netzberechnungen. QDS und Sweep sind eigenständige native Berechnungen; ein DAG-Pfeil zwischen ihnen bezeichnet eine fachliche Abhängigkeit, nicht automatisch die Wiederverwendung eines Solver-Zustands.

## 3. Was genau ist eine Zelle im State Cube?

### 3.1 Die drei Kernachsen der n-1-Analyse

Für einen festen n-1-Ergebnisbestand und eine feste Messgröße gilt:

```text
N[a, t, c] = nativer Messwert des Betriebsmittels a
             zum Studienzeitpunkt t unter Kontingenz c

                         Kontingenz c
                           /-------/|
                          /-------/ |
                         /-------/  |
           Asset a      +-------+   |
              ↑         | · · · |   |
              |         | · X · |  /
              |         | · · · | /
              +-------> +-------+/
                        Zeit t

X = z. B. Leitung L17, 12.06.2027 14:00 UTC, Ausfall L08:
    125 % Auslastung (nativer gültiger Wert)
```

Die Achsen haben unterschiedliche Semantik: Zeit ist geordnet, Assets und Kontingenzen sind diskrete fachliche Identitäten. Eine Kontingenz kann aus mehreren ausfallenden Betriebsmitteln bestehen. Die Kontingenz-ID bezeichnet die vollständige Definition, nicht nur den Anzeigenamen.

### 3.2 Mehrdimensionaler Ergebnisraum analog zur imMens-Abbildung

![Fünfdimensionaler n-1-Ergebnisraum](GridLens_State_Cube_Bilder/03-fuenfdimensionaler-n1-cube.svg)

Ein Szenario und eine Modellrevision seien festgelegt. Dann lässt sich der n-1-Ergebnisraum als Familie von 3D-Würfeln darstellen:

```text
                         Messgröße
                  L (Auslastung)      U (Spannung)
State n-1         Cube(a,t,c)         Cube(a,t,c)
State (n-1)′      Cube(a,t,c)         Cube(a,t,c)
```

Zwei innere Achsen (Zeit, Asset) und die Kontingenzachse bilden jeweils einen 3D-Würfel. State und Messgröße ergänzen ihn zu einem logischen 5D-Raum. Zusätzliche Szenarien und Anschlussseiten erweitern die Familie, ohne dass der gesamte Raum physisch dicht gespeichert werden muss. Die beiden QDS-Zustände bleiben eigenständige 2D-Matrizen. Es wäre falsch, ihre Werte für jede Kontingenz zu duplizieren.

Wichtig: L gilt beispielsweise für Leitungen/Transformatoren, U für elektrische Knoten. Die unterschiedlichen anwendbaren Asset-Mengen werden berücksichtigt; die schematisch gleich großen Würfel sind keine Aussage über tatsächliche Dimensionen.

### 3.3 Fachliche und technische Dimensionen

| Attribut | Rolle | Beispiel |
|---|---|---|
| Analyse, Modellrevision | Kontext / Provenienz | Planung 2027, Modell R03 |
| Szenario | Sicht auf Ergebnisbestände | S01 |
| State | Semantische Rolle im Szenario | (n-1)′ |
| Resultat-ID | Physische Berechnungsidentität | result_0042 |
| Asset / Element | Fachliche Identität und Repräsentation im Modell | L17 |
| Messgröße / Anschluss | Definition der nativen Spalte | L, ohne Anschlussdimension |
| Studienzeitpunkt | Native Zeit, UTC | 2027-06-12 14:00 |
| Kontingenz | Vollständige Ausfalldefinition | C08 = Ausfall L08 |
| Messwert / Einheit | Unverändertes natives Ergebnis | 125 % |
| Qualität / Präsenz / Code | Nachweis, ob und wie ein Wert vorliegt | value |

Logische Rohdatenschlüssel (schematisch): QDS `(result_id, t, series_id)` und n-1 `(result_id, t, contingency_id, column_id)`. Serien-/Spaltendefinitionen lösen Asset, Messgröße, Einheit und Anschluss auf. Szenario, State und Analyse werden über Referenzen auf Ergebnismengen aufgelöst. Dadurch kann derselbe REF-Bestand mehreren Szenarien zugeordnet werden. Kalenderattribute leiten sich aus der Zeit ab, nicht aus duplizierten Rohdaten. Dauer und erwartetes Zeitraster bleiben explizit.

## 4. Berechnungswiederverwendung: State Cube beginnt vor dem Import

Im geprüften GridLens-Stand [`c30e69e`](https://github.com/hibra20/grid-analysis/commit/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e) werden gleiche QDS-Szenarien innerhalb einer Analyse wiederverwendet. `calculate_n1_case()` nutzt einen Cache auf der Grundlage von `tuple(times)`; unterschiedliche, teilweise überlappende Referenzzeitmengen werden damit nicht allgemein zusammengeführt. [Code, Zeilen 12701–12736](https://github.com/hibra20/grid-analysis/blob/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e/powerfactory/gridlens_runtime.py#L12701-L12736).

```mermaid
flowchart TD
  P["Berechnungsplan aller Szenarien"] --> R["Gemeinsame n-0 REF"]
  P --> U["Vereinigung benötigter n-1-Referenzzeitpunkte"]
  P --> S1["n-0′ / (n-1)′ S01"]
  P --> S2["n-0′ / (n-1)′ S02"]
  U --> K{"Identität und Abdeckung nachgewiesen?"}
  K -->|"Vorhanden"| EXIST["Vorhandene Referenzblöcke"]
  K -->|"Fehlt"| CALC["Nur fehlende kompatible Fälle berechnen"]
  R & EXIST & CALC & S1 & S2 --> REG["Ergebnisregister mit Abdeckung und Provenienz"]
  REG --> A["State Matrix S01"]
  REG --> B["State Matrix S02"]
```

Beispiel: drei Freischaltungen von je 168 Stunden, deren Starts jeweils 84 Stunden auseinanderliegen. Ohne zeitpunktübergreifende Wiederverwendung sind 504 Referenzzeitpunkte erforderlich, mit Vereinigung 336. Bei 100 Kontingenzen entspricht das rechnerisch 50.400 statt 33.600 Referenz-Kontingenzpaaren. Die 33,3 % sind die Reduktion der Paarzahl, keine gemessene PowerFactory-Laufzeitersparnis.

Eine Wiederverwendung verlangt identische oder nachweislich äquivalente Modellrevision, Parameter, Eingangszeitreihen, Hintergrundfreischaltungen, Kontingenzdefinitionen, Solver-/Aufzeichnungseinstellungen, relevante Initialisierung und Reglerzustände. Gleiche Zeitstempel allein genügen nicht. Insbesondere bei pfadabhängiger QDS und zeitabhängigen Reglern müssen segmentweise Wiederverwendung und separate Sweep-Batches nativ validiert werden. Unbekannte oder fehlgeschlagene Fälle zählen nicht als vollständige Abdeckung. Der bestehende Pfad-/Freischaltfingerprint genügt nicht als vollständiger persistenter Berechnungsschlüssel.

## 5. Durchgerechnetes n-1-Beispiel: vom Rohwert zur Erkenntnis

Alle Zahlen dieses Kapitels sind **fiktiv**. Zwei Leitungen A/B, zwei Kontingenzen C1/C2 und zwei aufeinanderfolgende Stunden t0/t1; Grenzwert 100 %, alle Kombinationen anwendbar, außer ausdrücklich fehlenden oder zensierten Werten.

| Zeit | Asset | Kontingenz | n-1 REF | (n-1)′ OUTAGE | Δ bei gleicher Kontingenz | Befund |
|---|---|---|---:|---:|---:|---|
| t0 | A | C1 | 95 % | 125 % | +30 pp | neu |
| t0 | A | C2 | 80 % | 90 % | +10 pp | innerhalb Grenze |
| t0 | B | C1 | 90 % | 92 % | +2 pp | innerhalb Grenze |
| t0 | B | C2 | 115 % | 108 % | −7 pp | verbessert, weiterhin verletzt |
| t1 | A | C1 | 105 % | 120 % | +15 pp | verschärft |
| t1 | A | C2 | ≤80 %* | 95 % | unbekannt | beide innerhalb Grenze* |
| t1 | B | C1 | fehlt | 105 % | unbekannt | Verletzung, Ursache unbekannt |
| t1 | B | C2 | 102 % | 98 % | −4 pp | beseitigt |

\* Nur unter nachgewiesener nativer Aufzeichnungsgrenze und bestätigter Ergebnispräsenz; keine rekonstruierte exakte Zahl. Dieses Beispiel nimmt für die zensierte Zelle einen gesicherten oberen Grenzwert von 80 % an. Nicht jede sparse Zelle hat diese Bedeutung.

### 5.1 Slice: ein tatsächlich berechneter Netzzustand

Fixiere t0 und C1. Dann enthält die Figma-Netzkarte für (n-1)′ die Auslastungen A = 125 % und B = 92 %. Beide stammen aus demselben physikalischen Kontingenzfall.

### 5.2 Projektion: Worst Case über Kontingenzen

Fixiere t0, aggregiere mit MAX über C1/C2. A = 125 % (C1), B = 108 % (C2). Die Karte ist nun eine **Worst-Case-Hülle**, kein physikalisch gleichzeitig auftretender Netzzustand. Beide auslösenden Kontingenzen müssen beim Drill-down erhalten bleiben.

### 5.3 Roll-up: Kontingenz × Asset über den Zeitraum

| (n-1)′ | A: Maximum / Dauer / Intensität | B: Maximum / Dauer / Intensität |
|---|---|---|
| C1 | 125 % / 2 h / 45 pp·h | 105 % / 1 h / 5 pp·h |
| C2 | 95 % / 0 h / 0 pp·h | 108 % / 1 h / 8 pp·h |

Die Intensität addiert die Überschreitung je gewichteter Studienzeitstunde: für A/C1 (125−100)×1 + (120−100)×1 = 45 pp·h. Sie ist keine thermische Alterungsberechnung. Die Summe über alle Paare beträgt 58 pp·h; sie ist kontingenzbezogene Studienzeitintensität, keine reale Jahresbelastung.

### 5.4 Drei unterschiedliche Dauerbegriffe

- Kalenderstunden mit mindestens einer Verletzung: 2 h (t0 und t1).
- Asset-Stunden mit mindestens einer verletzenden Kontingenz: 4 Asset·h (A und B in beiden Stunden).
- Asset-Kontingenz-Studienzeitstunden oberhalb der Grenze: 4 Asset·Kontingenz·h.

Die letzten beiden Zahlen stimmen hier zufällig überein. Sie sind allgemein nicht identisch. Keine Ausfallwahrscheinlichkeit aus solchen Anzahlen ableiten.

### 5.5 Paarbildung vor Aggregation

In 6 von 8 Kombinationen liegen exakte REF/OUTAGE-Paare vor. Eine Kombination ist zensiert, eine hat einen fehlenden Referenzwert. Ein Delta-Histogramm darf nur die 6 exakten Paare verwenden und muss die Abdeckung ausweisen. Die bereits bekannte Überlastung von B/C1 bei t1 bleibt ein Befund, obwohl ihre Ursache ohne REF nicht abschließend zugeordnet werden kann.

## 6. State-Matrix mathematisch auswerten

Seien `x00`, `x10`, `x01` und `x11` die Werte n-0, n-0′, n-1 und (n-1)′ für dieselbe Größe, dasselbe Asset, denselben Zeitpunkt und in den beiden Sweeps dieselbe Kontingenz.

- Freischalteffekt ohne Kontingenz: `x10 − x00`.
- Freischalteffekt mit Kontingenz: `x11 − x01`.
- Kontingenzeffekt ohne Freischaltung: `x01 − x00`.
- Kontingenzeffekt mit Freischaltung: `x11 − x10`.
- Wechselwirkung: `I = x11 − x10 − x01 + x00`.

Beispiel für A/C1/t0: QDS 70 % / 85 %, n-1 95 % / 125 %. Die vier Kanten ergeben +15, +30, +25 und +40 pp. Der zusätzliche Wechselwirkungseffekt beträgt +15 pp. Er zeigt für diese Auslastungsgröße eine stärkere Kontingenzreaktion mit Freischaltung. Keine zusätzliche PowerFactory-Berechnung nötig.

Diese Differenz-von-Differenzen setzt identische fachliche Bezugspunkte voraus. Keine Differenz aus unabhängig aggregierten Maxima als zeitgleicher Effekt interpretieren. Die Größe ist ein deskriptiver Interaktionsbefund, keine universelle kausale Zerlegung des AC-Netzverhaltens. Spannungsverschlechterung ist anhand des Abstands zum zulässigen Band zu bewerten, nicht allein am Vorzeichen einer Spannungsdifferenz.

## 7. Vom vollständigen Cube zu Sub-Cubes und Data Tiles

![n-1-Cube und analytische Projektionen](GridLens_State_Cube_Bilder/02-cube-projektionen.svg)

**Slice** fixiert eine Achse (z. B. Kontingenz). **Dice** wählt einen Teilraum (z. B. sieben Tage und ein Netzgebiet). **Roll-up** aggregiert eine oder mehrere Achsen (z. B. Maximum über Kontingenzen). **Drill-down** geht zur höheren Auflösung oder zur einzelnen Zelle zurück. **Tile** ist ein begrenzter adressierbarer Teil einer Projektion, nicht automatisch eine Parquet-Row-Group.

```mermaid
flowchart TD
  FULL["Logischer Cube: State × Messgröße × Asset × Zeit × Kontingenz"] --> A["Slice: Kontingenz c fixieren"]
  FULL --> B["Roll-up: über Zeit aggregieren"]
  FULL --> C["Roll-up: über Assets aggregieren"]
  FULL --> D["Paare: REF ↔ OUTAGE"]
  A --> A1["Zeit × Asset"]
  B --> B1["Kontingenz × Asset"]
  C --> C1["Zeit × Kontingenz"]
  D --> D1["Delta × Zeit / Asset / Kontingenz"]
  A1 & B1 & C1 & D1 --> T["Data Tiles: Teilbereiche in benötigter Auflösung"]
  T --> UI["Verknüpfte Visualisierungen"]
```

### 7.1 Vorgeschlagene analytische Sub-Cubes

Alle Projektionen haben einen expliziten Ergebnis-/State-/Szenario-/Messgrößen-/Anschluss- und Bewertungsbezug. Die C01–C06 sind logische Sichtdefinitionen, keine verbindliche Vorgabe für sechs physische Tabellen.

| ID | Freie Achsen | Fixierte / aggregierte Achsen | Wichtige Kennwerte | Ansicht |
|---|---|---|---|---|
| C01 | Zeit × Asset | c fix oder ausdrücklich MAX über c | Werte, Max, auslösende c, Qualität | Netzkarte, Zeitreihe |
| C02 | Kontingenz × Asset | Zeitfenster aggregiert | Max, Dauer, Intensität, Peak-Zeit, Abdeckung | Heatmap, Sankey, Rangliste |
| C03 | Zeit × Kontingenz | Asset-Menge aggregiert | verletzende Assets, Peak und Ausmaß, Abdeckung | Kritischer Jahreskalender |
| C04 | Zeit × Asset × c / gebinnte Wertpaare | State-Paare bei identischen Schlüsseln | Δ, Paarabdeckung, neu/verschärft/verbessert | State-Matrix, Delta-Karte, Joint/Hexbin |
| C05 | Zeit × Grid/Spannungsebene | Asset-Gruppen | Dauer, Intensität, eindeutige Anzahlen | Netzgebietsauswertung |
| C06 | Zeit × Asset × c | alle vier States paarweise ausgerichtet | Wechselwirkung, Abdeckung | Empfindlichkeitsanalyse |

Nicht jeder Sub-Cube muss ständig materialisiert sein. C01–C04 sind Kandidaten für den ersten Untersuchungsumfang; C05/C06 nach fachlicher Abstimmung. Eine Projektion ohne Kontingenzachse kann nicht nachträglich beliebig nach Kontingenzen gefiltert werden. Dann muss eine feinere Projektion oder der Rohbestand herangezogen werden. Auch gemeinsame Selektionen aus verschiedenen Plots müssen Schnittmengen auf derselben fachlichen Population darstellen.

### 7.2 Data Tiles: zwei Ebenen sauber trennen

| Art | Inhalt | Funktion |
|---|---|---|
| Physischer Raw Block | Native Werte, Schlüssel, Präsenz und Zustände | Verlustfreie Speicherung und Pruning |
| Analytisches Tile | Gefilterte bzw. aggregierte Projektion mit Coverage und Semantik | Schneller Zugriff, Übertragung und Rendering |

Ein Rohdatenblock kann mehrere analytische Tiles speisen. Ein Tile kann auch aus mehreren Rohdatenblöcken entstehen. Abgeleitete Sichten sind regenerierbar; keine zweite autoritative Rohdatenquelle.

Beispiel für einen *hypothetischen*, nicht festgelegten n-1-Block: 24 Zeitpunkte × 1.000 Assets × 10 Kontingenzen × eine Messgröße = 240.000 potenzielle Zellen, 1,92 MB bei dichtem Float64, ohne Schlüssel und Qualität. Ein Kartenblock mit festem c, denselben 24 Zeitpunkten und 1.000 Assets enthält nur 24.000 Werte bzw. 192 kB. Die Abfrage muss nicht den gesamten Jahreswürfel an den Browser übertragen.

Ein Tile wird durch Resultatrevisionen, fachliche Sicht, Zeitbereich und Auflösung, Asset-/Kontingenzbereiche, Messgröße, Anschluss, Filter, Bin-Raster, Aggregationsregel und Kriterienprofil identifiziert. Native Zeit- und Kontingenzreferenzen bleiben für den Drill-down erhalten. Teilaggregate können nicht beliebig für andere Filter umgedeutet werden.

### 7.3 Auflösungsstufen

| Stufe | Zeitauflösung | Beispiel |
|---|---|---|
| L0 Übersicht | Monat / Woche | State-Matrix und kritische Jahresperioden |
| L1 Analyse | Tag | Engpassepisoden und Kontingenz-Hotspots |
| L2 Detail | Stunde oder natives Raster | Kartenblock, n-1-Heatmap |
| L3 Evidenz | Exakte native Zelle | Wert, Code, Kontext, Qualität, Zeit, Kontingenz |

Die Auflösung der Visualisierung ist nicht die Auflösung der physikalischen Berechnung. Keine Ausdünnung der verbindlichen Rohdaten. Ein grober Überblick muss bekannte Extremwerte und kritische Befunde erhalten. Provisorische oder geschätzte Sichten deutlich kennzeichnen.

## 8. Größenordnung: warum ein dichter Vollwürfel nicht sinnvoll ist

Rechnerischer Maximalfall (hypothetisch): 50.000 überwachte Assets, 100 Kontingenzen, 2 Messgrößen je Asset, stündliche Studienzeitpunkte. In echten Modellen sind nicht beide Größen auf allen Assets anwendbar. GB dezimal, Float64 ohne Zusatzinformationen.

| Zeitraum | Potenzielle Zellen je n-1-State | Dicht, nur Float64 | Bei hypothetisch 1 % gespeicherter Zellen, nur Float64 |
|---|---:|---:|---:|
| 24 h | 240 Mio. | 1,92 GB | 19,2 MB |
| 168 h | 1,68 Mrd. | 13,44 GB | 134,4 MB |
| 8.760 h | 87,6 Mrd. | 700,8 GB | 7,008 GB |

Zwei volle n-1-States ergäben 1,4016 TB reine dichte Messwerte. Die 1-%-Annahme ist keine reale Sparse-Quote oder Dateigrößenprognose. IDs, Status, Präsenz, Index, Dateioverhead und Kompression sind zusätzlich zu berücksichtigen. REF-Ergebnisse können geteilt und n-1 auf die erforderlichen Studienfenster begrenzt werden.

Auch Materialisierung kostet Speicher: eine volle Kontingenz×Asset-Projektion mit 50.000 × 100 = 5 Mio. Buckets und drei Float64-Kennwerten benötigt rechnerisch 120 MB allein für die Kennwerte. Zeit-, State-, Größen- und Filtervarianten erhöhen den Umfang. Deshalb keine pauschale Vorberechnung aller Dimensionenkombinationen.

### 8.1 Sparse-Semantik: nicht gespeichert ist nicht automatisch Null

| Zustand | Aussage / Behandlung |
|---|---|
| `value` | Exakte native Zahl, einschließlich echter 0 |
| `not_recorded` | Nur bei nachgewiesener Aufzeichnungssemantik und Präsenz als zensierter Wert / bekannte Schranke behandeln |
| `missing_row`, `missing_column` | Kein hinreichender Messnachweis |
| Nicht berechnet / nicht konvergiert | Kein bestätigtes Ergebnis |
| Nicht anwendbar | Kontingenz oder Messgröße nicht anwendbar, begründen |
| Geplant abgeschaltet | Gesonderter betrieblicher Zustand |
| Unbeabsichtigt ausgefallen / spannungslos | Technischer Befund, nicht wegfiltern |
| Unbekannt | Kein ausreichender Nachweis |

Die Grundidee von imMens, leere Zähl-Bins platzsparend zu speichern, ist nicht unmittelbar auf sparse PowerFactory-Ergebnisse übertragbar. Ein fehlender Eintrag kann mehrere Ursachen haben. Präsenzinformationen, native Codes, Aufzeichnungsgrenzen, Abdeckung und Fehlerzustände bleiben getrennt erhalten.

## 9. Mehrstufige analytische Speicherarchitektur

```mermaid
flowchart TD
  PF["PowerFactory: native QDS und n-1 Sweeps"] --> IMP["Import · Identität · Präsenz · Qualität"]
  IMP --> REG[("SQLite: Result Registry, Modell, Assets, Topologie, Kontingenzen")]
  IMP --> RAW[("L1: Parquet · QDS und sparse n-1 · native Daten")]
  REG & RAW --> DB["DuckDB: Logical State Cube, gemeinsame Paarbildung"]
  DB --> MAT[("L2: Materialized Sub-Cubes · ausgewählte exakte Aggregate")]
  MAT & DB --> IDX["L3: Dynamic Query Index · Data Tile Cache"]
  IDX --> API["FastAPI · Arrow/NumPy · binäre API / JSON"]
  API --> CLIENT["L4: React · Typed Arrays · Tile Cache · Prefetch"]
  CLIENT --> MATRIX["State-Matrix"]
  CLIENT --> MAP["Figma-Netzkarte"]
  CLIENT --> CHARTS["Custom Charts, Heatmap, Kalender"]
  MATRIX & MAP & CHARTS -. "Auswahl" .-> CLIENT
```

### 9.1 Aufgaben der Schichten

| Schicht | Persistenz | Inhalt und Verantwortung |
|---|---|---|
| L0 – Calculation Registry | SQLite | Berechnungsschlüssel, Modellrevision, Ergebnisreferenzen, Abdeckung, Provenienz; gemeinsame REF-Zuordnung |
| L1 – Raw Result Store | Parquet + relationale Dimensionen | Native QDS-Werte und künftig sparse n-1-Rohwerte einschließlich Präsenz/Status; historisches SQLite weiterhin lesbar |
| L2 – Derived Result Store | SQLite oder Parquet je nach Größe | Ausgewählte Sub-Cubes, Grenzwertauswertungen, Peak-Referenzen, Dauer/Intensität, Vergleichsabdeckung |
| L3 – Query/Tile Layer | Begrenzter RAM-Cache, optional regenerierbare persistente Tiles | Ad-hoc-Abfragen, dynamische Indizes, wiederverwendete gefilterte Blöcke, Priorisierung aktiver Sicht |
| L4 – Visual Layer | Begrenzter Browser-Cache | Typed Arrays, lokale Interaktion, gemeinsame Selektion, Rendering und Prefetching |

DuckDB ist die eingebettete analytische Engine über den gespeicherten Daten und keine zwingende zweite persistente Datenbank. Arrow/NumPy sind der spaltenorientierte Verarbeitungspfad; die binäre API bleibt optional neben JSON. Figma-SVG beschreibt die Geometrie, nicht das physikalische Netzmodell. Die Zuordnung zu Assets und Elementen erfolgt gemäß DATA-01/02.

### 9.2 Welche Kennwerte lassen sich exakt zusammenführen?

| Kennwert | Roll-up-Regel / erforderliche Information |
|---|---|
| Max/Min | Extremwert der Teilblöcke, mit tatsächlicher Zeit-/Kontingenz-ID und deterministischer Tie-Regel |
| Zeitgewichteter Mittelwert | Summe(value × Dauer) / Summe(gültiger Dauer), nicht Mittelwert von Mittelwerten |
| Überschreitungsdauer / Intensität | Summe über disjunkte passende Fälle; gleiches Kriterienprofil und gleiche Population |
| Kalenderstunden mit Verletzung | Vereinigung von Zeitintervallen, keine Addition über Assets/Kontingenzen |
| Eindeutige betroffene Assets / Kontingenzen | Mengenvereinigung oder exakte Abfrage, keine Summe von Teilzählungen |
| Quantile / frei gewählte Grenzwerte | Hinreichende exakte Detaildaten; Approximation nur ausdrücklich gekennzeichnet |
| Zeitgleiche Deltas | Zuerst gültige Paare bilden, danach aggregieren |
| KDE / Dichtekontur | Statistische Schätzung; nicht zum verbindlichen Sicherheitsnachweis verwenden |
| Episoden | Zusammenführung über Blockgrenzen; fehlende Zeiten nicht überbrücken |

### 9.3 Invalidierung und Aktualisierung

- Änderung des Darstellungsstils: kein erneuter Datenbankscan erforderlich, sofern passende Werte bereits vorhanden sind.
- Änderung der Selektion: L3/L4-Tile wiederverwenden oder gezielt ergänzen; veraltete Anfragen verwerfen.
- Änderung eines Bewertungsgrenzwerts: betroffene L2/L3-Ableitungen invalidieren; native Netzwerte bleiben bestehen.
- Neue Ergebnisrevision: neue Referenzen und Provenienz registrieren; abhängige Ableitungen erneuern, alte Ergebnisse nicht überschreiben.
- Neue physikalische Eingangsdaten: Calculation Registry entscheidet über sichere Wiederverwendung oder erforderliche Berechnung.

Cache-Schlüssel müssen die fachliche Definition vollständig abbilden. Insbesondere darf ein Worst-Case-Tile nicht als Single-Contingency-Tile wiederverwendet werden. Ergebnisse unterschiedlicher Qualitätsabdeckung sind nicht austauschbar.

## 10. Wissenschaftliche Grundlage: imMens (2013)

**Zhicheng Liu, Biye Jiang, Jeffrey Heer: imMens – Real-time Visual Querying of Big Data.** Computer Graphics Forum, EuroVis 2013. [DOI 10.1111/cgf.12129](https://doi.org/10.1111/cgf.12129) · [Projektseite Stanford](https://vis.stanford.edu/projects/immens/index.html) · [Originalarbeit](https://datavis.cs.columbia.edu/files/papers/immens.pdf), insbesondere Abschnitt 5.2, Abbildung 5.

| Publizierter Befund | Bedeutung |
|---|---|
| Rund 50 FPS | Interaktives Brushing & Linking zwischen zahlreichen Visualisierungen unter den publizierten Testbedingungen |
| Tausende bis Milliarden Datensätze | Untersuchte Skalierung der interaktiven Operation auf vorbereiteten Daten |
| 312,5 Mio. → 500.000 Zellen | Rechnerisches Beispiel bei 5 Dimensionen mit je 50 Bins und vier benötigten 3D-Projektionen; keine gemessene allgemeine Speicherersparnis |

Die bereitgestellte Vorlage zeigt genau diese Zerlegung. Die Autoren organisieren voraggregierte mehrdimensionale Projektionen in Tiles und verwenden browserseitige GPU-Verarbeitung, um ausgewählte Bereiche rasch zusammenzufassen. Die Tile-Größe orientiert sich an der Abfrage- und Darstellungsauflösung. [Abbildung 5 im Original](https://datavis.cs.columbia.edu/files/papers/immens.pdf#page=6).

**Übertragung auf GridLens (Entwurf):** Häufig benötigte n-1-Projektionen selektiv erzeugen, die für verknüpfte Filter erforderlichen Dimensionen erhalten und daraus kleinere Datenausschnitte bereitstellen. Keine dichte Materialisierung des vollständigen State Cube. Die vollständige native Evidenz bleibt in L1 verfügbar. imMens behandelt gebinnte Zählungen; GridLens benötigt zusätzlich fachlich korrekte Maxima, gewichtete Dauer, Paarbildung und Qualitätszustände. Der Reduktionsfaktor der Forschungsarbeit ist daher nicht auf GridLens übertragbar.

## 11. Wissenschaftliche Grundlage: Falcon (2019)

**Dominik Moritz, Bill Howe, Jeffrey Heer: Falcon – Balancing Interactive Latency and Resolution Sensitivity for Scalable Linked Visualizations.** ACM CHI 2019. [DOI 10.1145/3290605.3300924](https://doi.org/10.1145/3290605.3300924) · [Projektseite University of Washington](https://idl.uw.edu/papers/falcon).

| Publizierter Befund | Bedeutung |
|---|---|
| 180 Mio. Flüge | Beispiel der browserbasierten Visualisierung gebinnter Aggregationen, Abbildung 1 |
| 50 FPS | Publizierte Interaktionsrate für pixelgenaues Brushing & Linking über mehrere Ansichten |
| Millionen bis Milliarden Datensätze | Skalierung mit browserseitiger oder datenbankgestützter Aggregation |

Falcon vermeidet die Vorberechnung aller möglichen Sichten: die aktuell bediente Visualisierung bestimmt, welche Interaktionsindizes benötigt werden. Beim Ansichtswechsel wird zunächst eine gröbere interaktive Auflösung bereitgestellt und später verfeinert. Prefetching und clientseitige Zustände reduzieren wiederholte Abfragen. Diese Ergebnisse betreffen gebinnte Visualisierungen, nicht vollständige AC-Lastflüsse oder SVG-Karten mit 50.000 Objekten.

**Übertragung auf GridLens (Entwurf):** aktive Sicht erkennen (z. B. Kontingenzmatrix, Zeitnavigator, Joint Plot), zugehörige Tiles bevorzugt laden, erwartete Nachbarzeitpunkte vorbereiten und bei Wechsel des Filterkontexts neu indexieren. Eine grobe oder approximative Visualisierung darf niemals ein ungeklärtes technisches Urteil als gesichert darstellen. Exakte Bewertung und native Drill-down-Abfrage sind eigenständige Anforderungen.

## 12. Kombination imMens + Falcon für GridLens

| Aspekt | imMens | Falcon | Vorgeschlagenes GridLens-Ziel |
|---|---|---|---|
| Vorberechnung | Multivariate Projektionen | Aktive Sicht statt Vollvorberechnung | Häufige exakte Sub-Cubes, dynamische Restabfragen |
| Interaktion | Daten-Tiles, lokale Aggregation | Aktive Indizes, Prefetch | Geteilter Filterkontext, aktive Tiles, zeitblockbasierter Cache |
| Auflösung | Bins / Zoom | Progressive Verfeinerung | Übersicht, Tag, native Stunde, exakter Zellnachweis |
| Rohdaten | Ausgangsbasis der gebinnten Ansichten | Backend für große Datenmengen | Unveränderliche native PowerFactory-Ergebnisse |
| Validität | Visual Analytics | Visual Analytics | Zusätzlich vollständige fachliche und technische Nachvollziehbarkeit |

**Hybridstrategie:** imMens-artige materialisierte Projektionen dort, wo sie häufig genutzt werden und exakt zusammenführbar sind; Falcon-artige dynamische Indizes und progressive Ladepfade dort, wo die Filterkombinationen nicht sinnvoll vollständig vorbereitet werden können. Beide Ansätze sind wissenschaftliche Inspiration, keine vorgegebene Implementierung oder Performancegarantie.

50 FPS entsprechen rechnerisch 20 ms je dargestelltem Frame. Das heißt nicht, dass jede SQL-Abfrage oder jedes Laden eines neuen Tiles in 20 ms abgeschlossen sein muss. Relevant sind getrennt: erstmalige Datenbereitstellung, lokale Interaktion, Filterwechsel, progressive Verfeinerung und Rendering. Die referenzierten Publikationen begründen die Architekturidee, nicht einen verbindlichen GridLens-Zielwert.

## 13. Verknüpfte Visualisierungen: konkret für n-1

```mermaid
flowchart TD
  STATE["State-Matrix: (n-1)′ oder Vergleich n-1 → (n-1)′"] --> CTX["Gemeinsamer Analysekontext: State, Szenario, Zeit, Asset, c, Messgröße, Qualität"]
  CTX --> H["C02: Kontingenz × Asset"]
  CTX --> K["C03: Zeit × Kontingenz"]
  CTX --> M["C01: Figma-Netzkarte"]
  CTX --> D["C04: Delta- und Dichteplots"]
  H & K & M & D --> E["Drill-down: native Zelle mit vollständigem Nachweis"]
  H & K & M & D -. "Brushing and Linking" .-> CTX
```

Beispiel eines Arbeitsablaufs:

1. In der State-Matrix `(n-1)′` wählen. Dashboard zeigt Verletzungen und Abdeckung des ausgewählten Studienumfangs.
2. In der Kontingenz-Heatmap eine kritische Kontingenz C1 auswählen. Netzkarte und Zeitprofil zeigen den passenden Teilraum, nicht mehr alle Kontingenzen.
3. Im Zeitprofil einen kritischen Tag wählen. Nur passende feinere Tiles nachladen und benachbarte Zeitblöcke vorausschauend bereitstellen.
4. Auf t0 und Leitung A navigieren. Karte zeigt den konkreten physikalischen Fall C1, Detail zeigt 125 %, Zeit, Kontingenz, native Einheit und Status.
5. Vergleich n-1 → (n-1)′ wählen. Karte und Plot zeigen zeitgleich gepaarte Unterschiede. Fehlende REF-Zellen bleiben als solche markiert.
6. Die Auswahl der Karte, Heatmap und Custom Charts bleibt synchronisiert. Filter müssen sichtbar sein; lokale Filter dürfen den globalen Kontext nicht heimlich ändern.

### 13.1 Kartenmodi zur Abstimmung

| Modus | Semantik | Daten |
|---|---|---|
| Single Contingency | Reales berechnetes Ergebnis zu t,c | Slice aus C01 / Raw |
| Worst Case | Hülle aus schlimmster Kontingenz pro Asset | C01-Projektion mit auslösender c und Abdeckung |
| State Delta | Vergleich gleicher t,c,asset,quantity,side | C04, keine unabhängigen Maxima |

### 13.2 Dichteplots als gemeinsame analytische Sichten

Die vier ausgewählten Plot-Erweiterungen nutzen dieselbe valide, zeitgleich gepaarte Datenbasis des vorhandenen Scatter-/Hexbin-Moduls; keine zusätzlichen Lastflussberechnungen.

| Plot | Nutzung |
|---|---|
| Density Scatter Plot | Einzelpunkte mit geschätzter lokaler Dichte |
| 2D KDE Plot | Geglättete zweidimensionale Dichte, Bandbreite dokumentiert |
| Density Contour Plot | Dieselbe KDE-Basis, als Kontur / gefüllte Kontur |
| Joint Plot / Joint Hexbin | Hauptplot plus Randverteilungen aus genau derselben Paarpopulation |

Für n-1 unterscheiden sich Zeitgewichtung und kontingenzbezogene Studienzeitgewichtung. Die Anzahl/Dauer gültiger Paare und Ausschlüsse sichtbar halten. Gemeinsame Skalen und Bin-Raster für echte Vergleiche; zensierte Werte nicht zu künstlichen Punkten machen. Schätzungen dienen der Exploration, nicht als Nachweis vollständiger Grenzwerteinhaltung.

## 14. Bereits vorliegende Messungen als Ausgangsbasis

Quelle: übermittelter DATA-01–DATA-08-Entwurf, Abschnitt 2, 28.11.2026. Gemessen auf synthetischen Datensätzen; hier nicht unabhängig reproduziert. Das sind Speichermessungen der n-1-Varianten, **noch keine Messungen der State-Cube-Architektur**.

| Kennwert bei 10,8 Mio. n-1-Zellen | Bestehendes SQLite | Ganzzahl-SQLite | Untersuchte SQLite/Parquet-Hybridvariante |
|---|---:|---:|---:|
| Speicher gesamt | 3.779 MB | 978 MB | 363 MB |
| Schreiben | 49,9 s | 21,7 s | 5,1 s |
| 60 Einzelzeitreihen | 26 ms | 19 ms | 182 ms |
| Überlastpaare, ganzer Sweep | 443 ms | 350 ms | 19 ms |
| Validierungsscan | 4.747 ms | 3.294 ms | 51 ms |

Für die Vergleichsabfrage: SQLite mit zusätzlichem Index 1.904 ms, Hybrid 246 ms. Der Vergleich mit unindexiertem SQLite ist hier nicht als faire Architekturreferenz geeignet. Der zusätzliche Index ist eine eigenständige Optimierung. Schreiben großer Parquet-Ergebnisse, Peak-RAM, weitere Statusfälle und Archiv-Wiederherstellung bleiben zu validieren.

Vorhandener QDS-Benchmark: 50.000 Assets × 8.760 h × 4 Größen = 1,752 Mrd. Werte; 9,92 GB Parquet, 14,016 GB reine dichte Float64-Werte. Im experimentellen Python-Backend lag die 24-h-4-Größen-HTTP-Latenz bei 2.408 ms (zeilenweise + JSON) gegenüber 190 ms (spaltenorientiert + binär). Kleiner Stichprobenumfang; nicht mit einer bestätigten Rendering-Rate gleichzusetzen. Quellen: übermittelte Benchmarkdaten, dokumentiert in `GridLens_Zielarchitektur_Daten.md`.

## 15. Architekturvarianten für die experimentelle Entscheidung

| Variante | Charakter | Zu untersuchender Trade-off |
|---|---|---|
| A – Raw only | DuckDB-Abfragen aus Parquet ohne zusätzliche Projektionsmaterialisierung | Niedriger Zusatzspeicher, wiederkehrende Scans |
| B – imMens-orientiert | Ausgewählte Sub-Cubes und feste Tile-Projektionen vorbereitet | Schnellere wiederkehrende Sichten, Import-/Speicheraufwand |
| C – Falcon-orientiert | Bedarfsweise Indizes, aktive Sicht, Cache und Prefetch | Weniger Vorberechnung, Aufwand beim Wechsel der Sicht |
| D – Hybrid | B für häufige exakte Sichten, C für flexible Interaktion | Abwägung zwischen Speicher, Erstabfrage, Filterwechsel, Wartbarkeit |

D ist der bevorzugte Untersuchungskandidat, kein bereits gemessener Sieger. Alle Varianten verwenden identische native Ergebnisse und fachliche Definitionen. Zusätzlich ist der bestehende Produktionsstand (historisches SQLite n-1, vorhandene Zusammenfassungen) als Referenz zu erfassen. Physische Parquet-Sortierung (Zeit-, Kontingenz-, Asset-orientiert) und Blockgröße getrennt von analytischer Materialisierung vermessen.

### 15.1 Messprogramm

- Native Berechnungswiederverwendung: identische, teilweise überlappende und disjunkte Fenster; Vergleich gegen unabhängige PowerFactory-Läufe, identische Abdeckung und Ergebniswerte.
- Datenhaltung: 2,7 und 10,8 Mio. n-1-Zellen, zusätzliche realistische sparse und dichte Fälle; Importzeit, Peak-RAM, Speicher inklusive Indizes, Aggregate und Tiles, Archiv/Wiederherstellung.
- Analytik: einzelner Wert/Serie; alle Assets bei t,c; alle Kontingenzen bei t,asset; Zeitraumprojektion C02; Kalender C03; zeitgleiche C04/C06-Paare; geänderte Bewertungskriterien.
- Visualisierung: Cold Start, erster sinnvoller Plot, Filterwechsel, zufällige Sprünge, Playback, Brushing, mehrere verknüpfte Ansichten, Browser-RAM, Cache-Treffer, überholte Anfragen, Decode- und Renderzeit, FPS/ausgelassene Frames getrennt.
- Ergebnisgleichheit: Vergleich gegen exakte Rohdatenabfrage, Extremwertreferenzen, Präsenz- und Qualitätszustände, lückenhafte Zeitraster, zensierte Zellen, nicht anwendbare Kontingenzen, unterschiedliche Grenzwerte.
- P50/P95/P99 mit hinreichend vielen Wiederholungen und klaren Cache-/Hardwarebedingungen. Keine vorgegebenen Leistungszielwerte; Messungen, Hochrechnungen und Annahmen ausdrücklich trennen.

## 16. Entwicklungsschritte und offene Designentscheidungen

| Schritt | Inhalt | Voraussetzung |
|---|---|---|
| 1 | Gemeinsames logisches State-Cube-Modell und Berechnungsregister | Fachliche Definition der vier States, DATA-01–08 |
| 2 | Exakte Paarbildung und n-1-Präsenzsemantik | Native Ergebnis- und Qualitätsvalidierung |
| 3 | C01–C04-Projektionen, Abfragekatalog | Gemeinsame Auswertungsdefinitionen |
| 4 | Materialisierung vs. dynamische Abfrage vermessen | Repräsentative Workloads |
| 5 | Data Tiles, Cache, Prefetch, binäre Übertragung | PERF-D01–12 und bestehende Infrastruktur |
| 6 | Verknüpfte State-Matrix, Karte, Heatmap und Zeitprofil | Gemeinsamer Auswahlkontext |
| 7 | Dichteplots, C05/C06, weitere Sichten | Nachgewiesene Qualität und Performance |

```mermaid
flowchart LR
  A["Fachliche Semantik"] --> B["State Cube + Registry"]
  B --> C["Exakte Projektionen"]
  C --> D["Storage-/Tile-Benchmark"]
  D --> E["Verknüpfte Interaktion"]
  E --> F["Fachliche und technische Validierung"]
```

Offen zur gemeinsamen Abstimmung: exakte erste Filterkombinationen, anwendbare Messgrößen/Anschlussseiten in n-1, Priorität C05/C06, Definitionen der kontingenzbezogenen Kennwerte, erste Kartenmodi und Tile-/Cache-Granularität. Kein starres physisches Schema und keine Blockgröße vorab festlegen. Zuerst fachliche Interaktionsziele, dann Datenlayout anhand von Messungen.

## 17. Quellen und Abgrenzung

- Liu, Z.; Jiang, B.; Heer, J. (2013): *imMens: Real-time Visual Querying of Big Data*. [DOI](https://doi.org/10.1111/cgf.12129), [Stanford-Projektseite](https://vis.stanford.edu/projects/immens/index.html), [Volltext, Abschnitt 5, Abbildungen 5–7](https://datavis.cs.columbia.edu/files/papers/immens.pdf).
- Moritz, D.; Howe, B.; Heer, J. (2019): *Falcon: Balancing Interactive Latency and Resolution Sensitivity for Scalable Linked Visualizations*. [DOI](https://doi.org/10.1145/3290605.3300924), [UW-Projektseite](https://idl.uw.edu/papers/falcon), [Volltext](https://info290.github.io/papers/falcon.pdf).
- *Visualizations for Power System Contingency Analysis Data* (2004). [University of Illinois](https://experts.illinois.edu/en/publications/visualizations-for-power-system-contingency-analysis-data/). Fachliche Motivation für Kontingenzschwere und Asset-Verwundbarkeit (aus dem v0.1-Entwurf übernommen).
- *Visual Analytics for Power Grid Contingency Analysis* (2014). [PNNL](https://www.pnnl.gov/publications/visual-analytics-power-grid-contingency-analysis). Visual Analytics für Kontingenzdaten (aus v0.1 übernommen).
- GridLens, geprüfter Stand [c30e69e](https://github.com/hibra20/grid-analysis/commit/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e): [GRIDLENS.md](https://github.com/hibra20/grid-analysis/blob/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e/docs/GRIDLENS.md), [ASSESSMENT.md](https://github.com/hibra20/grid-analysis/blob/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e/docs/ASSESSMENT.md), [Berechnungslogik](https://github.com/hibra20/grid-analysis/blob/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e/powerfactory/gridlens_runtime.py#L12701-L12736).
- Übermittelter DATA-01–DATA-08-Entwurf, n-1-Messungen; vorherige GridLens-Dokumentationen `GridLens_State_Cube_Architektur.md` und `GridLens_Zielarchitektur_Daten.md`.

**Status:** Architekturvorschlag. Die Forschungswerte zu imMens/Falcon sind verifiziert anhand der Originalarbeiten/Projektseiten; die GridLens-Messdaten sind aus bereits vorliegenden Untersuchungen übernommen und nicht hier neu gemessen. Alle Beispielzellen, Tile-Größen und Vollwürfel-Hochrechnungen sind didaktische bzw. rechnerische Annahmen. Die SVG-Diagramme sind eigene schematische Darstellungen. Repository unverändert. Dieses Markdown ist auch ohne SVG-Dateien anhand der Tabellen, Textdiagramme und Mermaid-Graphen verständlich; für die vollständige visuelle Fassung das Markdown zusammen mit dem Ordner `GridLens_State_Cube_Bilder` verwenden.
