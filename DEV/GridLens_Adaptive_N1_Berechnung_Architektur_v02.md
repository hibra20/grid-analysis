# GridLens – Adaptive n-1-Jahresanalyse

**Zielbild und Vorgehenskonzept | v0.2 | 28.11.2026**  
**Status:** Architekturentwurf zur gemeinsamen Abstimmung, keine Implementierungsfreigabe.

Ergänzung zur bestehenden Dokumentation „GridLens – State Cube & Visual Analytics Architecture v0.4“. Dieses Dokument ist eigenständig lesbar und konzentriert sich auf die Reduktion des Berechnungsaufwands sowie die fachlich korrekte Verarbeitung und Visualisierung wiederkehrender n-1-Kontingenzfolgen.

**Abbildungen in v0.2:** Sieben eingebettete PNG-Grafiken einschließlich der bestehenden State-Matrix. Die neuen Diagramme verwenden synthetische Lehrbeispiele; sie sind keine PowerFactory-Messungen und keine festgelegten Clusterparameter.

## 1. Entwicklungsziel

**Vollständige QDS-Jahresrechnung als Grundlage; n-1-Berechnungen gezielt planen, exakt wiederverwenden, bei Bedarf adaptiv ergänzen und transparent auswerten.**

Die Jahressimulation liefert für n-0 und n-0′ die vollständigen Zeitreihen. Die zusätzliche Kontingenzdimension macht n-1 und (n-1)′ wesentlich aufwendiger. Wir wollen die vorhandenen QDS-Daten für eine intelligentere Planung der Kontingenzberechnungen nutzen und wiederkehrende Engpassmuster aus den vorhandenen Ergebnissen gewinnen.

Vier voneinander unabhängige Optimierungsmechanismen:

| Mechanismus | Zeitpunkt | Wirkung |
|---|---|---|
| Exakte Wiederverwendung | Vor der Berechnung | Identische Netzberechnungen vermeiden, ohne bewusst Genauigkeit aufzugeben |
| Betriebszustands-Clustering | Vor der Berechnung | Repräsentative Studienzeitpunkte auswählen; reduzierte Untersuchungsabdeckung |
| Kontingenz-Screening | Vor bzw. während der Berechnung | Kritische Kontingenzen priorisieren und gezielt detailliert berechnen |
| Engpassepisoden und Muster | Nach der Berechnung | Wiederkehrende Ergebnisse verdichten, ohne die Rohdaten zu verändern |

Keine Rust-Migration, kein neuer OPF-Optimierer, keine zwingend neue Speichertechnologie. Die bestehende State-Matrix bleibt die zentrale fachliche Leitstruktur. Vollständige Berechnungen bleiben verfügbar; eine repräsentative Analyse ist kein vollständiger n-1-Sicherheitsnachweis.

## 2. State-Matrix und Berechnungsumfang

```mermaid
flowchart TD
  A["n-0 · REF<br/>Jahresmatrix: Zeit × Betriebsmittel"] -->|"Freischalteffekt"| B["n-0′ · OUTAGE<br/>Jahresmatrix: Zeit × Betriebsmittel"]
  A -->|"Kontingenzdimension"| C["n-1 · REF<br/>Cube: Zeit × Betriebsmittel × Kontingenz"]
  B -->|"Kontingenzdimension"| D["(n-1)′ · OUTAGE<br/>Cube: Zeit × Betriebsmittel × Kontingenz"]
  C -->|"Gleiche Zeit und Kontingenz"| D
  class C,D teal
```

Für eine feste Messgröße und Anschlussseite sind n-0 und n-0′ zweidimensionale Jahresmatrizen. Nur die beiden n-1-Zustände erhalten eine Kontingenzachse. Messgröße, Anschluss, Szenario, Modellrevision und Berechnungsidentität adressieren die einzelnen Matrizen und Cubes im Ergebniskatalog.

Der volle n-1-Untersuchungsumfang ist die Menge der tatsächlich erforderlichen Paare `(Studienzeitpunkt, Kontingenz)` je Zustand. Nicht jede Kontingenz ist in jeder Topologie anwendbar. Ein geplanter Ausfall kann beispielsweise die zusätzliche Kontingenz desselben Betriebsmittels ausschließen. Diese Fälle sind als nicht anwendbar auszuweisen, nicht als erfolgreich berechnet.

**Jahr und Freischaltfenster unterscheiden:** QDS läuft über das vollständige vorgesehene Jahr. n-1 wird für den festgelegten Untersuchungsumfang geplant: entweder das gesamte Jahr oder beispielsweise die relevanten Freischaltfenster. Eine Untersuchung nur der Freischaltfenster ist keine vollständige n-1-Jahresuntersuchung.

![Abb. 1 – Jahresmatrizen und kontingenzerweiterte State Cubes. Vergleichspfeile sind analytische Verknüpfungen, keine zusätzlichen Netzberechnungen.](GridLens_State_Cube_Bilder/01-state-matrix.svg)

*Abb. 1 – Jahresmatrizen und kontingenzerweiterte State Cubes. Vergleichspfeile sind analytische Verknüpfungen, keine zusätzlichen Netzberechnungen.*

### 2.1 Rechnerische Größenordnung

Beispiel: Nicht-Schaltjahr, Stundenraster, 1.000 anwendbare Kontingenzen an jedem Zeitpunkt, 50.000 überwachte Ergebnisreihen je Messgröße.

| Umfang | Studienzeitpunkte je Zustand | Kontingenzfälle je Zustand | Beide n-1-Zustände |
|---|---:|---:|---:|
| Vollständiges Jahr | 8.760 | 8.760.000 | 17.520.000 |
| Eine Woche | 168 | 168.000 | 336.000 |
| 200 Repräsentanten + 100 zusätzliche Zeitpunkte | 300 | 300.000 | 600.000 |

