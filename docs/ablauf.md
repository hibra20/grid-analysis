# Ablauf: Berechnung und Dashboard

```mermaid
flowchart TD
    A(["Start"]) --> B{"Startweg?"}

    B -->|"PowerFactory"| C["start_assessment.py ausführen"]
    C --> D["Installation bei Bedarf vorbereiten<br/>Dashboard-Server starten oder wiederverwenden"]
    D --> CM["Fallmanager öffnen<br/>Berechnung benennen, Fälle und Optionen wählen"]
    CM --> R{"Ergebnisquelle?"}
    R -->|"Neue Berechnung"| CALC["Gewählte QDS- und/oder n-1-Läufe berechnen<br/>Geänderte PowerFactory-Einstellungen wiederherstellen und prüfen"]
    R -->|"Gespeicherter Lauf: Results"| KEPT["Vorhandene native Ergebnisse laden<br/>Keine erneute Netzberechnung"]
    CALC --> IMPORT["Native Ergebnisse fallweise importieren"]
    KEPT --> IMPORT
    IMPORT --> FIRST["Erster Planungsfall gespeichert:<br/>Dashboard im Browser öffnen"]
    IMPORT --> REST["Weitere Ergebnisse importieren<br/>Analyse als vollständig markieren"]
    FIRST --> E["Dashboard anzeigen"]
    REST -.->|"Status und Ergebnisse aktualisieren"| E

    B -->|"Manuell"| F["start-dashboard.cmd (Windows) oder start-dashboard.command (Mac)<br/>mit vorhandener, gültiger Ergebnisdatenbank"]
    F --> G["Lokalen Dashboard-Server starten<br/>Datenbank und zugehörige Ergebnisdateien lesen"]
    G --> E

    E --> H{"Analysen vorhanden?"}
    H -->|"Ja"| I["Analyse auswählen<br/>Standard: neueste Analyse mit Szenario"]
    H -->|"Nein"| J["Leerer Dashboard-Zustand"]
    J --> K{"Ergebnisse bereitstellen"}
    K -->|"Andere Datenbank"| DB["Vorhandene SQLite-Ergebnisdatenbank öffnen"]
    K -->|"Parquet-Archiv"| ARCHIVE["Archiv prüfen, in neue Datenbank<br/>wiederherstellen und öffnen"]
    K -->|"Native PowerFactory-Ergebnisse"| C
    DB --> H
    ARCHIVE --> H

    I --> L["Dashboard verwenden"]
    L --> M["Bewertung je Szenario · Zeitverläufe · Charts<br/>Vergleich · Netzkarte"]

    style F fill:#dbeafe,color:#1e40af,stroke:#2563eb
    style G fill:#dbeafe,color:#1e40af,stroke:#2563eb
```

- GridLensAssessment kann seine Ergebnisse zusätzlich hierher exportieren: im dortigen Case-Manager in Schritt 3 „Export to dashboard“ wählen. Unter „Database“ steht dort, in welche Datei: eine vorhandene bekommt den Lauf als neue Studie dazu, eine neue wird angelegt, leer gilt die eingerichtete Datenbank.
- Der manuelle Start führt keine PowerFactory-Berechnung aus. Native Ergebnisse werden über den PowerFactory-Fallmanager importiert.
- Datenbankwechsel und Archivoperationen sind nur verfügbar, wenn der Server den lokalen Dateizugriff erlaubt; im Netzwerkbetrieb sind sie standardmäßig deaktiviert.
- Bei neueren Importen gehören die SQLite-Datei und der zugehörige `.values`-Ordner zusammen. Ein vollständiges Parquet-Archiv enthält zusätzlich ein `manifest.json` und die archivierten Tabellen.
- PowerFactory rechnet und exportiert nur. Bewertet wird im Dashboard aus den gespeicherten Rohwerten, mit einstellbaren Grenzwerten. Datenbanken früherer Versionen können zusätzlich eine gespeicherte PowerFactory-Bewertung enthalten. Bei reinen n-1-Läufen fehlen QDS-abhängige Ansichten.

## Ziele (Stand 13.12.2026)

Der Ablauf oben ist umgesetzt. Die folgenden Punkte sind es noch nicht.

| Wann | Ziel |
|---|---|
| Als Nächstes | Status je Befund: Neu, Verschärft, Unverändert, Verbessert, Behoben. Ein fehlender Wert ist „nicht bewertbar“, nie „behoben“. Die Toleranz ist offen. |
| Als Nächstes | IBN und ABN aus den Aktivierungszeiten der Ausbaustufen (Schaltbausteine) und die Netzkarte zum Stichtag. Voraussetzung ist eine feste Kennung je Betriebsmittel. |
| 2027 | State Cube mit Data Tiles, Entscheidung Rust oder Python nach Messung, PDF-Bericht aus derselben Bewertung, Vergleich über Modellstände. |
| Zurückgestellt | Weiterentwicklung der n-1-Betrachtung. |
