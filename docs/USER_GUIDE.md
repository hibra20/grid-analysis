# Multi-Source Intelligence Dashboard installieren und starten

Das Multi-Source Intelligence Dashboard ist eine lokale Anwendung für die Auswertung von PowerFactory-Studien. Das Dashboard ist ausschließlich auf dem eigenen Rechner erreichbar, standardmäßig unter `http://127.0.0.1:8765`.

## Erstinstallation auf dem PowerFactory-PC

1. Die ZIP vollständig in einen eigenen Ordner entpacken, zum Beispiel `C:\GridLens`.
2. `scripts\setup.cmd` starten. Fehlende Python- und GUI-Pakete benötigen bei der Standardinstallation Internet. Das Frontend ist bereits gebaut; Node ist für das Release-Paket nicht erforderlich.
3. In PowerFactory ein `ComPython`-Objekt für die externe Datei `powerfactory\start_assessment.py` anlegen.
4. Projekt und Study Case aktivieren und dieses Skript ausführen. Berechnungsnamen und Fälle im Case Manager festlegen.
5. Nach Speicherung des ersten berechneten Falls öffnet sich das Dashboard. Weitere Fälle werden während des Imports ergänzt.

**Ergebnisse später wieder ansehen, ohne PowerFactory:** `scripts\start-dashboard.cmd` doppelklicken. Es wird nichts berechnet; das Dashboard öffnet die vorhandene Ergebnisdatenbank im Browser. Eine andere Datei: `scripts\start-dashboard.cmd -Database D:\Results\outages.sqlite3`. Beenden mit `scripts\stop-dashboard.cmd`.

PowerFactory muss eine unterstützte Python-Version ab 3.12 verwenden. Erstinstallation und vorhandene Backend-Umgebung müssen zu dieser Python-Version passen. Ein Offline-Paket benötigt passende Installationspakete für die konkrete Windows-/Python-Plattform; ein Wheelhouse allein ersetzt keine vorhandene Python-Installation.

## Einstellungen und Daten

Das Setup erstellt `outage-assessment.config.json` mit Datenbankdatei, lokaler Adresse und Port. Echte Ergebnisdaten, Zugangsdaten und vorhandene Benutzerkonfigurationen werden nicht im Release mitgeliefert.

Eine Ergebnisdatenbank kann zugehörige Parquet-Dateien in einem benachbarten `.values`-Verzeichnis besitzen. Für Sicherung und Transport diese Dateien gemeinsam berücksichtigen; bevorzugt die Archivfunktionen der Anwendung verwenden. Vor einem Versionswechsel eigene Daten sichern.

## Bedienung

Die globalen Filter begrenzen Grid, Spannungsebene, Szenario und Zeitfenster. Eigene Diagramme können weitere lokale Einschränkungen besitzen. Unbekannte oder fehlende Ergebnisse sind keine gemessenen Nullwerte. Bei einer technischen Bewertung zählen die tatsächlichen Grenzwerte und die Vergleichsabdeckung.

Diagramme werden über den Griff verschoben, alternativ mit Alt + Pfeil nach oben/unten. Größe und Reihenfolge werden lokal wiederhergestellt. Das Info-Symbol erklärt anspruchsvolle Darstellungen. Die Netzkarte bietet die räumliche Betriebsmittelauswahl.

## Weitere Anwenderinformationen

- [PowerFactory-Ablauf und Datenübergabe](GRIDLENS.md)
- [Technische Bewertung](ASSESSMENT.md)
- [Diagramme und statistische Methodik](CUSTOM_CHARTS.md)
- [Datenbank und Tabellen](DATABASE.md)
- [Speicherung und Archive](STORAGE.md)
- [Redispatch-Daten und Kosten](REDISPATCH.md)
- [Netzkarte einrichten](MAP.md)
- [Installation und Betriebsoptionen](DEPLOYMENT.md)
- [Fehlersuche](DEBUGGING.md)

Die Datei `release-info.json` benennt Version, Quellstand und Prüfstatus. Ein Paket mit `-candidate` im Namen ist ein ungeprüfter lokaler Entwicklungssnapshot und keine freigegebene Auslieferung. Lizenzhinweise stehen in `LICENSE_NOTICES.md` und `THIRD_PARTY_NOTICES.txt`.
