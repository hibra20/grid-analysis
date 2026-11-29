# GridLens – State Cube & Visual Analytics Architecture

**Arbeitsentwurf v0.4 | 28.11.2026 | Zielbild zur gemeinsamen Abstimmung**

Schwerpunkt: 2×2-State-Matrix, n-1-Analyse, Wiederverwendung von Netzberechnungen und mehrstufige analytische Speicherarchitektur nach den Prinzipien von imMens und Falcon. Dieser Entwurf erweitert v0.2 um den konkreten Jahresberechnungsplan, die n-1-Rohdatenorganisation und den End-to-End-Datenfluss. Die ursprüngliche fachliche State-Matrix bleibt unverändert. Er ist kein Implementierungsauftrag und beschreibt keine bereits vollständig realisierte Funktionalität.

## 1. Entwicklungsziel

**Einmal berechnen. Einmal autoritativ speichern. Gemeinsam auswerten. Interaktiv visualisieren.**

GridLens soll aus den vorhandenen PowerFactory-Ergebnissen ein einheitliches Analysemodell bilden. Die 2×2-State-Matrix bleibt die fachliche Leitstruktur. Hinter der Matrix liegen zwei unterschiedliche Ergebnisstrukturen: **n-0 und n-0′ sind zweidimensionale Jahresmatrizen je Messgröße; nur n-1 und (n-1)′ besitzen die zusätzliche Kontingenzachse und bilden State Cubes.** Der gemeinsame analytische Zugriff vereinigt beide Strukturen logisch, ohne die QDS-Werte künstlich auf Kontingenzen zu vervielfältigen.

| Ebene | Ziel | Veränderung löst aus |
|---|---|---|
| Netzberechnung | Identische Netzberechnungen wiederverwenden | Neue physikalische Eingangsdaten oder fehlende Berechnungsabdeckung |
| Rohdaten | Autoritative native Werte und Zustände erhalten | Neue bzw. ergänzende Ergebnisrevision |
| Analytik | Gleiche fachliche Auswertung nur einmal ableiten | Neue Ergebnisse, geänderte Kriterien oder neue Fragestellung |
| Interaktion | Nur benötigte Datenblöcke übertragen und darstellen | Auswahl, Filter, Zoom, Wechsel der aktiven Ansicht |

Keine Rust-Migration, kein zusätzlicher OPF-Optimierer, keine zwingend neue Datenbanktechnologie. SQLite, Parquet, DuckDB, Arrow/NumPy, FastAPI und React bleiben die Ausgangsarchitektur. Eine gezielte Erweiterung von n-1 nach Parquet ist das Ziel aus DATA-05, nicht als bereits abgeschlossen zu verstehen.

## 2. State-Matrix: vier Netzzustände, vier Vergleichskanten

![State-Struktur der Jahresanalyse](GridLens_State_Cube_Bilder/04-jahresanalyse-state-matrix.png)

<details>
<summary>Ursprüngliche vom Nutzer ausgewählte Darstellung</summary>

![State-Matrix als Ergebnisraum](GridLens_State_Cube_Bilder/01-state-matrix.svg)

</details>

*Eigene schematische Darstellung; die vier Zustände haben nicht zwingend dieselbe Zeit- oder Ergebnisabdeckung.*

```mermaid
flowchart TD
  A["n-0: REF · QDS"] -->|"Freischalteffekt"| B["n-0′: OUTAGE · QDS"]
  A -->|"Kontingenzeffekt REF"| C["n-1: REF · Sweep"]
  B -->|"Kontingenzeffekt OUTAGE"| D["(n-1)′: OUTAGE · Sweep"]
  C -->|"Freischalteffekt bei gleicher Kontingenz"| D
  A & B & C & D --> E["Gemeinsamer analytischer Zugriff auf Jahresmatrizen und n-1-Cubes"]
  E --> F["Gemeinsame Vergleichs- und Qualitätslogik"]
```

| Zustand | Physikalische Bedeutung | Bei fester Messgröße und festem Szenario |
|---|---|---|
| n-0 | Referenz, ohne zusätzliche geplante Freischaltung | Matrix: Asset × Zeit |
| n-0′ | Planungsfall mit geplanter Freischaltung | Matrix: Asset × Zeit |
| n-1 | Referenz unter zusätzlicher Kontingenz | 3D-Cube: Asset × Zeit × Kontingenz |
| (n-1)′ | Planungsfall unter zusätzlicher Kontingenz | 3D-Cube: Asset × Zeit × Kontingenz |

