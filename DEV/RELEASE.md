# Automatisierte Release-Erstellung über Visual Studio Code

Implementiere einen automatisierten Release- und Paketierungsprozess, der direkt aus Visual Studio Code über ein Skript gestartet werden kann.

## 1. Zielsetzung

Aus dem aktuellen Entwicklungsstand soll jederzeit automatisiert eine bereinigte, versionierte und direkt verwendbare Release-ZIP erzeugt werden können.

Das vollständige Entwicklungsrepository bleibt erhalten. Die Release-ZIP enthält ausschließlich die für den Anwender erforderlichen Dateien.

## 2. Automatisierter Ablauf

Das Release-Skript soll folgende Schritte eigenständig durchführen:

- Aktuelle Produktversion ermitteln.
- Konsistenz der Versionsangaben überprüfen.
- Erforderliche Qualitätsprüfungen und Tests durchführen.
- Produktive Dateien zusammenstellen.
- Gegebenenfalls erforderliche Produktionsbuilds erstellen.
- Vollständigkeit des Release-Pakets überprüfen.
- Versionierte ZIP-Datei erzeugen.
- SHA-256-Prüfsumme erstellen.
- Release-Manifest mit Dateiinventar und Versionsinformationen erzeugen.
- Zusammenfassung des Ergebnisses ausgeben.

Bei Fehlern darf kein fehlerhaftes Release veröffentlicht werden.

## 3. Inhalt des Release-Pakets

Verwende eine Positivliste der erforderlichen Produktdateien.

**Enthalten sein müssen:**

- Sämtliche produktiv benötigten Dateien
- Erforderliche Laufzeitabhängigkeiten
- Installations- und Startskripte
- Konfigurationsvorlagen
- Erforderliche Templates
- Anwenderdokumentation
- Lizenzinformationen
- Versionsinformationen
- Release Notes

**Nicht enthalten sein dürfen:**

- Interne TODO-Listen
- Entwicklungsprompts
- Entwicklungsdokumentationen
- Tests und Testdaten
- Benchmark-Rohdaten
- Temporäre Dateien
- Entwicklungsumgebungen
- Nicht benötigte Beispieldaten
- Git-interne Dateien
- Zugangsdaten und lokale Benutzerkonfigurationen
- Alte Release-Pakete

## 4. Integration in Visual Studio Code

Ergänze ausführbare VS-Code-Tasks für folgende Aktionen:

- **Release: Validate** – Produktstand und Release-Inhalt überprüfen.
- **Release: Build ZIP** – vollständiges Release-Paket lokal erzeugen.
- **Release: Publish to GitHub** – erzeugtes Paket als GitHub Release Asset veröffentlichen.
- **Release: Build & Publish** – vollständigen Release-Prozess ausführen.

Die Aktionen sollen über „Tasks: Run Task“ in Visual Studio Code verfügbar sein.

Eine lokale Release-Erstellung muss jederzeit ohne Veröffentlichung auf GitHub möglich sein.

## 5. Versionierung und Ablage

Verwende eine konsistente Benennung der erzeugten Dateien:

- Produktname-vX.Y.Z.zip
- Produktname-vX.Y.Z.sha256
- Produktname-vX.Y.Z.manifest.json

Lege die erzeugten Dateien zentral in einem Release-Verzeichnis ab.

Bereits veröffentlichte Releases dürfen nicht unbeabsichtigt überschrieben werden.

## 6. GitHub Releases

Bei einer ausdrücklich gestarteten Veröffentlichung soll das Skript:

- Den passenden Versions-Tag erstellen beziehungsweise überprüfen.
- Ein GitHub Release mit Versionsinformationen und Release Notes erzeugen.
- Die bereinigte Produkt-ZIP hochladen.
- Prüfsumme und Release-Manifest hinzufügen.

Die Veröffentlichung darf nur aus einem eindeutig identifizierbaren, eingecheckten Entwicklungsstand erfolgen.

Die Anmeldung erfolgt über die vorhandene GitHub-Authentifizierung. Zugangsdaten dürfen nicht im Repository gespeichert werden.

## 7. Produktspezifische Anforderungen

GridLens umfasst die PowerFactory-Integration und das Dashboard als ein gemeinsames Produkt.
Der Release-Prozess paketiert beide Teile zusammen und berücksichtigt ihre unterschiedlichen Laufzeit-,
Installations- und Paketierungsanforderungen.

Nutze vorhandene Release- und Paketierungsmechanismen weiter. Entwickle keine redundanten parallelen Lösungen.

## 8. Qualitätsanforderungen

Der gesamte Prozess muss reproduzierbar, nachvollziehbar und wiederholt ausführbar sein.

Überprüfe das tatsächlich erzeugte Release-Paket unabhängig vom Entwicklungsrepository auf Vollständigkeit und Funktionsfähigkeit.

Dokumentiere die Bedienung der VS-Code-Tasks sowie die enthaltenen und ausgeschlossenen Dateien.

**Ziel:** Mit einer einzigen Aktion in Visual Studio Code soll jederzeit ein sauberes, geprüftes und installierbares Produkt-Release erzeugt und bei Bedarf auf GitHub veröffentlicht werden können.