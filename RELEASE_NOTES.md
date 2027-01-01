# Multi-Source Intelligence Dashboard 1.0.0

## Enthalten

- PowerFactory-Anbindung mit dem Rechenpackage `outage_assessment` aus GridLensAssessment
- Betriebsmittel nur einmal je Datenbank gespeichert (Datenbanklayout 28), neue Dateien sind dadurch kleiner;
  vorhandene Dateien bleiben lesbar
- n-1-Ergebnisse als Parquet-Dateien (Datenbanklayout 27), Verlauf über die Studienzeit, nicht konvergierte Ausfälle
- Dashboard 1.0.0
- Windows-Installation und Startskripte
- Konfigurationstemplates
- Anwender- und Integrationsdokumentation
- Konsolidierte Custom-Chart-Bibliothek mit Verteilungen, Profilen, Episoden, Kontingenzen und wirtschaftlichen Auswertungen
- Rein lokaler Zugriff, gehärtete SVG-/Tooltip- und Exportverarbeitung
- Release-Positivliste, Dateihashes, Git-Hygieneprüfung und getrennt gekennzeichnete lokale Kandidaten

## Hinweise

Das Paket ist fuer die lokale, PowerFactory-basierte Auswertung vorgesehen. Eine vorhandene
`outage-assessment.config.json`, Prompts, Skills oder Zugangsdaten werden nicht in das Paket aufgenommen.
Ein `-candidate`-Paket ist ein ungeprüfter Snapshot und keine freigegebene Auslieferung.
Vor öffentlicher Veröffentlichung sind Projektlizenz und Windows-/PowerFactory-Abnahme zu klären.

## Installation

Die ZIP-Datei entpacken und `scripts/setup.cmd` ausfuehren.