Feste Hintergrundfreischaltungen gelten entsprechend der jeweiligen Berechnungsdefinition. Die Pfeile sind fachliche Vergleiche, keine weiteren physikalischen Netzberechnungen. QDS und Sweep sind eigenständige native Berechnungen; ein DAG-Pfeil zwischen ihnen bezeichnet eine fachliche Abhängigkeit, nicht automatisch die Wiederverwendung eines Solver-Zustands.

## 3. Was genau ist eine Zelle im n-1-State-Cube?

![Dimensionen der Jahresanalyse: zwei 2D-Matrizen und vier 3D-Beispielwürfel](GridLens_State_Cube_Bilder/06-dimensionen-jahresanalyse.png)

**Abbildung 06 – Dimensionsmodell für GridLens.** Die Jahressimulation erzeugt je festgelegter Messgröße und Anschlussseite eine n-0- und n-0′-Matrix (Zeit × Asset). Der n-1-Teil ist eine Familie von 3D-Cubes: Zeit × Asset × Kontingenz. Die vier beispielhaften Würfel stehen für zwei n-1-Zustände und zwei Größen L/U; die Asset-Achsen können unterschiedliche Längen haben. Die äußeren Indizes (State, Messgröße, ggf. Szenario, Revision und Anschluss) werden in einem Ergebniskatalog adressiert, nicht als künstlich verdichteter Vollwürfel gespeichert. Die Würfel sind schematisch und nicht maßstabsgetreu. [Vektorgrafik](GridLens_State_Cube_Bilder/06-dimensionen-jahresanalyse.svg).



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

## 4. Berechnungswiederverwendung: Planung vor dem Import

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

### 4.1 Konkreter Jahresfall: was wird tatsächlich berechnet?

**Beispiel für die Architekturplanung, kein gemessener Projektlauf.** Ein Nicht-Schaltjahr mit 8.760 stündlichen QDS-Zeitpunkten, drei unabhängige Freischaltszenarien, jeweils sieben Tage Freischaltung, 100 grundsätzlich betrachtete Kontingenzen. Modellrevision, Eingangsprofile und feste Hintergrundfreischaltungen sind für alle Szenarien gleich. Die Beispielzeiträume sind in UTC und halboffen `[Start, Ende)` definiert; die jeweils aktiven Betriebsmittel und anwendbaren Kontingenzen sind separat zu prüfen.

| Szenario | Freischaltung | Fenster (Index der Jahresstunden) | QDS n-0′ | n-1-Studienzeitpunkte |
|---|---|---|---|---:|
| S01 | Leitung A | [1000, 1168) | vollständiges Jahr | 168 |
| S02 | Leitung B | [1084, 1252) | vollständiges Jahr | 168 |
| S03 | Trafo C | [1168, 1336) | vollständiges Jahr | 168 |

Die Jahresmatrizen enthalten **auch außerhalb des Freischaltfensters** Werte, weil die QDS hier als Jahreslauf definiert ist. In n-1 und (n-1)′ wird dagegen nur auf dem angeforderten Studienzeitgitter gerechnet. Wird eine vollständige n-1-Jahresstudie verlangt, umfasst auch dieses Gitter 8.760 Stunden; das ist eine separate Berechnungsentscheidung. Nicht untersuchte Jahresstunden sind nicht „sicher“.

```mermaid
flowchart TD
  PLAN["Jahresanalyse: 8760 QDS-Stunden · S01/S02/S03"] --> REF["n-0: eine QDS-Referenz über 8760 h"]
  PLAN --> Q1["n-0′ S01: 8760 h"]
  PLAN --> Q2["n-0′ S02: 8760 h"]
  PLAN --> Q3["n-0′ S03: 8760 h"]
  PLAN --> U["n-1 REF: Union [1000,1336) = 336 Zeitpunkte"]
  PLAN --> P1["(n-1)′ S01: 168 Zeitpunkte"]
  PLAN --> P2["(n-1)′ S02: 168 Zeitpunkte"]
  PLAN --> P3["(n-1)′ S03: 168 Zeitpunkte"]
  REF & Q1 & U & P1 --> S1["State-Matrix S01"]
  REF & Q2 & U & P2 --> S2["State-Matrix S02"]
  REF & Q3 & U & P3 --> S3["State-Matrix S03"]
```