Die letzte Zeile ist eine **hypothetische Auswahl**, keine Empfehlung für eine feste Clusterzahl. Gegenüber dem vollständigen Jahr entspräche sie 96,58 % weniger geplanten Kontingenzfällen, sofern keine weiteren Kontroll- oder Nachberechnungen benötigt werden. Tatsächliche Laufzeit und Genauigkeit sind unbekannt. PowerFactory kann innerhalb eines Sweeps Startzustände und numerische Operationen wiederverwenden; Kontingenzfälle sind deshalb nicht gleichbedeutend mit unabhängig gestarteten Solver-Prozessen.

Bei 50.000 Ergebnisreihen, 8.760 Zeiten und 1.000 Kontingenzen entstehen theoretisch 438 Mrd. potenzielle Zellen je Messgröße und Zustand, entsprechend 3.504 GB reiner Float64-Werte (dezimal). Das ist keine Dateigröße: Anwendbarkeit, native Aufzeichnungsgrenzen, Sparse-Struktur, Metadaten und Kompression bestimmen das tatsächliche Volumen. Bei 300 Zeiten wären es 15 Mrd. potenzielle Zellen bzw. 120 GB reiner Werte.

## 3. Drei Berechnungsmodi

| Modus | Zeitpunkte | Kontingenzen | Ergebnischarakter |
|---|---|---|---|
| Full Analysis | Alle geforderten Zeitpunkte | Alle geforderten anwendbaren Kontingenzen | Native Ergebnisse mit nachgewiesener Abdeckung; exakte Wiederverwendung zulässig |
| Representative Analysis | Medoide, Extrem- und Kontrollzeitpunkte | Alle geforderten anwendbaren Kontingenzen an den ausgewählten Zeiten | Stichprobenbasierte Untersuchung, gewichtete Schätzungen optional |
| Adaptive Analysis | Iterativ ergänzte Auswahl | Optional zusätzlich Screening mit AC-Nachrechnung | Schrittweise verfeinerte Untersuchung mit expliziter Restunsicherheit |

Vollständig bedeutet nicht automatisch zulässig: Konvergenz, Aufzeichnungsgrenzen, Ergebnisqualität und sämtliche relevanten Sicherheitskriterien bleiben zu prüfen. Adaptive Analysis kann bis zur vollständigen Berechnung erweitert werden. Ein Abbruch wegen Rechenbudget oder Zeitlimit ist ein dokumentierter Teilstand, keine Freigabe.

## 4. Berechnungsarchitektur

```mermaid
flowchart TD
  Q["Native QDS-Jahresmatrizen n-0 / n-0′"] --> F["Feature Builder · Betriebsmerkmale"]
  M["Modellrevision · Topologie · Regler · Eingangsdaten"] --> F
  F --> G["Harte Zustandsgruppen"]
  G --> C["Operating Point Clustering"]
  C --> S["Medoide + kritische Extremzeitpunkte + Kontrollen"]
  G --> X["Full Analysis: alle geforderten Zeitpunkte"]
  S & X --> P["Calculation Planner"]
  K["Kontingenzkatalog · Anwendbarkeit"] --> P
  P --> R{"Identische Ergebnisse vorhanden?"}
  R -->|"Ja"| U["Exact Reuse"]
  R -->|"Nein"| N["Fehlende native Berechnungen"]
  N --> H["Optional: natives Screening und AC-Nachrechnung"]
  H --> E["PowerFactory-Ergebnisse"]
  U & E --> D["Sparse Raw State Cubes + Coverage"]
  D --> V["Adaptive Validierung · Clusterfehler"]
  V -->|"Weitere Fälle nötig"| P
  V -->|"Untersuchungsstand dokumentieren"| A["State-Matrix und Visual Analytics"]
  class P,R,D,V teal
```

### 4.1 Zuerst exakte Redundanzen beseitigen

- Gemeinsame n-0-Referenz je kompatibler Analyse nutzen.
- n-1-Referenz nicht je Freischaltszenario vollständig erneut rechnen. Stattdessen die Vereinigungsmenge benötigter Zeit-Kontingenz-Paare bilden und vorhandene Ergebnisse referenzieren.
- Bei einer Erweiterung nur fehlende Paare ergänzen. Unvollständige, gescheiterte oder nicht verifizierte Berechnungen nicht als gültige Cache-Treffer behandeln.
- Identität aus Modellrevision, Netz- und Betriebsmittelparametern, Topologie, zeitabhängigen Eingaben, Reglerzuständen, Hintergrundfreischaltungen, Zeit, Kontingenzdefinition und Solver-/Aufzeichnungseinstellungen bestimmen. Dateinamen oder gleiche Auslastungen reichen nicht aus.
- Zeitabhängige Regler, Speicher und andere Pfadabhängigkeiten beachten: Eine isolierte Momentaufnahme kann von einem chronologisch berechneten Zustand abweichen. Wiederverwendung und Aufteilung in Teil-Sweeps nativ validieren.

