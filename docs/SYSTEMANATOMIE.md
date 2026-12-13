# Multi-Source Intelligence Dashboard – interaktive Systemanatomie

Die [lokale Systemzeichnung](PowerFactory_im_Alltag_2027_Verstaendliche_Auswertungen.html) öffnet
das Multi-Source Intelligence Dashboard vom Hauptablauf bis zu seinen fachlichen Teilaufgaben und Datenbeziehungen. Scrollen
vergrößert die Baugruppen und fährt in ihre Unterblöcke hinein. Die Zeichnung bleibt zusammenhängend;
eine Miniatur und der aktuelle Pfad erhalten die Orientierung. Es gibt keine erklärende Textspalte.

## Fachliche Darstellung

Die sichtbaren Blöcke benennen Tätigkeiten und ihre Daten, beispielsweise „Zeitachse prüfen“,
„Referenz und Planung zuordnen“ oder „Gelieferte Energie und Preis multiplizieren“. Dateinamen,
Funktionen und ursprüngliche Tabellenkennungen bleiben als Quellen bzw. Suchbegriffe hinterlegt.
Die Darstellung ist kein Funktionsverzeichnis und kein automatisch abgeleiteter Aufrufgraph.

Der Stand vom **12.12.2026** umfasst 572 Blöcke und 298 explizite Beziehungen in 97 Aufbauschritten.
Der Hauptweg führt von Fallplanung und nativer PowerFactory-Berechnung über Import und Datenhaltung
zur Auswertung und Oberfläche. Seiteneingänge verbinden SVG/Mapping, gelieferte Redispatch-Stunden
und Kriterienprofile mit ihren tatsächlichen Verbrauchern. Datenqualität, Betrieb und Planung sind
als eigene Bereiche erkennbar.

Verbindungen haben eine fachliche Bedeutung und einen Quellenbeleg:

| Typ | Bedeutung |
|---|---|
| Daten, durchgezogen | Messwerte, Aufträge oder Ergebnisse gelangen zum Verbraucher |
| Steuerung, gestrichelt | Ausgewählter oder bedingter Ausführungspfad |
| Einstellung, violett gestrichelt | Kriterien oder Konfiguration beeinflussen eine Aufgabe |
| Zuordnung, gepunktet | Identität oder ein Datenbezug; keine Ausführungsreihenfolge |
| Fehler, rötlich | Ein tatsächlich vorgesehener Fehlerweg und sein Ausgang |

Die Beschriftung nennt, was übertragen wird oder welche Bedingung gilt. Verschachtelung zeigt
Zugehörigkeit. Benachbarte Blöcke werden dadurch nicht automatisch zu einer Prozesskette.
Wenn Unterblöcke noch geschlossen sind, vertritt ihre sichtbare Baugruppe den Verbindungspunkt.
Beim Öffnen erscheinen die konkreten inneren Endpunkte. Getrennte Anschlussstellen halten mehrere
Eingänge und Ausgänge unterscheidbar. Pfeilkreuzungen sind keine zusätzlichen Verknüpfungen.

Wichtige fachliche Wege:

- QDS-Wiederverwendung betrifft den passenden Verlauf; gewählte Zusatzfehler bleiben davon getrennt.
  n-1-only kann einen Planungsfall ohne QDS-Messreihe anlegen. QDS-Werte werden dann nicht erfunden.
- Native Ergebnisse werden erst nach verifizierter Wiederherstellung übergeben. Im Import werden
  Fälle/Batches einzeln bestätigt; Fortschrittsanzeige und tatsächlicher Abschluss sind getrennt.
  Ein Fehler macht bereits bestätigte Ergebnisse nicht ungeschehen.
- Referenz und Planung werden an gleichen Zeiten und Betriebsmitteln verglichen. Fehlt REF, bleibt
  eine bekannte absolute Verletzung bekannt, ihre Ursache jedoch unbekannt. Es entsteht keine Null
  und keine positive Ursachenaussage.
- Ein Kriterienprofil wird bei erlaubtem Schreiben versioniert gespeichert. Bei gesperrtem oder
  fehlgeschlagenem Speichern wird die nur im Browser geltende Anpassung getrennt gezeigt.
- Die Karte verbindet SVG-Objekte über die verbindliche Mapping-CSV mit Betriebsmitteln und exakten
  gespeicherten Werten. Ähnliche Namen und alte DB-Links sind Vorschläge, keine gültige Zuordnung.
- Redispatch-Kosten entstehen aus gelieferter Energie und geliefertem Preis. Bekannte Szenariokosten
  existieren auch ohne REF-Paar; eine vergleichbare Kostendifferenz braucht passende gelieferte Stunden.
  Technische Zulässigkeit und Kosten bleiben getrennt.

Im tieferen Datenvertrag sind die 44 Tabellen und 256 Spalten des eingecheckten SQL-Schemas mit
fachlichen Namen enthalten. Nur deklarierte Fremdschlüssel begründen daraus abgeleitete
Zuordnungspfeile. Eine Tabellendefinition behauptet keine vorhandenen Messdaten. Historische und
optionale Bestände sind markiert. Die Anschlusstabelle `element_terminals` (Layout 25) ist vorhanden, wird vom
PowerFactory-Skript aber nicht gefüllt; produktives n-1-Parquet und weitere Architekturvarianten bleiben
ausdrücklich Planung. Die 24 aktiven Diagrammvorlagen stammen aus dem tatsächlichen Register.

## Bedienung