Das Diagramm beschreibt Ergebnisabhängigkeiten, keine zwingend parallele PowerFactory-Ausführung. Native `ComStatsim`- und Kontingenzkommandos bleiben getrennt. Es wird nicht angenommen, dass ein Kontingenzkommando den QDS-Lastflusszustand direkt übernimmt; diese Äquivalenz muss für Kantenvergleiche und Wiederverwendung geprüft werden.

![Jahresmatrizen und angeforderte n-1-Abdeckung](GridLens_State_Cube_Bilder/09-jahresabdeckung-berechnung.png)

**Abbildung 09 – Berechnungsgitter.** Oben vollständige Jahresläufe, unten der vergrößerte Ausschnitt der überlappenden Freischaltfenster. Nur der n-1-Referenzbestand wird über die Vereinigungsmenge der benötigten Zeitpunkte gebildet. Außerhalb des angeforderten n-1-Gitters darf keine Sicherheitsbewertung abgeleitet werden. [Vektorgrafik](GridLens_State_Cube_Bilder/09-jahresabdeckung-berechnung.svg).

### 4.2 Quantitativer Berechnungsplan

| Berechnungsumfang | Unabhängig je Szenario | Bereits geteilter QDS-REF, getrennte n-1-Fenster | Ziel: zusätzlich gemeinsame n-1-REF |
|---|---:|---:|---:|
| QDS-Referenzläufe | 3 | 1 | 1 |
| QDS-Planungsläufe | 3 | 3 | 3 |
| QDS-Studienzeitpunkte über alle Läufe | 52.560 | 35.040 | 35.040 |
| n-1-REF-Zeitpunkte | 504 | 504 | 336 |
| (n-1)′-Zeitpunkte | 504 | 504 | 504 |
| n-1-REF Zeit-Kontingenz-Kombinationen (100 je Zeit) | 50.400 | 50.400 | 33.600 |
| (n-1)′ Zeit-Kontingenz-Kombinationen (100 je Zeit) | 50.400 | 50.400 | 50.400 |
| Summe n-1 Zeit-Kontingenz-Kombinationen | 100.800 | 100.800 | 84.000 |

**Rechnerisch** entfallen gegenüber der bereits QDS-geteilten Variante 16.800 Referenzkombinationen (33,3 % des REF-Umfangs, 16,7 % des gesamten n-1-Umfangs). Gegenüber vollständig unabhängigen QDS-Läufen entfallen 17.520 QDS-Zeitpunkte (33,3 %). Das sind Zählungen der geplanten Kombinationen, nicht native Solver-Aufrufe oder gemessene Laufzeiten. Ausgeschlossene oder nicht anwendbare Kontingenzen reduzieren die tatsächlich auszuführenden Fälle; die Planung muss diese explizit erfassen.

### 4.3 Berechnungsregister: Ergebnisreferenz statt Kopie

Die folgenden IDs dienen nur als verständliches Beispiel. Ein physischer REF-Bestand kann in mehreren nativen Batches oder Parquet-Dateien liegen.

| State-Matrix | n-0 | n-0′ | n-1 (Zeitselektion auf REF) | (n-1)′ |
|---|---|---|---|---|
| S01 | R-QDS | Q-S01 | R-N1 [1000,1168) | N1-S01 |
| S02 | R-QDS | Q-S02 | R-N1 [1084,1252) | N1-S02 |
| S03 | R-QDS | Q-S03 | R-N1 [1168,1336) | N1-S03 |

Damit gibt es vier QDS-Ergebnisbestände und vier logische n-1-Ergebnisbestände, nicht zwölf getrennte Kopien für drei State-Matrizen. Die State-Matrix selbst enthält Referenzen auf Ergebnisse und deren Gültigkeitsbereich, keine Rohdaten. Eine n-1-Referenzzelle wird unabhängig davon, wie viele Szenarien sie benötigen, einmal autoritativ gespeichert. Ein Export oder eine abgeleitete Cache-Kopie darf nicht zur zweiten autoritativen Quelle werden.

### 4.4 Ablauf im Calculation Planner