Im zuvor geprüften Repository-Stand `c30e69e` nutzt `calculate_n1_case()` einen Referenzcache für exakt gleiche Mengen von Studienzeitpunkten. Teilweise überlappende Zeitmengen sind damit noch nicht automatisch zusammengeführt. Siehe [gridlens_runtime.py, Zeilen 12701–12736](https://github.com/hibra20/grid-analysis/blob/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e/powerfactory/gridlens_runtime.py#L12701-L12736). Dies ist ein historischer, konkret geprüfter Quellcodebezug, keine erneute Prüfung des neuesten Commits.

## 5. Betriebszustände vor der n-1-Berechnung clustern

### 5.1 Harte Gruppen vor numerischem Clustering

Betriebszustände mit unterschiedlichen relevanten Topologien, geplanten Freischaltungen, Netzrevisionen, Kontingenz-Anwendbarkeiten oder diskreten Regelzuständen nicht allein aufgrund ähnlicher Zahlen zusammenfassen. Diese Unterschiede zunächst als Gruppen- oder Trennmerkmale behandeln. Unbekannte Zustände nicht als identisch deklarieren.

Für die State-Matrix werden n-0 und n-0′ gemeinsam betrachtet: Ein ausgewählter Zeitpunkt soll, soweit anwendbar, in n-1 und (n-1)′ untersucht werden. Ein Clustering nur auf Basis der REF-Matrix kann planungsfallspezifische Extremzustände übersehen.

### 5.2 Merkmalsraum

| Merkmal | Quelle / Motivation |
|---|---|
| Auslastungsprofil der Zweige | QDS; räumliche Verteilung und thermische Reserve |
| P, Q, I, U und gegebenenfalls S | Native Messwerte, mit Einheiten, Richtung und Anschlussbezug |
| Δ-Auslastung und Δ-Spannung zwischen n-0 und n-0′ | Planungsfallspezifische Empfindlichkeit |
| Erzeugung, Verbrauch, Gebietsflüsse | Einspeisemuster und Transitflüsse |
| Schalter, Stufensteller, Reglergrenzen, Inselzustand | Diskrete elektrische Zustände |
| Abstand zu relevanten Grenzwerten | Seltene und grenzwertnahe Betriebszustände |
| Sensitivitäten, falls verfügbar und validiert | Kontingenzempfindlichkeit; Ergänzung zur n-0-Auslastung |
| Zeitabhängige Randbedingungen | Wetterabhängige Limits, verfügbare Maßnahmen und weitere tatsächlich modellierte Eingaben |

Merkmale nach Einheiten und fachlicher Relevanz skalieren. Eine globale Mittelung über alle Betriebsmittel kann einzelne kritische Leitungen verdecken. Deshalb neben kompakten Merkmalen auch betriebsmittelspezifische Extrem- und Reserveinformationen behalten. Fehlende Werte separat behandeln; sie sind keine Nullen. Die geplanten DATA-03/04/06/08-Erweiterungen schaffen hierfür wichtige Grundlagen.

### 5.3 Kandidaten für das Clustering

| Verfahren | Nutzen | Grenze |
|---|---|---|
| K-Medoids | Repräsentant ist ein realer Studienzeitpunkt | Aufwand bei großen Gruppen; Distanzmaß entscheidend |
| Hierarchisch (z. B. Ward auf skalierten euklidischen Merkmalen) | Mehrstufige Unterteilung, nachvollziehbare Verfeinerung | Speicher-/Rechenaufwand bei vielen Zeitpunkten |
| K-Means | Einfacher Vergleichsalgorithmus | Zentroid ist kein realer Netzbetriebszustand; nächstgelegenen realen Zeitpunkt wählen |
| DBSCAN/HDBSCAN | Ungewöhnliche bzw. seltene Betriebsregime | Parameter- und skalierungsabhängig; Ausreißer dürfen nicht entfallen |
| PCA | Merkmalsreduktion | Kein Clustering-Verfahren; seltene sicherheitsrelevante Merkmale können verloren gehen |

**Startvorschlag:** Topologieabhängiges K-Medoids plus unabhängige Extremwertauswahl. Hierarchische Verfeinerung und einfache Zeitstichproben als Vergleich. Algorithmus, Clusterzahl und Merkmalsgewichte nicht vorab als optimal festlegen.

```mermaid
flowchart LR
  Y["8.760 Zeitpunkte"] --> T1["Topologiegruppe A"]
  Y --> T2["Topologiegruppe B"]
  T1 --> C1["Cluster A1"]
  T1 --> C2["Cluster A2"]
  T2 --> C3["Cluster B1"]
  C1 --> M1["Realer Medoid t1"]
  C2 --> M2["Realer Medoid t2"]
  C3 --> M3["Realer Medoid t3"]
  Y --> E["Unabhängige Extrem- und Kontrollzeitpunkte"]
  M1 & M2 & M3 & E --> P["Gemeinsame n-1 / (n-1)′-Zeitpunktauswahl"]
```

![Abb. 2 – Identische Topologie als harte Gruppierung; innerhalb jeder Gruppe Auswahl realer Medoide. Die Punktwolken sind synthetisch und stellen keine nachgewiesenen elektrischen Ähnlichkeiten dar.](GridLens_Adaptive_N1_Bilder/01-topologie-und-clustering.png)

*Abb. 2 – Identische Topologie als harte Gruppierung; innerhalb jeder Gruppe Auswahl realer Medoide. Die Punktwolken sind synthetisch und stellen keine nachgewiesenen elektrischen Ähnlichkeiten dar.*

### 5.4 Auswahl kritischer Zeitpunkte

Zusätzlich zu Medoiden gezielt auswählen: lokale Maxima der Zweigauslastung, Minima/Maxima der Spannungen, geringe Reserven, starke Änderungen von Leistungsflüssen, auffällige zeitgleiche Planungsdifferenzen, Änderungen der Topologie und Grenzen von Freischaltfenstern. Auch Betriebszustände mit niedriger n-0-Auslastung kontrollieren; gerade dort können Kontingenzen unerwartete Umlagerungen auslösen.

Kontrollzeitpunkte möglichst über verschiedene Cluster, Saison- und Zeitbereiche verteilt wählen. Unabhängige Prüfzeitpunkte von der zur Optimierung genutzten Auswahl trennen. Keine Auswahl ausschließlich anhand bereits bekannter Engpässe.

![Abb. 3 – Beispielwoche: 4 Medoide, 4 zusätzliche Extremzeitpunkte und 3 Kontrollzeitpunkte. Beide Jahresmatrizen werden gemeinsam betrachtet; die tatsächliche Auswahl muss mehrere elektrische Merkmale berücksichtigen.](GridLens_Adaptive_N1_Bilder/02-auswahl-kritischer-zeitpunkte.png)

*Abb. 3 – Beispielwoche: 4 Medoide, 4 zusätzliche Extremzeitpunkte und 3 Kontrollzeitpunkte. Beide Jahresmatrizen werden gemeinsam betrachtet; die tatsächliche Auswahl muss mehrere elektrische Merkmale berücksichtigen.*

## 6. Adaptive Verfeinerung

1. Initiale Stichprobe aus Medoiden, Extrem- und Kontrollzeitpunkten erzeugen.
2. An diesen Zeiten beide n-1-Zustände mit der vorgesehenen Kontingenzliste berechnen.
3. Native Resultate importieren und fachlich vergleichen.
4. Innerhalb eines Clusters prüfen, ob Kontingenzfolge, Grenzwertklasse, Extremwerte und REF/OUTAGE-Differenzen hinreichend ähnlich sind.
5. Bei Abweichungen, unbekannten Zuständen oder kritischen Befunden weitere Mitglieder auswählen. Cluster ggf. teilen. Bereits berechnete Zeit-Kontingenz-Paare unverändert wiederverwenden.
6. Verbleibende Unsicherheit und Abdeckung ausweisen; falls eine vollständige Beurteilung notwendig ist, die fehlenden Fälle vollständig nachberechnen.

```mermaid
flowchart TD
  A["Cluster mit Medoid und Kontrollzeitpunkten"] --> B["Native n-1 / (n-1)′-Ergebnisse"]
  B --> C{"Abweichende Befunde, kritische Grenzen oder unklare Qualität?"}
  C -->|"Ja"| D["Cluster teilen / weitere Mitglieder prüfen"]
  D --> E["Nur fehlende Berechnungen"]
  E --> B
  C -->|"Nein"| F["Repräsentatives Ergebnis mit Restunsicherheit"]
  F --> G{"Vollständige Sicherheitsbewertung erforderlich?"}
  G -->|"Ja"| H["Alle verbleibenden erforderlichen Fälle berechnen"]
  G -->|"Nein"| I["Repräsentative Analyse veröffentlichen"]
```

Eine unauffällige Kontrollstichprobe ist keine mathematische Garantie für alle nicht berechneten Mitglieder. Akzeptanzkriterien, Budgets und Abbruchbedingungen gemeinsam fachlich festlegen; keine vorgegebenen Performance- oder Genauigkeitszielwerte in diesem Entwurf.

![Abb. 4 – Adaptive Ergänzung am Beispiel von 12 Zeiten und 5 Kontingenzen. 10, danach 25 und optional alle 60 Paare sind AC-berechnet. Ein offener grauer Bereich ist kein unkritischer Befund.](GridLens_Adaptive_N1_Bilder/03-adaptive-nachberechnung.png)

*Abb. 4 – Adaptive Ergänzung am Beispiel von 12 Zeiten und 5 Kontingenzen. 10, danach 25 und optional alle 60 Paare sind AC-berechnet. Ein offener grauer Bereich ist kein unkritischer Befund.*

## 7. Kontingenz-Screening als zweite Optimierungsachse

PowerFactory dokumentiert native Verfahren für schnelles Kontingenz-Screening mit AC-Neuberechnung kritischer Fälle sowie zeitabhängige Sweeps [S2]. Deshalb zuerst die vorhandene native Funktion und deren Schnittstellen prüfen, bevor eigene LODF-/DC-Screening-Verfahren entwickelt werden.

| Ebene | Vollständiger Modus | Optionaler reduzierter Modus |
|---|---|---|
| Zeitachse | Alle erforderlichen Zeiten | Repräsentanten + Extrem-/Kontrollzeiten |
| Kontingenzachse | Alle anwendbaren Kontingenzen detailliert | Screening und gezielte AC-Nachrechnung |
| Betriebsmittelachse | Alle geforderten überwachten Größen | Native Sparse-Aufzeichnung mit klarer Präsenz und Aufzeichnungsgrenze |

Screening-Methode und vollständige AC-Berechnung separat ausweisen. Besonders Inselbildung, Nichtkonvergenz, Spannung, Blindleistungs-/Reglergrenzen und topologisch besondere Kontingenzen berücksichtigen. Keine Fälle allein aufgrund ähnlicher Kontingenznamen oder geringer n-0-Belastung ausschließen. Screening-Grenzwerte und Sicherheitsmargen gegen vollständige AC-Referenzen messen. Die Kontingenzliste kann je Topologie unterschiedlich anwendbar sein.

Native PowerFactory-Funktionen, Lizenz-/Versionsabhängigkeiten, beliebige Zeitpunktauswahl, Batchbildung, Parallelisierung und Wiederherstellung der Study-Case-Zustände sind offene Implementierungs- und Validierungspunkte. Keine Annahme, dass ein einzelner nativer Sweep jede beliebige Liste unterstützt.

![Abb. 5 – Separates Screening entlang der Kontingenzachse. Von 128 erforderlichen Paaren sind im Beispiel 40 ausgewählt, davon 25 nur gescreent, 14 AC-berechnet und ein AC-Versuch fehlgeschlagen. Die restlichen 88 Paare sind offen.](GridLens_Adaptive_N1_Bilder/04-zeit-kontingenz-screening.png)

*Abb. 5 – Separates Screening entlang der Kontingenzachse. Von 128 erforderlichen Paaren sind im Beispiel 40 ausgewählt, davon 25 nur gescreent, 14 AC-berechnet und ein AC-Versuch fehlgeschlagen. Die restlichen 88 Paare sind offen.*

## 8. Wiederkehrende Engpässe nach der Berechnung zusammenfassen

**Contingency Impact Episode:** zusammenhängender Abschnitt von Studienzeitpunkten, an denen dieselbe hypothetische Kontingenz dasselbe überwachte Betriebsmittel über denselben fachlichen Grenzwert bringt. Kein tatsächlich eingetretener Ausfall und keine tatsächliche Störungsdauer.

### 8.1 Konkretes Beispiel

Ausfall L02, betroffenes Betriebsmittel L01, thermische Grenze 100 %. Alle Werte sind illustrative native Stundenwerte, keine Messung aus GridLens.

| Zeit (Stundenintervall ab) | Auslastung | Überschreitung | Episode |
|---|---:|---:|---|
| 08:00 | 90 % | 0 pp | – |
| 09:00 | 110 % | 10 pp | E1 |
| 10:00 | 122 % | 22 pp | E1 |
| 11:00 | 127 % | 27 pp | E1 |
| 12:00 | 114 % | 14 pp | E1 |
| 13:00 | 97 % | 0 pp | – |
| 14:00 | 85 % | 0 pp | – |
| 15:00 | 107 % | 7 pp | E2 |
| 16:00 | 117 % | 17 pp | E2 |
| 17:00 | 104 % | 4 pp | E2 |

```text
Zeit        08  09  10  11  12  13  14  15  16  17
Überlast     ·   ■   ■   ■   ■   ·   ·   ■   ■   ■
Episode          └──── E1 ───┘           └─ E2 ─┘
```

| Kennwert | E1 | E2 | Gesamt |
|---|---:|---:|---:|
| Studienzeitdauer (h) | 4 | 3 | 7 |
| Maximum (%) | 127 | 117 | 127 |
| Intensität (pp·h) | 73 | 28 | 101 |
| Episodenanzahl | 1 | 1 | 2 |

Die Zeitdauer setzt ein bekanntes Stundenraster und die vereinbarte Zuordnung der Werte zu Stundenintervallen voraus. Intensität ist die zeitgewichtete Überschreitung, keine thermische Alterung oder realisierte Ausfallenergie.

![Abb. 6 – Zwei zusammenhängende Episoden gemäß der Beispielrechnung in Abschnitt 8.1. Die 7 Studienzeitstunden und 101 pp·h sind exakt aus den illustrativen Werten abgeleitet.](GridLens_Adaptive_N1_Bilder/05-engpassepisoden.png)

*Abb. 6 – Zwei zusammenhängende Episoden gemäß der Beispielrechnung in Abschnitt 8.1. Die 7 Studienzeitstunden und 101 pp·h sind exakt aus den illustrativen Werten abgeleitet.*

### 8.2 Episodenbildung und Mustergruppen

- Episodenschlüssel: Ergebnisidentität/State, Kontingenz, Betriebsmittel, Messgröße, Anschluss, Grenzwertprofil.
- Zeiten chronologisch sortieren; nur tatsächlich benachbarte, gültige und vergleichbare kritische Intervalle zusammenführen.
- Lücken, unbekannte Zustände, Nichtkonvergenz und nicht berechnete Zeiten nicht überbrücken. Als offene oder unterbrochene Episode kennzeichnen, sofern Grenzen unbekannt sind.
- Bei rein repräsentativer Berechnung keine tatsächlichen zusammenhängenden Jahresstunden behaupten. Nicht chronologisch benachbarte Mitglieder desselben Clusters bilden keine Episode.
- Zusätzlich können wiederkehrende Muster nach gleichen Kontingenz-Betriebsmittel-Paaren, ähnlichen betroffenen Netzzweigen oder Zustandsübergängen gruppiert werden. Diese Mustergruppen behalten alle ursprünglichen Episoden und Rohdatenreferenzen.

## 9. IT-Architektur: Adaptive Sparse State Cube

```mermaid
flowchart TD
  PF["PowerFactory · native QDS und n-1-Ergebnisse"] --> R["L1 · Immutable Raw Result Store"]
  R --> Q["QDS: 2D-Jahresmatrizen"]
  R --> N["n-1: Sparse 3D-Cubes"]
  SQL["L0 · SQLite: Calculation Registry, Assets, Topologie, Cluster, Coverage"] --> D["DuckDB · gemeinsamer analytischer Zugriff"]
  Q & N --> D
  D --> M["L2 · Materialized Sub-Cubes und Episoden"]
  D --> F["L3 · Dynamische Abfragen und Data Tiles"]
  M --> F
  F --> A["Arrow / NumPy · binäre API / JSON"]
  A --> UI["L4 · React · State-Matrix · Figma · Custom Charts"]
  UI -->|"Gezielte Nachberechnung anfordern"| P["Calculation Planner · ausdrückliche Ausführung"]
  SQL --> P
  P --> PF
  class D,M,F teal
```

### 9.1 Datenprodukte und Verantwortlichkeiten

| Produkt | Zielablage | Inhalt |
|---|---|---|
| Calculation Registry | SQLite | Berechnungsidentität, Anforderungen, Methode, Ergebnisreferenzen, Status |
| QDS | Parquet | Vollständige native Jahreswerte, Qualitätsinformationen |
| Feature Store | SQLite-Katalog + spaltenorientierte Datei bei größerem Volumen | Versionierte QDS-Merkmale und Skalierung |
| Cluster Catalog | SQLite bzw. kompakte Parquet-Zuordnungen | Gruppen, Mitglieder, Medoide, Gewichte, Distanzen, Auswahlgründe |
| n-1 Raw Cube | Ziel: Parquet | Native sparse Zellen, Codes, Präsenz- und Qualitätsinformationen |
| Coverage Layer | SQLite-Katalog + ggf. komprimierte Zeit-/Kontingenzblöcke | Geforderte, anwendbare und berechnete Paare sowie Methoden und Ergebnisse |
| Derived Sub-Cubes | SQLite oder Parquet | Extrema, Kontingenz-Paare, Episoden, Qualitätszähler, vergleichbare Differenzen |
| Dynamic Data Tiles | Begrenzter Cache | Darstellungsabhängige Ausschnitte und Auflösungen |

Die Tabellen-/Dateinamen sind fachliche Vorschläge, keine endgültige Schemafestlegung. Die bereits geplante n-1-Parquet-Migration aus DATA-05 ist Voraussetzung für das vollständige Zielbild, nicht als bereits abgeschlossen zu verstehen. Eine vollständig materialisierte Matrix aller potenziellen n-1-Zellen ist nicht erforderlich.

### 9.2 Abdeckung, Herkunft und Zellqualität getrennt halten

Nicht alle Statusinformationen sind Alternativen zueinander. Eine nativ berechnete Zelle kann beispielsweise exakt wiederverwendet worden sein und trotzdem einen nativen Lesefehler enthalten. Deshalb getrennte Dimensionen führen:

| Achse | Beispiele |
|---|---|
| Anwendbarkeit und Anforderung | required, not_applicable, out_of_scope |
| Ausführungsstatus | pending, completed, partial, failed, not_calculated |
| Berechnungsmethode | AC, DC, linearised, screened, unknown |
| Herkunft | native_calculation, exact_reuse, representative, estimated |
| Zellqualität | value, not_recorded, missing_row, missing_column, read_error, nonconverged, unknown; weitere native Zustände |

Eine nicht aufgezeichnete Zelle ist nicht zwingend eine nicht berechnete Kontingenz. Native Aufzeichnungsgrenzen erlauben nur die belegten Aussagen (z. B. ein nachweislich innerhalb der Aufzeichnungsgrenze liegender Wert), keinen frei ergänzten Messwert. Ein fehlender Kontingenzdatensatz kann auch auf eine fehlgeschlagene Berechnung hinweisen. Native Codes und explizite Präsenz bleiben erhalten.

### 9.3 Clustergewichte und analytische Sichten

Für jedes Cluster k: Mitgliedszeiten, Dauergewicht w(k), realer Repräsentant, Berechnungsabdeckung und Auswahlbegründung speichern. Das Dauergewicht ist die Summe der vereinbarten Studienzeitintervalle der Mitglieder, keine Ausfallwahrscheinlichkeit. Nur anwendbare und fachlich kompatible Zeit-Kontingenz-Paare zusammenfassen.

Eine geschätzte jährliche Überschreitungsdauer könnte mit `sum(w(k) * indicator(x_medoid(k) > limit))` gebildet werden. Für bereits nativ berechnete Mitglieder ihre tatsächlichen Werte benutzen und nur die verbleibenden Mitglieder dem Schätzwert zuordnen; niemals doppelt gewichten. Eine solche Schätzung getrennt von beobachteter Überschreitungsdauer ausgeben. Keine synthetischen Jahreswerte in den autoritativen Rohdaten speichern.

Maxima der Stichprobe sind beobachtete Maxima, keine garantierten Jahresmaxima. Ein Minimum oder Maximum je Betriebsmittel über unterschiedliche Kontingenzen ist ein synthetischer Worst-Case-Ausschnitt, kein simultaner physikalischer Zustand.

![Abb. 7 – Ein Cluster kann nicht benachbarte Stunden enthalten. Die ausgefüllten Punkte sind native Beobachtungen, die offenen Rauten lediglich illustrative Repräsentantenwerte. Aus ihnen dürfen keine tatsächlichen Episoden abgeleitet werden.](GridLens_Adaptive_N1_Bilder/06-beobachtung-und-repraesentation.png)

*Abb. 7 – Ein Cluster kann nicht benachbarte Stunden enthalten. Die ausgefüllten Punkte sind native Beobachtungen, die offenen Rauten lediglich illustrative Repräsentantenwerte. Aus ihnen dürfen keine tatsächlichen Episoden abgeleitet werden.*

## 10. Visual Analytics: Berechnungsabdeckung sichtbar machen

```mermaid
flowchart TD
  C["Gemeinsamer Auswahlkontext<br/>Zeit · Szenario · Kontingenz · Asset · Messgröße"] --> S["State-Matrix"]
  C --> H["Kontingenz × Zeit<br/>Coverage Heatmap"]
  C --> M["Netzkarte<br/>Single Contingency / Worst Case / Delta"]
  C --> P["Kontingenz × Betriebsmittel<br/>Heatmap / Sankey"]
  C --> E["Episoden · Jahreskalender"]
  C --> J["Density Scatter · KDE · Joint Plot"]
  S & H & M & P & E & J --> D["Gemeinsamer analytischer Sub-Cube / Data Tile"]
```

- State-Matrix: pro Zustand Anforderung, native Abdeckung, Screening-Anteil, nicht berechnete und fehlgeschlagene Fälle; Grenzwertverletzungen und Qualität getrennt.
- Coverage Heatmap: auf beiden Achsen Zeit und Kontingenz, klare Darstellung von AC-berechnet, gescreent, repräsentativ zugeordnet, offen und fehlgeschlagen. Keine irreführende Grünfärbung nicht berechneter Fälle.
- Netzkarte: bei Auswahl eines nicht berechneten Zeitpunkts die Lücke anzeigen oder explizit zum Repräsentanten wechseln; geschätzte Werte nur in klar gekennzeichnetem Modus.
- Episoden: tatsächliche berechnete kritische Intervalle, unbekannte Zwischenräume, Wiederholungsmuster und Verknüpfung zur Kontingenz-Betriebsmittel-Matrix.
- Verteilungen und Dichteplots: beobachtete Werte von gewichteten Schätzungen unterscheiden; Vergleich nur auf kompatiblen Paaren.
- Drill-down: Rückverfolgung auf native Werte, Modellrevision, Berechnungsstatus und Herkunft. Gezielte Nachberechnung fehlender Fälle anbieten, ohne beim bloßen Filter- oder Ansichtswechsel PowerFactory zu starten.

Gemeinsame analytische Projektionen nach imMens und dynamische Data Tiles/Prefetching nach Falcon unterstützen die interaktive Verarbeitung. Die Rohdaten, die fachlichen Kennzahlen und die visuelle Auflösung bleiben getrennt. Visuelle Aggregation darf keine bekannte Grenzwertverletzung verbergen. Die bereits bestehende State-Cube-Dokumentation beschreibt diese Speicher- und Interaktionsarchitektur ausführlich.

## 11. Validierung und experimentelles Vorgehen

### 11.1 Vergleichsdesign

| Variante | Inhalt |
|---|---|
| V0 | Vollständige native AC-Referenz in einem festgelegten repräsentativen Testumfang |
| V1 | V0 + exakte Referenzwiederverwendung und inkrementelle Ergänzung |
| V2 | Nur Zeitstichprobe mit einfachem Raster als Vergleich |
| V3 | Topologieabhängiges Clustering + Extremzeitpunkte |
| V4 | V3 + adaptive Kontroll- und Nachberechnungen |
| V5 | Optional V4 + natives Kontingenz-Screening |

Kleine reproduzierbare Netzmodelle für Funktions- und Fehlertests; anschließend vollständige AC-Referenzperioden mit unterschiedlichen Topologien, Last-/Erzeugungsprofilen und seltenen kritischen Fällen. Wo technisch vertretbar, eine vollständige Jahresreferenz als stärksten Vergleich ergänzen. Ohne eine solche Referenz keine allgemeine Aussage über die Jahresgenauigkeit treffen. Bewertungs- und Entwicklungsfälle trennen, auch zeitlich zusammenhängende Hold-out-Blöcke verwenden.

### 11.2 Kennwerte

| Dimension | Messgröße |
|---|---|
| Netzberechnung | Soll-/Ist-Paare, exakte Cache-Treffer, AC-/Screening-Fälle, Fehler, wall-clock-Zeit |
| Klassifikation | False Negatives, False Positives, Recall kritischer Fälle, getrennt nach State und Kriterium |
| Schwere | Abweichung von Maxima, Überschreitungshöhen, Verteilungen und Rangfolgen |
| Dauer | Fehler gewichteter Studienzeitdauer/Intensität; Episodenfehler nur bei chronologisch belegbarer Abdeckung |
| State-Matrix | Übersehene neue/verschärfte Verstöße und Abweichungen der zeitgleichen State-Deltas |
| Qualität | Nicht berechnete, nicht anwendbare, fehlende und nicht konvergierte Fälle; vollständig deklarierte Abdeckung |
| IT | Importdauer, Dateigröße, RAM, Sub-Cube-Erstellung, Abfragezeit, Übertragung, Browser-Rendering |

False Negatives bei seltenen schwerwiegenden Verletzungen ausdrücklich ausweisen, nicht durch Durchschnittsgenauigkeit verdecken. Recall beispielsweise `TP / (TP + FN)` auf einem unabhängigen, vollständig berechneten Prüfbestand; falls keine positiven Fälle vorliegen, nicht als 100 % deklarieren. Ergebnisse je Betriebsmittel und Kontingenz nachvollziehbar halten. Keine vorgegebenen Zielwerte; Entscheidung anhand beobachteter Qualität, Aufwand und fachlicher Freigabe.

### 11.3 Freigabelogik

- Exakte Wiederverwendung erst nach native-equivalence-Tests einschließlich chronologischer Abhängigkeiten und Zustandswiederherstellung.
- Reduzierte Methoden zunächst als explorative Engineering-Auswertung mit klarer Abdeckung bereitstellen.
- Keine ungeprüfte Übertragung von Repräsentantenergebnissen auf die verbindliche State-Matrix. Bekannte Verstöße bleiben sichtbar.
- Vollständige AC-Nachberechnung für eine vollständige Bewertung, sofern keine gesondert nachgewiesene und fachlich akzeptierte alternative Prüfmethode vorliegt.
- Ursprüngliche Rohdaten, alte Analysen und verwendete Parameter erhalten; Ergebnisse nachweisbar reproduzieren.

## 12. Arbeitspakete und Abhängigkeiten

| ID | Ziel | Ergebnis |
|---|---|---|
| AN1-01 | Bestehende native Berechnung und Wiederverwendung analysieren | Ausgangsmessung und Calculation Registry-Konzept |
| AN1-02 | Gemeinsame n-1-Referenz und inkrementelle Paarabdeckung | Vermeidung exakt redundanter Berechnungen |
| AN1-03 | Coverage Layer und Sparse-Rohdatenvertrag | Vollständige Herkunfts-, Methoden- und Qualitätsinformationen |
| AN1-04 | Contingency Impact Episodes | Wiederkehrende Engpassfolgen aus nativen Daten visualisieren |
| AN1-05 | Betriebsmerkmale und harte Gruppen definieren | Versionierter Merkmals- und Topologiekatalog |
| AN1-06 | Clustering und Extremzeitpunktauswahl experimentell vergleichen | Reproduzierbare repräsentative Untersuchungspläne |
| AN1-07 | Adaptive Verfeinerung und Nachberechnung | Schrittweise Ergänzung mit dokumentierter Restunsicherheit |
| AN1-08 | Native Screening-Optionen untersuchen | Vergleich mit vollständiger AC-Berechnung |
| AN1-09 | State Cube, Data Tiles und verknüpfte Visualisierungen | Transparente Analyse von Abdeckung, Engpassmustern und Deltas |
| AN1-10 | Gesamtvalidierung und Dokumentation | Messwerte, Grenzen, fachliche Entscheidung über Einsatzmodi |

```mermaid
flowchart TD
  A["AN1-01 · Ist-Analyse und Benchmark"] --> B["AN1-02 · Exakte Wiederverwendung"]
  A --> C["AN1-03 · Coverage / Rohdaten"]
  C --> D["AN1-04 · Episoden"]
  C --> E["AN1-05 · Merkmale / Topologie"]
  E --> F["AN1-06 · Clustering"]
  B & F --> G["AN1-07 · Adaptive Verfeinerung"]
  A --> H["AN1-08 · Screening-Experiment"]
  C & D --> I["AN1-09 · Visual Analytics"]
  G & H & I --> J["AN1-10 · Validierung und Freigabe"]
```

Die ersten drei Arbeitspakete und Episoden können unabhängig von einer Entscheidung für approximative Verfahren begonnen werden. Clustering, Screening und adaptive Auswahl zunächst in einem isolierten Experiment erproben. Kein Umbau produktiver Berechnungen vor fachlicher Freigabe.

## 13. Offene Designentscheidungen

| Frage | Startvorschlag |
|---|---|
| Welcher n-1-Umfang ist verbindlich? | Je Analyse explizit festlegen: ganzes Jahr oder Freischaltfenster, Zeitraster und Kontingenzkatalog |
| Welche Betriebszustände dürfen exakt wiederverwendet werden? | Nur nachgewiesen identische physikalische Eingangszustände, Berechnungsmethoden und erforderliche Ergebnisabdeckung |
| Wie viele Cluster? | Ergebnisoffen anhand vollständiger Vergleichsberechnungen und adaptiver Verfeinerung |
| Screening selbst entwickeln? | Zuerst native PowerFactory-Funktionen prüfen |
| Repräsentative Jahresstatistik? | Optional, separat als Schätzung und mit Abdeckung ausweisen |
| Wie lange Ereignisse clustern? | Nur nachgewiesen benachbarte gültige Intervalle; Mustergruppen unabhängig davon |
| Welche Sub-Cubes dauerhaft speichern? | Nach Nutzungshäufigkeit, Datenvolumen und Messung; vollständige Rohdatenbasis erhalten |

## 14. Wissenschaftliche und technische Grundlagen

Die folgenden Quellen motivieren Teilaspekte. Sie validieren nicht die konkrete GridLens-Architektur oder ihre Genauigkeit.

- **[S1] Data reduction via clustering and averaging for contingency and reliability analysis (2012).** International Journal of Electrical Power & Energy Systems 43(1), 1435–1442. [DOI 10.1016/j.ijepes.2012.07.011](https://doi.org/10.1016/j.ijepes.2012.07.011). Repräsentative Betriebszustände als Reduktion des Untersuchungssatzes; Fallstudie an einem kleinen Netz. Kein Nachweis der Übertragbarkeit auf GridLens.
- **[S2] DIgSILENT – Contingency Analysis.** [Funktionsübersicht](https://faq.digsilent.de/en/contingency-analysis.html), [Methodenbeschreibung](https://faq.digsilent.de/en/paper-reader-pf-en/contingency-analysis-analysing-n-1-n-k-fault-outages.html). Herstellerquelle zu Screening, AC-Neuberechnung und Time Sweep. Native API, Version, Lizenz und konkrete Ergebnissemantik separat prüfen.
- **[S3] Hierarchical Agglomerative Clustering for Efficient Annual Voltage Security Assessment in Very-High RES Penetrated Power Systems (2026).** [arXiv:2608.28296](https://arxiv.org/abs/2608.28296). Preprint zu repräsentativen Betriebspunkten, PCA und hierarchischem Clustering auf Basis von Spannungsrisikomerkmalen. Nicht als peer-reviewter oder allgemeingültiger Leistungsnachweis verwenden.
- **[S4] Liu, Jiang, Heer (2013): imMens – Real-time Visual Querying of Big Data.** [DOI 10.1111/cgf.12129](https://doi.org/10.1111/cgf.12129). Vorbereitete multidimensionale Projektionen und Data Tiles als Grundlage der interaktiven Analyse.
- **[S5] Falcon – Balancing Interactive Latency and Resolution Sensitivity for Scalable Linked Visualizations (2019).** [Publikationsseite](https://idl.uw.edu/papers/falcon). Interaktionsabhängige Indizes, Prefetching und progressive Auflösung als Grundlage der dynamischen Visualisierung.
- **[S6] Interner Bezug:** GridLens State Cube & Visual Analytics Architecture v0.4; DATA-01 bis DATA-08; PERF-D-Anforderungen. Relevanter historischer Repository-Stand: [c30e69e](https://github.com/hibra20/grid-analysis/tree/c30e69eff21f65b7ac485fec0c6e2fd2a989cd0e).

S1–S3 wurden für diese Dokumentation anhand zugänglicher Publikationsinformationen bzw. Herstellerangaben geprüft; keine Volltextreproduktion oder unabhängige Reproduktion der Forschungsergebnisse. S4–S6 sind Architekturbezüge aus der bisherigen GridLens-Diskussion.

## 15. Zusammenfassung des Zielbildes

> Einmal exakt berechnen, vorhandene Ergebnisse wiederverwenden, ähnliche Betriebszustände für reduzierte Untersuchungen gezielt auswählen, Unsicherheit adaptiv verkleinern und wiederkehrende Engpassfolgen aus den gespeicherten Ergebnissen verständlich visualisieren.

Die 2×2-State-Matrix bleibt erhalten. Der Adaptive Sparse State Cube erweitert ausschließlich den n-1-Teil um die explizite Berechnungsabdeckung, Repräsentation und inkrementelle Ergänzung. Native Ergebnisse bleiben unverändert. Die tatsächliche Berechnungsersparnis und die Aussagekraft reduzierter Verfahren müssen durch eigene Versuche belegt werden. Das Repository wurde nicht verändert.