Scrollen, ↑/↓, Schrittbuttons und Baugruppenauswahl verwenden dieselbe Zustandsfolge. „Überblick“
führt zum geschlossenen Einstieg. „Gesamtbild“ öffnet alle Teile. Dort vergrößert ein Bauteilklick
nur den Ausschnitt, ohne andere Teile wieder einzuklappen. Die Suche findet auch Quellen und
ursprüngliche technische Kennungen; sichtbar bleibt die fachliche Aufgabe.

Ziehen verschiebt die Kamera, Plus/Minus oder Strg+Mausrad verändern den Zoom. ⌖ passt den aktuellen
Aufbauschritt ein. Innerhalb eines fokussierten Graphknotens führt → zum Kind und ← zum Elternblock;
Home/End führen zum Anfang/Gesamtbild. Reduzierte Bewegung schaltet zeitgesteuerte Übergänge ab.
Beim weit herausgezoomten Gesamtbild dienen Bereichsnamen und Miniatur der Orientierung;
kleine Details werden durch Vergrößern lesbar.

„SVG ↓“ exportiert jederzeit das vollständig geöffnete Vektorbild einschließlich Beziehungen,
Quellen und Status, unabhängig vom aktuellen Ausschnitt. Die HTML arbeitet direkt per `file://`,
ohne zusätzliche Pakete, externe Schriftarten, Bibliotheken oder Laufzeit-Datenabrufe.

## Quellen und Aktualisierung

Die verbindlichen Projektquellen sind [GRIDLENS](GRIDLENS.md), [DATABASE](DATABASE.md),
[BACKEND_DATA_CONTRACT](BACKEND_DATA_CONTRACT.md), [ASSESSMENT](ASSESSMENT.md), [MAP](MAP.md),
[REDISPATCH](REDISPATCH.md), [VALIDATION](VALIDATION.md), [STORAGE](STORAGE.md),
[PERFORMANCE_ARCHITECTURE](PERFORMANCE_ARCHITECTURE.md), [DEPLOYMENT](DEPLOYMENT.md),
[Architekturvarianten](GridLens_Datenarchitekturen_mit_Kennwerten.md) und die jeweils referenzierten
Quellstellen. Historische Phasentabellen werden bei Widersprüchen anhand der Detailverträge und
des Codes eingeordnet. Die native Windows-/PowerFactory-Abnahme bleibt laut Projektquellen offen.

Die gepflegte Quelle ist [systemanatomie/model.json](systemanatomie/model.json):

- `roots/children`: fachliche Aufgaben und Daten, stabile IDs, Quellen, Status und Such-Aliase.
- `links`: konkrete Endpunkte, Beschriftung, Beziehungstyp und eigener Quellenbeleg.
- `layout: snake`: ausschließlich Geometrie einer bereits belegten linearen Teilfolge; erzeugt keine Pfeile.

Neu erzeugen:

```sh
python3 docs/build_systemanatomie.py
```

Das Skript prüft vorhandene Quellenpfade, die Abdeckung des SQL-Vertrags und das aktive
Vorlagenregister. Anschließend validiert der lokale Renderer IDs, Typen und Belege und baut die
bestehende HTML neu. Änderungen am SQL-Vertrag oder Vorlagenregister müssen zuerst fachlich ins
Modell übernommen werden. Der Renderer liegt unter `systemanatomie/scripts/`, seine Vorlage unter
`systemanatomie/assets/`. Die HTML benötigt diese Build-Dateien nach der Erzeugung nicht.

Für weitere Projekte gibt es den wiederverwendbaren Skill `$system-anatomy-docs`. Er modelliert
Aufgaben, Eingänge, Ergebnisse, Verzweigungen und Fehlerwege statt automatisch Funktionslisten
zu erzeugen. Das Projekt bleibt von seiner globalen Installation unabhängig.

## Prüfung und Grenzen

Die Neufassung wurde in Chromium direkt als lokale Datei geprüft: alle 97 Zustände vorwärts und
rückwärts einschließlich exakt wiederhergestellter Knoten, Pfeilpfade und Kamera; echtes Mausrad,
alle Baugruppen, Suche über Implementierungsbelege, freier Zoom, direkter Einstieg mit Neuladen,
Tastatur und reduzierte Bewegung. Repräsentative innere Abläufe wurden bei 1440×900, 1024×400,
768×1024, 667×375, 390×844 und 320×568 geprüft. Normales geometrisches Wachstum wurde zusätzlich
am Einstieg beobachtet. Der SVG-Export enthält das vollständige Modell und erhält den aktuellen
Kameraausschnitt. Keine JavaScript- oder Browser-Konsolenfehler. Prüfprotokolle und Screenshots:
`output/playwright/semantic-*`.

Der Skill wurde unabhängig an einem anderen Projekt mit vier Hauptbereichen, 23 Blöcken und
21 Beziehungen angewandt. Die vorhandenen Artefakte und Browserprotokolle dokumentieren Auf-/Rückbau,
Suche, Export, Resize, Tastatur sowie keine externen Laufzeitabrufe. Der Hauptagent prüfte diese
Artefakte und führte die abschließenden Prüfungen aus.

Nicht geprüft: physische Mobilgeräte, Screenreader, Safari/Firefox und reale PowerFactory-Rechnungen.
Bei dichten Querverbindungen bleibt die visuelle Prüfung nötig; die automatische Pfadführung ist
kein Nachweis elektrischer Topologie oder technischer Zulässigkeit. Die Zahlen dieses Abschnitts
beziehen sich auf diese fachliche Neufassung, nicht auf ältere Inventarversionen.