1. Modell- und Eingangsdefinition erfassen: aktiver Study Case, Modellrevision, Varianten, Betriebsprofile, feste Freischaltungen, Regler, Solver- und Aufzeichnungseinstellungen, erwartete Zeitachse und Kontingenzdefinitionen.
2. QDS-Läufe nach nachgewiesener Berechnungsidentität gruppieren. Vollständige Referenz und jeden unabhängigen Planungslauf berechnen bzw. vorhandene valide Ergebnisse wiederverwenden.
3. Für jede kompatible Referenzgruppe die erforderlichen Zeit-Kontingenz-Kombinationen vereinigen. Bereits vollständig berechnete Kombinationen abziehen. Nur die fehlenden Zeitblöcke/zulässigen Kontingenzgruppen als native Sweeps anfordern.
4. (n-1)′ für jeden unabhängigen Planungsfall berechnen. Identische Teilfälle nur dann teilen, wenn derselbe elektrische Zustand einschließlich Initialisierung und Zeitabhängigkeit nachgewiesen ist.
5. Ergebnisse einschließlich Fehlern, Präsenz und berechneter Abdeckung importieren. Teilfehler als Teilabdeckung registrieren; ein fehlender Fall bleibt sichtbar. Ergebnisse atomar veröffentlichen, temporäre Daten nach Abbruch bereinigen.
6. State-Matrix-Referenzen anlegen und gemeinsame Auswertungen starten. Keine weitere PowerFactory-Berechnung für die vier Vergleichskanten, Filter, Dichteplots oder Schwellenänderungen, sofern die Rohdaten die neue Fragestellung abdecken.

**Wichtig für QDS:** Ein n-0′-Jahreslauf darf nicht einfach auf das Freischaltfenster verkürzt werden, wenn zeitabhängige Regler, Speicher oder andere pfadabhängige Zustände dadurch verändert werden. Auch die automatische Übernahme von REF außerhalb des Fensters ist deshalb nur ein separat zu validierendes Optimierungsexperiment. Bis dahin bleiben alle benötigten Jahres-QDS vollständig.

### 4.5 Neue Freischaltung S04: inkrementeller Ablauf

Angenommen S04 benötigt [1252,1420), dieselbe REF-Definition und 100 Kontingenzen. R-N1 deckt bereits [1000,1336) ab. 84 Zeitpunkte sind vorhanden; 84 fehlen. Der Planner ergänzt nur [1336,1420) im REF, sofern die native Zeitblockwiederverwendung validiert ist. Für S04 bleibt ein eigenständiger n-0′-Jahreslauf und ein eigener (n-1)′-Sweep über 168 Stunden erforderlich, sofern kein identischer Bestand vorliegt. Die früheren Szenarien bleiben unverändert. Bei geänderter Netzrevision oder geändertem Betriebsprofil kann eine neue REF-Gruppe erforderlich sein.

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

![Konkrete n-1-Matrizen mit Rohwerten und Delta-Zellen](GridLens_State_Cube_Bilder/07-n1-matrizen-rohwerte-delta.png)

**Abbildung 07 – Einzelne Kontingenzschichten des Cubes.** Jede 2D-Matrix zeigt genau eine Kontingenz; beide Schichten ergeben einen 2 × 2 × 2-Cube. Der OUTAGE-Cube wird mit REF zellweise verglichen. Die rechte Spalte ist eine regenerierbare analytische Sicht und keine zusätzliche Netzberechnung. Zensierte und fehlende Referenzwerte bleiben unbekannt im exakten Delta. Die Farben unterscheiden eine höhere Auslastung von einer Grenzverletzung; positives Δ ist kein hinreichender Verletzungsbefund. [Vektorgrafik](GridLens_State_Cube_Bilder/07-n1-matrizen-rohwerte-delta.svg).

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

![Slice, Worst Case und Intensitätsprojektion aus demselben n-1-Cube](GridLens_State_Cube_Bilder/08-n1-slices-projektionen.png)

