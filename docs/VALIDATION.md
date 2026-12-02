# Datenvalidierung

Die vorhandenen Ladewege prüfen Daten vor der Auswertung. Kritische Datenfehler sperren die Ergebnisansicht;
der Analysenwähler und die Datenbankauswahl bleiben erreichbar. Eine abgewiesene Datenbankauswahl ersetzt die
geöffnete Datenbank nicht. Archive werden weiterhin atomar in eine neue Datei importiert und erst nach erfolgreicher
Prüfung veröffentlicht. Native Imports behalten bereits erfolgreich importierte Fälle und kennzeichnen fehlgeschlagene Fälle.

Bei Warnungen oder Fehlern erscheint der Bericht unmittelbar beim Laden. Er enthält Datei,
Analyse, betroffene Szenarien/Netzmodelle, Feldpfad, erwartete und tatsächliche Struktur, Schweregrad und Korrekturhinweis.
Alle erkannten Befunde werden gesammelt. Gleichartige Fehler vieler Rohdatenzellen werden mit Anzahl und,
bei QDS-Werten, einem Beispiel zusammengefasst. Der JSON-Export enthält den vollständigen angezeigten Bericht.
Bei einer abgewiesenen Auswahl bzw. einem Import bleibt dessen Bericht zusätzlich zur geöffneten Analyse sichtbar.

- **Kritischer Fehler:** fehlende Tabellen/Spalten oder Pflichtmetadaten, ungültige Typen, Einheiten, Zeitstempel,
  Referenzen oder Messwerte, fehlende/veränderte Parquet-Dateien und widersprüchliche Metadaten.
- **Warnung:** explizite Datenlücken (`NULL`), nicht konvergierte/unvollständige Läufe, nicht berechnete native
  Ergebnisse und nicht zugeordnete Ausfallzeilen. Vorhandene gültige Ergebnisse bleiben nutzbar; Lücken sind keine Nullwerte.
- **Betriebsfehler:** Netzwerkfehler, Zeitüberschreitungen, fehlerhafte API-Anfragen und Server-/Speicherzugriffsfehler
  werden getrennt von bestätigten Datenfehlern benannt. Eine gescheiterte Prüfung gilt niemals als bestandene Prüfung.

## Verwendete Schemas

Die Tabellenprüfung verwendet die DDL/Migrationen von `ScenarioStore` in einer separaten In-Memory-Datenbank.
Bestehende unterstützte Layouts werden wie bisher erweitert; inkompatible Dateien werden vor einer Änderung abgewiesen.
Der JSON-Vertrag bleibt `app.analysis.models.RunBundle`. Der Parquet-Vertrag kommt aus derselben
`values.value_schema()`-Funktion wie der Writer. Optionale Metadaten-Snapshots müssen zu SQLite passen.
QDS-Werte werden auf endliche Zahlen, gültige UTC-Zeitpunkte und Serienreferenzen geprüft; die gespeicherte
Prüfsumme muss stimmen. Native Ergebniszellen werden auf Zahlen, Zeitstempel, Spaltenreferenzen und den
tatsächlich verwendeten Zustandskatalog geprüft. Der Bericht bezieht sich auf die gesamte gewählte Analyse,
unabhängig von den UI-Filtern. Eine fehlerfreie Analyse wird nicht wegen einer anderen fehlerhaften Analyse derselben Datei gesperrt.

Prüfungen schreiben keine Reparaturen in die Quelldaten. Dateibezogene Prüfergebnisse werden begrenzt gecacht;
Änderungen an SQLite/WAL oder Parquet-Dateien lösen eine erneute Prüfung aus. Große Analysen können bei der
ersten vollständigen Prüfung länger benötigen; währenddessen zeigt die Anwendung den Prüfstatus an.

## Korrektur von Auslastungsdaten