**Abbildung 08 – Ein Rohbestand, drei analytische Produkte.** Bei A werden zwei Achsen fixiert; bei B wird die Kontingenzachse aggregiert; bei C wird die Zeitachse aggregiert. Peak-Kontingenz, Peak-Zeit und Abdeckung bleiben in der jeweiligen Sicht bzw. ihrer Drill-down-Referenz erhalten. [Vektorgrafik](GridLens_State_Cube_Bilder/08-n1-slices-projektionen.svg).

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
  FULL["n-1-Cubes: State × Messgröße × Asset × Zeit × Kontingenz"] --> A["Slice: Kontingenz c fixieren"]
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
  REG & RAW --> DB["DuckDB: Jahresmatrizen und n-1-Cubes, gemeinsame Paarbildung"]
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

### 9.4 Konkreter Importpfad: aus PowerFactory in zwei Ergebnisstrukturen

```mermaid
flowchart TD
  PF["PowerFactory: native ElmRes und Kontingenz-Sweeps"] --> C["Berechnungsdefinition + Abdeckung prüfen"]
  C --> Q["QDS: Zeitachse und native Spalten"]
  C --> N["n-1: Zeit · Kontingenz · native Spalten · Code"]
  Q --> QA["Jahresmatrizen je Messgröße"]
  N --> NA["Sparse n-1-Cubes je Messgröße"]
  QA --> P1[("QDS-Parquet: series_id, t, value")]
  NA --> P2[("n-1-Parquet: t, contingency_id, column_id, value, code, state")]
  NA --> PR[("Präsenz- und Abdeckungsdaten")]
  C --> META[("SQLite: Resultat-ID · Serien/Spalten · Kontingenzen · Zeitraster · Modell")]
  P1 & P2 & PR & META --> D["DuckDB: gemeinsamer logischer Zugriff"]
```

**QDS:** Eine Serie gehört genau zu einem Ergebnis, Betriebsmittel/elektrischem Knoten, einer Messgröße und gegebenenfalls Anschlussseite. Der heutige physische QDS-Parquet-Vertrag `(series_id, t, value)` kann erhalten bleiben. Die 2D-Matrix wird bei Bedarf aus dem Long-Format rekonstruiert; eine weitere dichte Jahreskopie ist nicht erforderlich. Der Zeitraster- und Qualitätsnachweis bleibt erhalten.

**n-1:** Native Spaltendefinition und Kontingenz sind eigene Dimensionen. Die logische Identität einer Zelle lautet `(result_id, t, contingency_id, column_id)`. Der native Code und Status werden zusammen mit dem Wert übernommen. Für nicht materialisierte Zellen sind Zeilen-/Spaltenpräsenz, Anwendbarkeit, Aufzeichnungsgrenze und Berechnungserfolg erforderlich. Parquet-Dateien können je Ergebnis bzw. Zeitbatch entstehen. IDs in der Rohdatei dürfen kompakte Ganzzahlschlüssel sein; die fachliche Identität liegt in den versionierten SQLite-Dimensionen. Der bestehende n-1-SQLite-Pfad bleibt bis zur validierten DATA-05-Migration lesbar.

Der Import soll große Ergebnisse in begrenzten Blöcken lesen und schreiben; keine vollständige dichte `Asset × Zeit × Kontingenz`-Allokation im RAM. Native API-Grenzen, verfügbare Bulk-Reads, Kompression, Peak-RAM und Archivwiederherstellung werden gemessen. Erst nach Integritätsprüfung wird der Ergebnisbestand veröffentlicht. Eine neue Metrik, die im nativen Resultat nicht aufgezeichnet wurde, ist nicht durch einen Cube rekonstruierbar.

### 9.5 Beispiel: Größenordnung für den Jahresfall aus Kapitel 4

**Rechenannahmen:** 50.000 überwachte Assets, davon 30.000 Zweige mit Auslastung L und 20.000 Knoten mit Spannung U. Je Asset eine anwendbare n-1-Größe, 100 Kontingenzen je Zeitpunkt (vor Anwendbarkeitsprüfung), 8 Byte pro Wert. Diese Verteilung ist illustrativ, nicht die tatsächliche Netzzusammensetzung. Für den QDS-Vergleich wird separat der vorhandene synthetische Benchmark mit vier Größen je Asset angesetzt.

| Ergebnisbestand | Potenzielle Werte | Float64 ohne Zusatzdaten |
|---|---:|---:|
| Eine QDS-Jahresmatrix-Familie (4 Größen) | 1.752.000.000 | 14,016 GB |
| Vier QDS-Jahresbestände (REF + 3 Fälle) | 7.008.000.000 | 56,064 GB |
| n-1-REF (336 × 100 × 50.000) | 1.680.000.000 | 13,44 GB |
| Drei (n-1)′-Bestände (504 × 100 × 50.000) | 2.520.000.000 | 20,16 GB |
| n-1 insgesamt, theoretisch dicht | 4.200.000.000 | 33,60 GB |
| n-1 insgesamt, rein hypothetisch 1 % Werte gespeichert | 42.000.000 | 336 MB |

Die letzte Zeile ist **keine Dateigrößenprognose**. Schlüssel, Qualität, Präsenz, Kompression und Abdeckungsinformationen fehlen in der Rechnung. Auch 100 Kontingenzen je Zeitpunkt sind eine obere Beispielannahme. 50.000 Assets mit vier QDS-Größen sind die ursprüngliche Benchmark-Konfiguration, keine Behauptung, dass alle Größen in allen Klassen nativ vorliegen. N-1-Ganzjahresstudien führen zu wesentlich größeren Volumina. Die tatsächlich vorhandenen nativen Spalten sind vor Berechnungsbeginn zu inventarisieren.

### 9.6 Konkrete n-1-Sichten und ihre Datenflüsse

| Benutzerfrage | Operation auf dem n-1-Cube | Ergebnis | Datenquelle im Zielbild |
|---|---|---|---|
| Was geschieht am 12.06. um 14 Uhr unter Ausfall C08? | Slice: t und c fixieren | eine Zahl pro anwendbarem Asset | Raw-Block oder exaktes Tile |
| Welche Leitung ist in dieser Stunde am empfindlichsten? | Roll-up: Worst Case über c pro Asset | Maximum, auslösende c, Abdeckung | exakte C01-Projektion |
| Welche Ausfälle gefährden Leitung A im Freischaltfenster? | Slice a, Roll-up Zeit | Maximum, Dauer, Intensität pro c | C02 |
| Wann ist C08 kritisch? | Slice c, Roll-up Assets | Zeitreihe mit betroffenen Assets und Peak | C03 |
| Was verschlechtert die Freischaltung? | Join gleiche a,t,c,Größe,Seite | gepaarte Differenz / Befund | C04, bei Bedarf aus Rohdaten |
| Warum entsteht die zusätzliche Empfindlichkeit? | Join QDS-Matrizen und n-1-Cubes bei a,t,c | Interaktion I, Abdeckung | C06, keine neue Netzberechnung |

Die ersten beiden Sichten unterscheiden sich fachlich: eine konkrete Kontingenz ist ein real berechneter Zustand; eine Worst-Case-Hülle darf unterschiedliche Kontingenzen je Asset enthalten. Bei n-0 und n-0′ existiert keine Kontingenzauswahl. Eine globale Kontingenzselektion wirkt nur auf n-1/(n-1)′ und deren darauf bezogene Vergleiche. QDS kann als Vergleichsgrundlage einbezogen werden, ohne sie physisch zu duplizieren.

### 9.7 Ein Interaktionsbeispiel vom Jahresübersichtsplot zur Einzelzelle

```mermaid
sequenceDiagram
  participant UI as React / State-Matrix
  participant API as FastAPI / Query Coordinator
  participant L2 as Derived Store
  participant DB as DuckDB
  participant RAW as Parquet / SQLite
  UI->>API: S02, (n-1)′, gesamtes Fenster, L
  API->>L2: vorhandene C02/C03-Aggregate prüfen
  alt Passende Aggregate vorhanden
    L2-->>API: exakte Kennzahlen + Coverage
  else Nicht vorhanden
    API->>DB: passende Projektion berechnen
    DB->>RAW: nur benötigte Ergebnisse / Zeitblöcke
    RAW-->>DB: Werte, Präsenz, Dimensionen
    DB-->>API: Aggregate + native Peak-Referenzen
  end
  API-->>UI: Übersichtstiles, kein Vollcube
  UI->>API: Auswahl Kontingenz C08 und Stunde t
  API->>DB: Slice(t,C08) falls kein passendes Tile im Cache
  DB->>RAW: exakte Zellen und Zustände
  DB-->>API: geordnete Asset-Arrays
  API-->>UI: binärer Kartenblock + Qualitätsmaske
  UI->>UI: Figma-Farben / Chart-Selektionen synchronisieren
  UI->>API: Vergleich n-1 gegen (n-1)′ zu t,C08
  API->>DB: REF und OUTAGE an identischen Schlüsseln paaren
  DB-->>API: Deltas + Paarabdeckung
  API-->>UI: Delta-Tile
```