`loading_percent` muss als numerischer Prozentwert vorliegen, beispielsweise `87.5`, nicht als Text `"87.5 %"`.
Im **bestehenden Backend-Schema** heißt die Auslastungsmessgröße `loading`; ihr Wert steht in `samples[].value`.
Ein zusätzliches Feld `loading_percent` ersetzt die Pflichtfelder nicht. Beispiel eines gültigen Bundles:

```json
{
  "schema_version": 1,
  "run": {
    "id": "run-1", "name": "Szenario 1", "project": "Netzmodell A",
    "study_case": "Fall A", "source": "Import", "status": "completed"
  },
  "elements": [{"id": "line-1", "name": "Leitung 1", "type": "line"}],
  "metrics": [{"id": "loading", "name": "Auslastung", "unit": "%", "upper": 100}],
  "samples": [{
    "timestamp": "2026-01-01T00:00:00Z", "element_id": "line-1",
    "metric_id": "loading", "value": 87.5, "status": "ok"
  }]
}
```

Eine fehlende Messung kann ausdrücklich als `null` geliefert werden und erzeugt eine Warnung. Zahlen als Text,
Boolesche Werte und NaN/Unendlich werden nicht stillschweigend umgewandelt. Importzeitstempel benötigen eine
Zeitzone; intern speichert das Backend UTC-Epoch-Sekunden. Bestehende Zeitfensterparameter der Diagramm-API
behalten ihre bisherige UTC-Normalisierung.

## API

- `GET /api/simulation/validation?analysis=<id>`: Bericht der gewählten bzw. neuesten Analyse, auch bei ungültigen Daten.
- `POST /api/simulation/validation/bundle?filename=results.json`: Bundle gegen den bestehenden Importvertrag prüfen,
  ohne es zu speichern. Bei Fehlern HTTP 422 mit `error_code=DATA_VALIDATION_FAILED` und `details.validation`.
- Ungültige API-Anfragen erhalten HTTP 422 mit `error_code=REQUEST_VALIDATION_FAILED` und sämtlichen Feldfehlern.

Die bestehenden Datenbank- und Archiv-Endpunkte verwenden dasselbe Fehlerformat. Ein Server kann mit einer
inkompatiblen konfigurierten Datei starten, um den Fehlerbericht anzuzeigen; seine Bereitschaftsmeldung kennzeichnet
den Analysezustand dann als `invalid`. Es werden dabei keine gültigen Ergebnisse vorgetäuscht.

## Sichtbarer Prüfstatus

Das Hinzufügen einer Datenbank hat zwei sichtbare Schritte ohne geschätzte Prozentwerte: Zuerst werden Datei
und Berechnungsübersicht geladen (`POST /database/preview`), anschließend werden Datenarchitektur und gespeicherte
Werte validiert (`POST /database/validate`). Beide Schritte lassen die aktive Datenbank unverändert. Erst ein
erfolgreicher Prüfbericht fügt die Datei zur Liste hinzu. Mehrere Dateien bleiben in dieser Liste verfügbar;
„View“ aktiviert die gewählte Datei bzw. Berechnung. Die Liste merkt sich lokal nur Dateipfade, keine Ergebniswerte.
Beim erneuten Öffnen werden die Übersichten aus den Dateien gelesen; vor dem Anzeigen prüft der Server die Datei erneut.
Nach dem Seitenwechsel bestätigt nur der zur angezeigten Datei gehörende Backend-Bericht das Ergebnis.
Ein erfolgreicher Abschluss erscheint kurz mit grünem Haken; der Status neben der Datenbank und in der
Navigation bleibt anschließend erreichbar. Teilweise gültige Daten bleiben gelb, abgewiesene Daten und
Prüffehler rot. Der Status öffnet den Prüfbericht einschließlich Dateiname, Prüfzeitpunkt und JSON-Export.
Die Anzeige bestätigt technische Datenprüfungen, keine fachliche Freigabe und keine Lastflusskonvergenz.
Bei reduzierter Bewegung werden die Statusanimationen deaktiviert.