Der Ablauf stellt die Zielarchitektur dar, keine bereits implementierte API. Eine bereits geladene Karte wird bei bloßem Zoom oder Farbwechsel aus lokalen Daten neu dargestellt. Der Wechsel zur nächsten Stunde nutzt möglichst denselben vorbereiteten Zeitblock. Eine neue Kontingenz benötigt nur den passenden Slice, nicht eine neue PowerFactory-Berechnung. Ein Tile kann von mehreren Diagrammen genutzt werden, **wenn** Auflösung, Population, Kriterien und Aggregation passen; eine andere fachliche Fragestellung benötigt gegebenenfalls einen anderen Tile-Schlüssel.

### 9.8 Was speichern wir dauerhaft, was nur bei Bedarf?

| Datenprodukt | Bevorzugte erste Strategie | Warum |
|---|---|---|
| QDS-Jahresmatrizen und sparse n-1-Cubes | autoritative Rohdaten dauerhaft | vollständige Evidenz und Reproduzierbarkeit |
| Modell, Berechnungsregister, Dimensionen | SQLite dauerhaft | referenzielle Identität und Provenienz |
| n-1-Maximum je Asset und Studienzeitpunkt + auslösende Kontingenz | ausgewählte Materialisierung, Kriterien/Abdeckung versioniert | häufige Worst-Case-Karte und Zeitnavigation |
| Kontingenz × Asset, Maximum / Dauer / Intensität | Materialisierung für häufig genutzte, exakt zusammenführbare Zeitblöcke testen | Heatmap, Sankey, Ranglisten |
| Zeit × Kontingenz, Schwere und betroffene Assets | Materialisierung für Jahresübersicht testen | Kontingenzranking und kritische Zeitfenster |
| Zeitgleiche Delta- und Interaktionswerte | dynamisch erzeugen; häufige Aggregate begrenzt cachen | keine volle Kopie der Rohdaten je Szenario oder Vergleich |
| Dichte-/Joint-Plots und beliebige Filter | dynamische Abfrage + Cache | variable Achsen, Bins, Paarpopulation |
| Figma-Frames und Nachbarzeitblöcke | begrenzter RAM-/Browsercache | flüssige Interaktion, regenerierbar |

Die vorhandenen `pf_run_times`, `gl_n1_hourly`, `gl_n1_columns` und Kartenblock-Cache-Strukturen sind zu prüfen und weiterzuverwenden, nicht parallel neu zu implementieren. Der Quellstand c30e69e enthält bereits spaltenorientierte Dekodierung und Kartenblock-Cache-Arbeit; der Entwurf behauptet keine abgeschlossene n-1-Cube-Integration.

### 9.9 Physische Blöcke versus visuelle Tiles: zwei verschiedene Entscheidungen

Hypothetische Testkonfiguration bei 50.000 Assets und 100 Kontingenzen, je eine Größe: 24 Stunden × 1.000 Assets × 10 Kontingenzen ergibt 240.000 potenzielle Zellen (1,92 MB nur Float64). Eine komplette Karte für t,c benötigt 50.000 Werte (0,4 MB, zuzüglich Gültigkeit/Zustände). Ein 24-Stunden-Kartenblock bei festem c braucht 1,2 Mio. Werte (9,6 MB). Eine 24-Stunden-Worst-Case-Karte benötigt dieselbe Anzahl Maxima, zusätzlich etwa 4,8 MB bei einer 32-Bit-Kontingenz-ID je Wert und weitere Qualitätsinformationen. Diese Rechnungen sind Transport-/Array-Untergrenzen, keine HTTP-Messungen.

Für einen Worst-Case-Block darf das Backend nicht alle 120 Mio. potenziellen Zeit×Asset×Kontingenz-Zellen als Python-Dictionaries anlegen. DuckDB aggregiert möglichst direkt über die passenden Rohdaten; Arrow/NumPy übernehmen nur die erforderlichen Ergebnisse. Bei Single Contingency muss das Pruning die gewünschte Kontingenz und den Zeitbereich möglichst selektiv lesen. Die beiden Zugriffsmuster konkurrieren hinsichtlich Sortierung und Row-Groups. Daher Zeit- und Kontingenz-orientierte Sortierung, ggf. Asset-orientierte Clusterung, Row-Group-Größe und Tile-Größe separat benchmarken, statt pauschal zwei vollständige Rohkopien anzulegen.

### 9.10 Welche Änderung löst welche Arbeit aus?

| Ereignis | PowerFactory? | Rohdaten | Abgeleitete Sichten / Cache |
|---|---|---|---|
| Andere Farbe, Zoom, Plot-Typ | nein | unverändert | lokale Darstellung oder neues Tile |
| Andere Stunde oder Kontingenz innerhalb vorhandener Abdeckung | nein | unverändert | passenden Slice laden, Prefetch |
| Zeitfilter oder Grid-Filter | nein | unverändert | Aggregate passend zum Filter, Cache prüfen |
| Neuer Bewertungsgrenzwert | nein, sofern native Aufzeichnung ausreicht | unverändert | Kriterienabhängige Ableitungen erneuern; bei Zensierung nur sichere Aussagen |
| Zusätzliche Messgröße nicht aufgezeichnet | ggf. ja | neuer Ergebnisbestand | abhängige Sichten ergänzen |
| Freischaltung S04, gleiche REF-Gruppe | nur fehlende kompatible REF-Fälle plus neue Planungsläufe | ergänzen | S04-Sichten erzeugen |
| Modellrevision oder physikalische Eingangsdaten geändert | ggf. neue vollständige Läufe | neue unveränderliche Revision | neue Ableitungen, frühere Sichten erhalten |

Der Hauptgewinn besteht in der Trennung der Berechnungsidentität von der Visualisierungsidentität. Eine Darstellung darf keine unbemerkte Neuberechnung auslösen. Wenn die erforderliche Evidenz fehlt, zeigt das Dashboard die fehlende Abdeckung; ein zusätzlicher PowerFactory-Lauf ist eine explizite Engineering-Entscheidung.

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
| 1 | Gemeinsames Modell der Jahresmatrizen und n-1-Cubes, Berechnungsregister | Fachliche Definition der vier States, DATA-01–08 |
| 2 | Exakte Paarbildung und n-1-Präsenzsemantik | Native Ergebnis- und Qualitätsvalidierung |
| 3 | C01–C04-Projektionen, Abfragekatalog | Gemeinsame Auswertungsdefinitionen |
| 4 | Materialisierung vs. dynamische Abfrage vermessen | Repräsentative Workloads |
| 5 | Data Tiles, Cache, Prefetch, binäre Übertragung | PERF-D01–12 und bestehende Infrastruktur |
| 6 | Verknüpfte State-Matrix, Karte, Heatmap und Zeitprofil | Gemeinsamer Auswahlkontext |
| 7 | Dichteplots, C05/C06, weitere Sichten | Nachgewiesene Qualität und Performance |

```mermaid
flowchart LR
  A["Fachliche Semantik"] --> B["Jahresmatrizen + n-1-Cubes + Registry"]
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

**Status:** Architekturvorschlag. Die Forschungswerte zu imMens/Falcon sind verifiziert anhand der Originalarbeiten/Projektseiten; die GridLens-Messdaten sind aus bereits vorliegenden Untersuchungen übernommen und nicht hier neu gemessen. Alle Beispielzellen, Tile-Größen und Vollwürfel-Hochrechnungen sind didaktische bzw. rechnerische Annahmen. Die SVG-Diagramme sind eigene schematische Darstellungen; die neue Jahresmatrix-PNG ist eine generierte Illustration, die Originalgrafik wurde vom Nutzer bereitgestellt. Die konkreten Jahresfenster, Schlüssel und Datenflüsse sind vorgeschlagene Beispiele, keine produktiv ausgeführten Berechnungen. Repository unverändert. Neu in v0.4: vier eigene, numerisch konsistente technische Matrixgrafiken (PNG und SVG), die den Berechnungsplan, die Dimensionen, den Rohwertvergleich und die Projektionen illustrieren. Dieses Markdown ist auch ohne SVG-Dateien anhand der Tabellen, Textdiagramme und Mermaid-Graphen verständlich; für die vollständige visuelle Fassung das Markdown zusammen mit dem Ordner `GridLens_State_Cube_Bilder` verwenden.
