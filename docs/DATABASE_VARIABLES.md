# Datenbank: alle Tabellen und Variablen

Erzeugt aus [database-graph.html](database-graph.html) mit `scripts/export_variable_docs.py`; dort auch die
Beziehungen als Graph und eine Suche. Beschreibungen in der HTML-Datei ändern und neu erzeugen.

## Begriffe

| Begriff | Bedeutung |
|---|---|
| Analyse | Ein Import eines PowerFactory-Berechnungslaufs mit allen Szenarien und Ergebnissen. |
| Szenario | Ein benannter Fall mit bestimmten geplanten Freischaltungen. |
| Lauf | Eine gespeicherte Berechnung. REF = ohne die geplanten Freischaltungen, OUTAGE = mit ihnen. |
| Betriebsmittel | Leitung, Transformator, Sammelschiene, Last, Erzeuger oder externes Netz. |
| QDS | Quasi-dynamische Simulation: Lastflussrechnung für jeden Zeitpunkt eines Zeitraums. |
| n-1 und (n-1)' | Ausfallrechnung für je ein zusätzliches Betriebsmittel: n-1 ohne die geplante Freischaltung, (n-1)' während der Freischaltung. |
| Asset | Ein Betriebsmittel als dauerhaftes Objekt über mehrere Analysen hinweg, getrennt von seiner Beschreibung in einer einzelnen Analyse. |
| mRID | Master Resource Identifier nach CGMES; in PowerFactory die CIM-RDF-ID eines Objekts. |

## Messgrößen

| Messgröße | Kennung | Einheit | PowerFactory-Variable | Betriebsmittel | Standardmäßig aufgezeichnet | Genutzt von |
|---|---|---|---|---|---|---|
| Auslastung | loading | % | c:loading | Leitungen, Transformatoren | ja | Bewertung, Karte, Matrizen, Custom Charts |
| Spannung | voltage | p.u. | m:u | Sammelschienen | ja | Bewertung, Karte, Custom Charts |
| Wirkleistung P | active_power | MW | m:P:bus1 / m:P:bushv | Zweige, Lasten, Erzeuger, externe Netze | ja (seit 28.11.2026; am echten PowerFactory noch zu prüfen) | Custom Charts, Zeitreihen, Gebietsflüsse, Kraftwerke auf der Karte |
| Blindleistung Q | reactive_power | Mvar | m:Q:bus1 / m:Q:bushv | Zweige, Lasten, Erzeuger, externe Netze | ja (seit 28.11.2026; am echten PowerFactory noch zu prüfen) | Custom Charts, Zeitreihen |
| Strom I | current | kA | m:I:bus1 / m:I:bushv | Zweige, Lasten, Erzeuger, externe Netze | ja (seit 28.11.2026; am echten PowerFactory noch zu prüfen) | Custom Charts, Zeitreihen |
| Scheinleistung S | apparent_power | MVA | m:S:bus1 / m:S:bushv | nach Auswahl | nur wenn im Ergebnisobjekt ausgewählt | Custom Charts, Zeitreihen |

## Stammdaten der Betriebsmittel und Netzgebiete

### `equipment`

Eine Zeile ist ein Betriebsmittel. Name, Klasse und Pfad, einmal für die ganze Datenbank. Läufe und Ergebnisse verweisen mit der kurzen Nummer darauf. Ändern sich Name oder Pfad bei gleicher ID, entsteht eine weitere Zeile.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `key` | integer | Primärschlüssel | Kurze Nummer des Betriebsmittels in dieser Datenbank. |
| `id` | text |  | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |
| `name` | text |  | Name des Objekts. |
| `class_name` | text |  | PowerFactory-Klasse (ElmLne, ElmTr2, ElmTerm, ElmLod, ElmSym, ElmXnet …). |
| `path` | text |  | Objektpfad in PowerFactory. |

### `elements`

Eine Zeile ist ein Betriebsmittel einer Analyse. Stammdaten: Name, Klasse, Pfad in PowerFactory, Netzgebiet, Nennspannung. Die CGMES-mRID ist die CIM-RDF-ID des Objekts, falls vorhanden.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse, zu der die Zeile gehört (assessments.id). |
| `element_id` | text | Primärschlüssel | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |
| `name` | text |  | Name des Objekts in PowerFactory (nicht eindeutig). |
| `class_name` | text |  | PowerFactory-Klasse: ElmLne Leitung, ElmTr2/ElmTr3 Transformator, ElmTerm Sammelschiene/Knoten, ElmLod Last, ElmSym Synchrongenerator, ElmXnet externes Netz. |
| `path` | text |  | Voller Objektpfad im PowerFactory-Projekt. |
| `grid` | text |  | Netzgebiet (ElmNet), abgeleitet aus dem Pfad; Grundlage des Grid-Filters. |
| `nominal_kv` | real |  | Nennspannung in kV; Grundlage des Spannungsebenen-Filters. Leer, wenn PowerFactory keine liefert. |
| `mrid` | text |  | CGMES-mRID: die CIM-RDF-ID des PowerFactory-Objekts (cimRdfId). Leer, wenn das Objekt keine oder mehrere verschiedene hat; nie aus Namen oder Pfad abgeleitet. |

### `assets`

Eine Zeile ist ein Betriebsmittel unabhängig von einer Analyse. Die dauerhafte Identität: dasselbe Betriebsmittel behält diese Kennung über alle Analysen, auch wenn es in PowerFactory umbenannt wird (mit mRID).

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | text | Primärschlüssel | Dauerhafte Kennung des Betriebsmittels (SHA-256, aus der mRID bzw. dem Elementschlüssel der ersten Sichtung). |
| `mrid` | text |  | CGMES-mRID (CIM-RDF-ID), sobald eine bekannt ist; jede kommt nur einmal vor. Leer, wenn keine bekannt ist. |
| `first_assessment_id` | text |  | Analyse, in der das Betriebsmittel zuerst gesehen wurde. |
| `created_at` | text |  | Anlagezeit dieser ersten Analyse (ISO-Text, UTC). |

### `element_assets`

Eine Zeile ist die Zuordnung eines Betriebsmittels einer Analyse zur dauerhaften Identität. Sagt, welches Asset ein Element ist und worauf die Zuordnung beruht. Namen werden nie verwendet. Nur Analysen, die mit Layout 24 oder neuer importiert wurden, haben Zuordnungen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse (assessments.id). |
| `element_id` | text | Primärschlüssel | Elementschlüssel in dieser Analyse (elements.element_id). |
| `asset_id` | text | Verweis | Dauerhaftes Betriebsmittel (assets.id); je Analyse höchstens einmal. |
| `match` | text |  | Beleg: mrid = gleiche mRID wie früher (einzige gesicherte Zuordnung); element = gleicher Projekt- und Objektpfad, nicht durch mRID bestätigt; new = erstmals gesehen; ambiguous = die mRID kommt in dieser Analyse mehrfach vor und wird nicht verwendet. |

### `map_element_links`

Eine Zeile ist eine Zuordnung zwischen Kartenobjekt und Betriebsmittel. Verbindet ein Objekt der Figma-Netzkarte mit einem Betriebsmittel, damit die Karte Werte anzeigen kann.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `map_id` | text | Primärschlüssel | Name der Netzkarte. |
| `figma_id` | text | Primärschlüssel | id des Objekts in der Figma-SVG. |
| `element_id` | text |  | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |

### `branch_ends`

Eine Zeile ist ein Zweig (Leitung oder Transformator). Die Netzgebiete an seinen beiden Enden. Grundlage für die Flüsse zwischen Gebieten. Sammelschienen werden nicht gespeichert.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse, zu der die Zeile gehört (assessments.id). |
| `element_id` | text | Primärschlüssel | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. Hier nur Leitungen und Transformatoren. |
| `from_grid` | text |  | Netzgebiet am ersten Anschluss (bus1 bzw. Oberspannungsseite). |
| `to_grid` | text |  | Netzgebiet am zweiten Anschluss (bus2 bzw. Unterspannungsseite). |

### `element_terminals`

Eine Zeile ist ein aufgezeichneter nativer Anschluss eines Betriebsmittels. Verbindet das Betriebsmittel mit seiner tatsächlichen Sammelschiene (cubicle.cterm). Enthält die Spannung dieser Anschlussseite, nicht nur die Nennspannung des gesamten Betriebsmittels. Kein Nachweis der Schalterstellung. Seit Layout 25. Das PowerFactory-Skript schreibt diese Tabelle nicht; ohne andere Quelle bleibt sie leer.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse des importierten Anschlussmodells (assessments.id). |
| `element_id` | text | Primärschlüssel | Interner Schlüssel des überwachten Betriebsmittels innerhalb dieser Analyse. |
| `terminal` | text | Primärschlüssel | Native Anschlusskennung: bus1/bus2 bzw. bushv/busmv/buslv. |
| `bus_id` | text | Verweis | Stabiler interner Schlüssel der nativen Sammelschiene. Kann außerhalb der Messauswahl liegen; deshalb kein verpflichtender Fremdschlüssel auf elements. |
| `bus_name` | text |  | Gespeicherter nativer Name der angeschlossenen Sammelschiene. |
| `bus_path` | text |  | Gespeicherter nativer Objektpfad der angeschlossenen Sammelschiene. |
| `nominal_kv` | real |  | Nennspannung dieses Anschlusses in kV; NULL bei fehlender nativer Angabe. |

### `variation_stages`

Eine Zeile ist eine datierte Ausbaustufe einer aktiven Netzvariation. Marken der Zeitleiste und Netzstand der Karte. Seit Layout 29.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse, zu der die Ausbaustufe gehört (assessments.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt, ab dem die Ausbaustufe gilt (Epoch-Sekunden). |
| `variation` | text | Primärschlüssel | Name der Netzvariation. |
| `stage` | text | Primärschlüssel | Name der Ausbaustufe. |

### `variation_states`

Eine Zeile ist ein Zeitraum, in dem ein Betriebsmittel wegen einer Netzvariation fehlt oder außer Betrieb ist. Nur Ausnahmen: Betriebsmittel ohne Zeile sind immer da. Die Karte blendet danach ein und aus. Seit Layout 29.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse, für die der Zeitraum gilt (assessments.id). |
| `element_id` | text | Primärschlüssel | Schlüssel wie in elements; das Betriebsmittel muss dort nicht stehen, wenn es nicht überwacht wird. |
| `position` | integer | Primärschlüssel | Laufende Nummer des Zeitraums je Betriebsmittel. |
| `name` | text |  | Name des Betriebsmittels. |
| `class_name` | text |  | PowerFactory-Klasse. |
| `path` | text |  | Objektpfad in PowerFactory. |
| `mrids` | text |  | JSON-Liste aller CIM-RDF-IDs des Objekts; darüber findet die Karte das gezeichnete Objekt. |
| `state` | text |  | not_built (noch nicht gebaut), removed (zurückgebaut) oder out_of_service (außer Betrieb). |
| `start_t` | integer |  | Beginn des Zeitraums (Epoch-Sekunden); NULL ohne Anfang. |
| `end_t` | integer |  | Ende des Zeitraums, selbst nicht mehr enthalten; NULL ohne Ende. |
| `stage` | text |  | Ausbaustufe, die das Betriebsmittel bringt, entfernt oder abschaltet. |

### `area_times`

Eine Zeile ist ein Netzgebiet zu einem Zeitpunkt in einem Lauf. Summe der Wirkleistung von Lasten, Erzeugern und externen Netzen, dazu die Zahl der Reihen ohne gültigen Wert.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `area` | text | Primärschlüssel | Netzgebiet. |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `load` | real |  | Summe der Wirkleistung aller Lasten des Gebiets in MW; leer, wenn keine aufgezeichnet ist. |
| `generation` | real |  | Summe der Wirkleistung der Erzeuger in MW. |
| `external` | real |  | Summe der Wirkleistung der externen Netze in MW. |
| `missing` | integer |  | Anzahl der Reihen, die zu diesem Zeitpunkt keinen gültigen Wert hatten (die Summen sind dann unvollständig). |

### `area_flows`

Eine Zeile ist ein Gebietspaar zu einem Zeitpunkt in einem Lauf. Summierter Wirkleistungsfluss zwischen zwei Netzgebieten, positiv vom ersten zum zweiten.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `from_area` | text | Primärschlüssel | Erstes Gebiet des Paares (alphabetisch kleiner). |
| `to_area` | text | Primärschlüssel | Zweites Gebiet. |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `p` | real |  | Summierter Wirkleistungsfluss der verbindenden Zweige in MW, positiv von from_area nach to_area. |

## QDS-Zeitreihen

### `analysis_elements`

Eine Zeile ist ein Betriebsmittel in einem Lauf. Name, Klasse, Art und Pfad. Die ID wird aus Projekt- und Objektpfad gebildet; Umbenennen in PowerFactory ergibt eine neue ID. Seit Layout 28 eine Sicht auf run_equipment und equipment; in früher begonnenen Dateien eine Tabelle.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `id` | text | Primärschlüssel | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |
| `name` | text |  | Name des Objekts. |
| `className` | text |  | PowerFactory-Klasse (ElmLne, ElmTr2, ElmTerm, ElmLod, ElmSym, ElmXnet …). |
| `type` | text |  | Art im Dashboard: line, transformer, bus, load, generator, external, other. |
| `path` | text |  | Objektpfad in PowerFactory. |

### `analysis_metrics`

Eine Zeile ist eine Messgröße in einem Lauf. Zum Beispiel Auslastung, Spannung oder Wirkleistung, mit Einheit und allgemeinen Grenzen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `id` | text | Primärschlüssel | Messgröße: loading, voltage, active_power, reactive_power, apparent_power, current (siehe Tabelle „Messgrößen“). |
| `name` | text |  | Anzeigename. |
| `unit` | text |  | Einheit, wie PowerFactory sie liefert (%, p.u., MW, Mvar, MVA, kA). |
| `lower` | real |  | Untere Grenze in der Einheit der Messgröße (z. B. Spannungsband in p.u.); leer, wenn es keine gibt. |
| `upper` | real |  | Obere Grenze in der Einheit der Messgröße (z. B. Auslastungsgrenze in %); leer, wenn es keine gibt. |

### `element_limits`

Eine Zeile ist eine Grenze für ein Betriebsmittel und eine Messgröße. Untere und obere Grenze je Betriebsmittel, vor allem das Spannungsband der Sammelschienen. Seit Layout 28 eine Sicht auf run_limits; in früher begonnenen Dateien eine Tabelle.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `element_id` | text | Primärschlüssel | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |
| `metric_id` | text | Primärschlüssel | Messgröße (analysis_metrics.id). |
| `lower` | real |  | Untere Grenze in der Einheit der Messgröße (z. B. Spannungsband in p.u.); leer, wenn es keine gibt. |
| `upper` | real |  | Obere Grenze in der Einheit der Messgröße (z. B. Auslastungsgrenze in %); leer, wenn es keine gibt. |

### `analysis_series`

Eine Zeile ist eine Zeitreihe. Lauf, Messgröße und Betriebsmittel mit einer kurzen Nummer, auf die die Werte verweisen. Seit Layout 28 eine Sicht auf run_series; in früher begonnenen Dateien eine Tabelle.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | integer | Primärschlüssel | Kurze Nummer der Zeitreihe; die Werte verweisen nur auf sie. |
| `run_id` | text | Verweis | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `metric_id` | text | Verweis | Messgröße (analysis_metrics.id). |
| `element_id` | text | Verweis | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |

### `run_keys`

Eine Zeile ist die kurze Nummer eines Laufs. Entsteht und verschwindet mit der Zeile in analysis_runs.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `key` | integer | Primärschlüssel | Kurze Nummer des Laufs in dieser Datenbank. |
| `run_id` | text | Verweis | Lauf (analysis_runs.id). |

### `run_equipment`

Eine Zeile ist ein Betriebsmittel in einem Lauf. Welche Betriebsmittel ein Lauf enthält. Lesbar als analysis_elements.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run` | integer | Primärschlüssel | Lauf (run_keys.key). |
| `equipment` | integer | Primärschlüssel | Betriebsmittel (equipment.key). |
| `type` | text |  | Art im Dashboard: line, transformer, bus, load, generator, external, other. |

### `metric_names`

Eine Zeile ist die kurze Nummer einer Messgröße. Name und Einheit stehen je Lauf in analysis_metrics.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `key` | integer | Primärschlüssel | Kurze Nummer der Messgröße in dieser Datenbank. |
| `id` | text |  | Messgröße, z. B. loading (analysis_metrics.id). |

### `run_limits`

Eine Zeile ist eine Grenze für ein Betriebsmittel und eine Messgröße in einem Lauf. Vor allem das Spannungsband der Sammelschienen. Lesbar als element_limits.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run` | integer | Primärschlüssel | Lauf (run_keys.key). |
| `equipment` | integer | Primärschlüssel | Betriebsmittel (equipment.key). |
| `metric` | integer | Primärschlüssel | Messgröße (metric_names.key). |
| `lower` | real |  | Untere Grenze in der Einheit der Messgröße (z. B. Spannungsband in p.u.); leer, wenn es keine gibt. |
| `upper` | real |  | Obere Grenze in der Einheit der Messgröße (z. B. Auslastungsgrenze in %); leer, wenn es keine gibt. |

### `run_series`

Eine Zeile ist eine Zeitreihe. Lauf, Betriebsmittel und Messgröße einer Zeitreihe als kurze Nummern. Lesbar als analysis_series.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | integer | Primärschlüssel | Kurze Nummer der Zeitreihe; die Werte verweisen nur auf sie. |
| `run` | integer | Verweis | Lauf (run_keys.key). |
| `equipment` | integer | Verweis | Betriebsmittel (equipment.key). |
| `metric` | integer | Verweis | Messgröße (metric_names.key). |

### `analysis_values`

Eine Zeile ist ein Wert einer Zeitreihe zu einem Zeitpunkt. Zeitreihenwerte in SQLite, bei älteren Importen. Neue Importe nutzen Parquet-Dateien. Leerer Wert bedeutet „kein gültiger Wert“, nie 0.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `series_id` | integer | Primärschlüssel | Zeitreihe (analysis_series.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `value` | real |  | Messwert in der Einheit der Messgröße. Leer (NULL) = kein gültiger Wert (z. B. abgeschaltet, nicht konvergiert); niemals als 0 lesen. |

### `run_values`

Eine Zeile ist die Wertedatei eines Laufs. Verweist auf die Parquet-Datei des Laufs mit Zeilenzahl, Größe und Prüfsumme.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `format` | text |  | Dateiformat (parquet). |
| `path` | text |  | Dateiname im Ordner <Datenbank>.values. |
| `rows` | integer |  | Anzahl gespeicherter Werte. |
| `bytes` | integer |  | Dateigröße in Byte. |
| `sha256` | text |  | Prüfsumme der Datei; eine veränderte Datei wird erkannt. |

### `<db>.values/<run>.parquet`

Eine Zeile ist ein Wert einer Zeitreihe zu einem Zeitpunkt (Datei, keine Tabelle). Die eigentlichen QDS-Werte aktueller Importe, eine unveränderliche Datei je Lauf im Ordner „.values“ neben der Datenbank.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `series_id` | integer | Verweis | Zeitreihe (analysis_series.id). |
| `t` | integer |  | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `value` | real |  | Messwert in der Einheit der Messgröße; NULL = kein gültiger Wert. |

## Analyse, Szenarien, Läufe

### `assessments`

Eine Zeile ist eine Analyse. Der Kopf jedes Imports: Projekt, Berechnungsfall, Version, Einstellungen, Status, Zeitraum und Rechenarten. Das Dashboard zeigt eine Analyse auf einmal.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | text | Primärschlüssel | Kennung der Analyse. |
| `native_run_id` | text |  | Kennung des PowerFactory-Laufs. |
| `project` | text |  | PowerFactory-Projekt. |
| `study_case` | text |  | Study Case. |
| `engine_version` | text |  | Version des Skripts. |
| `created_at` | text |  | Importzeit (ISO-Text, UTC). |
| `settings` | text |  | Verwendete Berechnungseinstellungen als JSON (u. a. Grenzwerte des Laufs). |
| `configuration` | text |  | Fallkonfiguration als JSON, mit dem Namen der Berechnung (analysis_name). |
| `mode` | text |  | Laufmodus (calculated). |
| `status` | text |  | importing, complete, evaluating, evaluation_failed, failed oder unknown (älterer Import). |
| `source_system` | text |  | Quelle, im Regelfall PowerFactory. |
| `calculation_types` | text |  | JSON-Liste der Rechenarten: QDS, n-1, (n-1)’. |
| `project_path` | text |  | Pfad des Projekts. |
| `study_case_path` | text |  | Pfad des Study Case. |
| `created_by` | text |  | Benutzer, falls bekannt. |
| `period_start` | integer |  | Beginn des Berechnungszeitraums. Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `period_end` | integer |  | Ende des Berechnungszeitraums. Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `result_schema_version` | integer |  | Version des Ergebnislayouts. |

### `scenarios`

Eine Zeile ist ein Szenario. Name, Projekt, Berechnungsfall, Liste der Freischaltungen und die zugehörige Analyse.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | text | Primärschlüssel | Kennung des Szenarios (<Analyse>-<Fall>), zugleich calculation_jobs.id. |
| `name` | text |  | Name des Szenarios. |
| `project` | text |  | Projekt. |
| `study_case` | text |  | Study Case. |
| `outages` | text |  | JSON-Liste der Kennungen der geplanten Freischaltungen. |
| `created_at` | text |  | Anlagezeit. |
| `analysis_id` | text |  | Analyse, zu der die Zeile gehört (assessments.id). Leer bei Altbeständen. |

### `scenario_runs`

Eine Zeile ist die Verbindung zwischen einem Szenario und einem Lauf. Legt fest, welcher Lauf REF und welcher OUTAGE ist. Der REF-Lauf wird einmal gespeichert und von allen Szenarien genutzt.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `scenario_id` | text | Primärschlüssel | Szenario (scenarios.id). |
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `kind` | text |  | REF = Referenz ohne die geplanten Freischaltungen, OUTAGE = mit ihnen. |

### `analysis_runs`

Eine Zeile ist ein Lauf. Name, Projekt, Berechnungsfall, Quelle und Status. An ihm hängen Betriebsmittel, Messgrößen und Zeitreihen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | text | Primärschlüssel | Kennung des Laufs. |
| `name` | text |  | Name (Reference bzw. Fallname). |
| `project` | text |  | Projekt. |
| `study_case` | text |  | Study Case. |
| `source` | text |  | Herkunft, z. B. „PowerFactory / Multi-Source Intelligence Dashboard“. |
| `status` | text |  | completed, partial, incomplete, not_converged oder failed. |

### `run_times`

Eine Zeile ist ein Zeitpunkt eines Laufs. Beim Import berechnet: höchste Auslastung, Zahl der Überlastungen, niedrigste und höchste Spannung, Zahl der Spannungsverletzungen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `loading_max` | real |  | Höchste Auslastung aller Zweige zu diesem Zeitpunkt in %. |
| `loading_over` | integer |  | Anzahl Zweige über ihrer Grenze des Laufs. |
| `voltage_min` | real |  | Niedrigste Knotenspannung in p.u. |
| `voltage_max` | real |  | Höchste Knotenspannung in p.u. |
| `voltage_outside` | integer |  | Anzahl Knoten außerhalb ihres Spannungsbands. |

### `run_notes`

Eine Zeile ist ein nicht vollständig gerechneter Lauf. Begründung, warum der Lauf nicht abgeschlossen ist, etwa nicht konvergiert oder Zeitpunkte ohne Werte.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `run_id` | text | Primärschlüssel | Lauf, zu dem die Zeile gehört (analysis_runs.id). |
| `status` | text |  | not_converged oder incomplete. |
| `note` | text |  | Begründung im Klartext. |

### `scenario_cells`

Eine Zeile ist ein Szenario. Vorbereitete Bewertung: verdichtete Werte je Betriebsmittel als ein JSON-Dokument, damit die Übersicht nicht alle Rohwerte lesen muss.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `scenario_id` | text | Primärschlüssel | Szenario. |
| `limits` | text |  | Grenzwerte, mit denen die Verdichtung gerechnet wurde. |
| `lodf_stamp` | text |  | Stand der LODF-Werte, auf dem sie beruht. |
| `payload` | text |  | Verdichtete Werte je Betriebsmittel als ein JSON-Dokument (Maxima, Dauer über Grenzen usw.). |

### `scenario_provenance`

Eine Zeile ist ein Szenario. Herkunft: der Stand, mit dem gerechnet wurde (Pfade, Zeitraum, Freischaltungen mit Zeitfenstern, Einstellungen), als JSON.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `scenario_id` | text | Primärschlüssel | Szenario. |
| `payload` | text |  | JSON: Projekt- und Study-Case-Pfad, Zeitraum, Freischaltungen mit Zeitfenstern und Einstellungen, mit denen gerechnet wurde. |

## Originalergebnisse aus PowerFactory (QDS und n-1)

### `assessment_results`

Eine Zeile ist ein aufbewahrtes PowerFactory-Ergebnis. Ein Ergebnisobjekt eines Falls: QDS, n-1 oder (n-1)', mit Status, Begründung und Zusatzangaben.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | text | Primärschlüssel | Kennung des Ergebnisses. |
| `assessment_id` | text | Verweis | Analyse, zu der die Zeile gehört (assessments.id). |
| `case_id` | text |  | Fall (C1, C2 …) oder REF. |
| `kind` | text |  | QDS, n-1 oder (n-1)’. |
| `native_name` | text |  | Name des ElmRes-Objekts in PowerFactory. |
| `native_path` | text |  | Pfad des Ergebnisobjekts. |
| `status` | text |  | completed oder unvollständig/fehlgeschlagen. |
| `reason` | text |  | Begründung bei Problemen. |
| `metadata` | text |  | JSON: Herkunft, Zeitkodierung, Zeilen- und Spaltenzahl, nicht konvergierte Zeitpunkte. |
| `analysis_run_id` | text |  | Bei QDS: der zugehörige Lauf in analysis_runs; sonst leer. |

### `cases`

Eine Zeile ist ein Planungsfall einer Analyse. Name, Definition, Status und bei Problemen die Begründung.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse, zu der die Zeile gehört (assessments.id). |
| `case_id` | text | Primärschlüssel | Fallkennung (C1, C2 …). |
| `name` | text |  | Name des Planungsfalls. |
| `status` | text |  | Planungsstatus, z. B. READY. |
| `reason` | text |  | Begründung, wenn der Fall nicht rechenbar ist. |
| `definition` | text |  | JSON: Freischaltungen, Zeitfenster, Fingerprint der Berechnung. |

### `evaluations`

Eine Zeile ist die Originalbewertung eines Falls. Urteile und Statistiken, wie sie die Quelle selbst ermittelt hat, getrennt von der Bewertung des Dashboards.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `assessment_id` | text | Primärschlüssel | Analyse, zu der die Zeile gehört (assessments.id). |
| `case_id` | text | Primärschlüssel | Fall. |
| `payload` | text |  | JSON der Bewertung der Quelle. Der heutige Ablauf schreibt nur „not_evaluated“. |

### `result_columns`

Eine Zeile ist eine Spalte eines Ergebnisses. Welches Betriebsmittel und welche Variable aufgezeichnet wurde, mit Messgröße und Einheit. Seit Layout 28 eine Sicht auf result_equipment, equipment und quantities; in früher begonnenen Dateien eine Tabelle.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `column_id` | integer | Primärschlüssel | Spaltennummer im Ergebnis. |
| `element_id` | text |  | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |
| `name` | text |  | Name des Betriebsmittels. |
| `path` | text |  | Objektpfad. |
| `class_name` | text |  | PowerFactory-Klasse. |
| `variable` | text |  | Originalvariable in PowerFactory, z. B. c:loading, m:u, m:P:bus1. |
| `metric` | text |  | Messgröße im Dashboard (siehe Tabelle „Messgrößen“). |
| `unit` | text |  | Einheit laut PowerFactory. |

### `result_keys`

Eine Zeile ist die kurze Nummer eines Ergebnisses. Entsteht und verschwindet mit der Zeile in assessment_results.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `key` | integer | Primärschlüssel | Kurze Nummer des Ergebnisses in dieser Datenbank. |
| `result_id` | text | Verweis | PowerFactory-Ergebnis (assessment_results.id). |

### `result_equipment`

Eine Zeile ist eine Spalte eines Ergebnisses. Betriebsmittel und Größe jeder Spalte als kurze Nummern. Lesbar als result_columns. Der Index result_columns_element findet die Spalten eines Betriebsmittels.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result` | integer | Primärschlüssel | Ergebnis (result_keys.key). |
| `column_id` | integer | Primärschlüssel | Spaltennummer im Ergebnis. |
| `equipment` | integer | Verweis | Betriebsmittel (equipment.key). |
| `quantity` | integer | Verweis | Größe (quantities.key). |

### `quantities`

Eine Zeile ist eine aufgezeichnete Größe. Welche PowerFactory-Variable welche Messgröße in welcher Einheit liefert; einmal für die ganze Datenbank.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `key` | integer | Primärschlüssel | Kurze Nummer der Größe in dieser Datenbank. |
| `variable` | text |  | Originalvariable in PowerFactory, z. B. c:loading, m:u, m:P:bus1. |
| `metric` | text |  | Messgröße im Dashboard (siehe Tabelle „Messgrößen“). |
| `unit` | text |  | Einheit laut PowerFactory. |

### `contingencies`

Eine Zeile ist ein Ausfall einer n-1-Rechnung. Name, Pfad und die dabei abgeschalteten Betriebsmittel.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `id` | text | Primärschlüssel | Kennung des Ausfalls. |
| `name` | text |  | Name des Ausfalls. |
| `path` | text |  | Objektpfad des ComOutage. |
| `equipment` | text |  | JSON/Text der dabei abgeschalteten Betriebsmittel. |

### `result_times`

Eine Zeile ist ein Studienzeitpunkt eines Ergebnisses. Die Zeitpunkte, für die das Ergebnis gerechnet wurde (Sekunden, UTC).

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |

## n-1: Zellen und Zusammenfassungen

### `n1_times`

Eine Zeile ist ein Studienzeitpunkt eines n-1-Ergebnisses je Messgröße. Niedrigster und höchster Wert über alle Betriebsmittel und Ausfälle, der Umfang der Verletzungen und die Konvergenz. Grundlage des Verlaufs über die Studienzeit und der Auswertung nach Tageszeit, Wochentag und Monat.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `metric` | text | Primärschlüssel | Messgröße (loading oder voltage). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `low` | real |  | Niedrigster aufgezeichneter Wert; leer, wenn keiner aufgezeichnet ist. |
| `low_column` | integer |  | Spalte dazu (result_columns.column_id). |
| `low_contingency` | text |  | Ausfall dazu (contingencies.id). |
| `high` | real |  | Höchster aufgezeichneter Wert; leer, wenn keiner aufgezeichnet ist. |
| `high_column` | integer |  | Spalte dazu (result_columns.column_id). |
| `high_contingency` | text |  | Ausfall dazu (contingencies.id). |
| `violations` | integer |  | Anzahl Kombinationen aus Ausfall und Betriebsmittel außerhalb einer Grenze. |
| `elements` | integer |  | Anzahl Betriebsmittel außerhalb einer Grenze. |
| `contingencies` | integer |  | Anzahl Ausfälle, die eine Verletzung auslösen. |
| `calculated` | integer |  | Anzahl gerechneter Ausfälle. |
| `not_converged` | integer |  | Anzahl davon ohne Lastflusslösung. |

### `n1_pairs`

Eine Zeile ist ein Paar aus Ausfall und überlastetem Zweig. Höchste Auslastung nach dem Ausfall, ihr Zeitpunkt und die Zahl der Zeitpunkte über der Grenze. Grundlage der n-1-Ansicht.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `contingency_id` | text | Primärschlüssel | Ausfall (contingencies.id). |
| `column_id` | integer | Primärschlüssel | Nummer der Spalte im Ergebnis (result_columns.column_id). Hier ein überlasteter Zweig. |
| `post` | real |  | Höchste Auslastung nach diesem Ausfall in %. |
| `t` | integer |  | Zeitpunkt dieses Höchstwerts. Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `over_n` | integer |  | Anzahl der Studienzeitpunkte über der Grenze. |
| `upper` | real |  | Verwendete Grenze in %. |

### `n1_columns`

Eine Zeile ist eine überwachte Spalte über die ganze n-1-Rechnung. Niedrigster und höchster Wert mit Zeitpunkt und auslösendem Ausfall, Grenzen, Schwere und Anzahl der Verletzungen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `column_id` | integer | Primärschlüssel | Nummer der Spalte im Ergebnis (result_columns.column_id). |
| `metric` | text |  | Messgröße. |
| `low` | real |  | Niedrigster Wert über alle Ausfälle und Zeiten. |
| `low_t` | integer |  | Zeitpunkt dazu. |
| `low_contingency` | text |  | Auslösender Ausfall dazu. |
| `high` | real |  | Höchster Wert über alle Ausfälle und Zeiten. |
| `high_t` | integer |  | Zeitpunkt dazu. |
| `high_contingency` | text |  | Auslösender Ausfall dazu. |
| `lower` | real |  | Untere Grenze in der Einheit der Messgröße (z. B. Spannungsband in p.u.); leer, wenn es keine gibt. |
| `upper` | real |  | Obere Grenze in der Einheit der Messgröße (z. B. Auslastungsgrenze in %); leer, wenn es keine gibt. |
| `severity` | real |  | Abstand des schlechtesten Werts zur Grenze (negativ: innerhalb); dient der Rangfolge. |
| `violation_times` | integer |  | Anzahl Zeitpunkte mit mindestens einer Verletzung. |
| `violations` | integer |  | Anzahl verletzender Kombinationen aus Ausfall und Zeitpunkt. |

### `sweep_values`

Eine Zeile ist die Zellendatei eines n-1-Ergebnisses. Verweist auf die Parquet-Datei mit allen Zellen des Ergebnisses. Ohne Eintrag liegen die Zellen eines älteren Imports in result_values.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `format` | text |  | Dateiformat (parquet). |
| `path` | text |  | Dateiname im Ordner <Datenbank>.values. |
| `rows` | integer |  | Anzahl gespeicherter Zeilen. |
| `bytes` | integer |  | Dateigröße in Byte. |
| `sha256` | text |  | Prüfsumme der Datei; eine veränderte Datei wird erkannt. |

### `<db>.values/<n-1 result>.parquet`

Eine Zeile ist eine n-1-Zelle oder die Auskunft, dass ein Ausfall gerechnet wurde (Datei, keine Tabelle). Eine unveränderliche Datei je n-1-Ergebnis. Eine Zelle, die hier fehlt, obwohl ihr Ausfall konvergiert ist und ihre Spalte aufgezeichnet wurde, liegt innerhalb der Aufzeichnungsgrenzen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `column_id` | integer | Verweis | Nummer der Spalte im Ergebnis (result_columns.column_id); -1 in den Zeilen, die nur sagen, dass der Ausfall zu diesem Zeitpunkt gerechnet wurde. |
| `contingency_id` | text | Verweis | Ausfall (contingencies.id); leer in einer Zeile, die sagt, dass die Spalte zu diesem Zeitpunkt nicht aufgezeichnet wurde. |
| `t` | integer |  | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `value` | real |  | Wert nach dem Ausfall in der Einheit der Spalte; leer, wenn keiner vorliegt. |
| `code` | integer |  | PowerFactory-Rückgabecode beim Lesen (0 = ohne Fehler); leer, wenn unbekannt. |
| `state` | text |  | value, not_converged, missing_column, read_error oder invalid. |

### `unresolved_rows`

Eine Zeile ist eine Ergebniszeile ohne lesbare Kennung. Zeilen, deren Ausfall nicht zugeordnet werden konnte, mit Diagnose. Sie gelten nie als in Ordnung.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `row_index` | integer | Primärschlüssel | Zeilennummer im Ergebnisobjekt. |
| `diagnostic` | text |  | Warum die Zeile keinem Ausfall zugeordnet werden konnte. |
| `cells` | text |  | Die gelesenen Zellen als JSON (Beleg, nie als in Ordnung gewertet). |

### `result_values`

Eine Zeile ist eine n-1-Zelle: Zeitpunkt, Ausfall und Spalte. Eine n-1-Zelle eines Ergebnisses, das vor Layout 27 importiert wurde; neuere stehen in der Parquet-Datei aus sweep_values. Für QDS-Ergebnisse stehen hier weiterhin die einzelnen Lücken.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `contingency_id` | text | Primärschlüssel | Ausfall (contingencies.id). |
| `column_id` | integer | Primärschlüssel | Nummer der Spalte im Ergebnis (result_columns.column_id). |
| `value` | real |  | Wert nach dem Ausfall in der Einheit der Spalte; leer, wenn keiner vorliegt. |
| `code` | integer |  | PowerFactory-Rückgabecode beim Lesen (0 = ohne Fehler, 3 = nicht aufgezeichnet). |
| `state` | text |  | value, not_recorded, invalid, read_error, invalid_or_missing oder de_energised. |

### `n1_hourly`

Eine Zeile ist eine Spalte zu einem Zeitpunkt. Niedrigster und höchster Wert über alle Ausfälle mit dem Auslöser. Seit Layout 27 durch n1_times ersetzt. Nur für Ergebnisse, die vor Layout 27 importiert wurden.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `column_id` | integer | Primärschlüssel | Nummer der Spalte im Ergebnis (result_columns.column_id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `low` | real |  | Niedrigster Wert über alle Ausfälle. |
| `low_contingency` | text |  | Ausfall dazu. |
| `high` | real |  | Höchster Wert über alle Ausfälle. |
| `high_contingency` | text |  | Ausfall dazu. |
| `violations` | integer |  | Anzahl Ausfälle, die die Grenze verletzen. |

### `result_pairs`

Eine Zeile ist ein Ausfall zu einem Zeitpunkt. Hält fest, dass die Zeile im Ergebnis vorhanden war. So lässt sich „Zeile fehlt“ von „Wert fehlt“ unterscheiden. Nur für Ergebnisse, die vor Layout 27 importiert wurden.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `contingency_id` | text | Primärschlüssel | Ausfall (contingencies.id). |

### `result_time_columns`

Eine Zeile ist eine Spalte zu einem Zeitpunkt. Hält fest, dass die Spalte zu diesem Zeitpunkt vorhanden war. Nur für Ergebnisse, die vor Layout 27 importiert wurden.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `result_id` | text | Primärschlüssel | PowerFactory-Ergebnis (assessment_results.id). |
| `t` | integer | Primärschlüssel | Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `column_id` | integer | Primärschlüssel | Nummer der Spalte im Ergebnis (result_columns.column_id). |

## Redispatch-Lieferungen

### `redispatch_imports`

Eine Zeile ist eine importierte Redispatch-Lieferung. Quelle, Mengenart (angefordert, geplant, geliefert), Zeitpunkt des Imports und Zeilenzahl. Die neueste Lieferung wird angezeigt.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | text | Primärschlüssel | Kennung der Lieferung. |
| `analysis_id` | text | Verweis | Analyse, zu der die Zeile gehört (assessments.id). |
| `source` | text |  | Name der Quelle bzw. Datei. |
| `quantity_kind` | text |  | requested (angefordert), planned (geplant) oder delivered (geliefert). |
| `created_at` | text |  | Importzeit. |
| `contract_version` | integer |  | Version des Lieferformats (1). |
| `rows` | integer |  | Anzahl Datenzeilen. |

### `redispatch_hours`

Eine Zeile ist ein Kraftwerk in einer Stunde eines Szenarios. Gelieferte Energie in MWh, Preis in EUR je MWh und daraus die Kosten, mit Vorzeichen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `import_id` | text | Primärschlüssel | Lieferung. |
| `scenario_id` | text | Primärschlüssel | Szenario. |
| `element_id` | text | Primärschlüssel | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. Hier ein Kraftwerk. |
| `start_t` | integer | Primärschlüssel | Beginn der Stunde. Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `end_t` | integer |  | Ende der Stunde (start_t + 3600). |
| `energy_mwh` | text |  | Redispatch-Energie in MWh mit Vorzeichen (positiv Hochfahren, negativ Abregeln), als Dezimaltext ohne Rundungsfehler. |
| `price_eur_per_mwh` | text |  | Preis in EUR je MWh (Dezimaltext). |
| `cost_eur` | text |  | Kosten = Energie × Preis in EUR, mit Vorzeichen (Dezimaltext). |

### `redispatch_reference_hours`

Eine Zeile ist ein Kraftwerk in einer Stunde eines REF-Laufs. Dasselbe für die Referenz, damit sich Mehrkosten gegenüber REF berechnen lassen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `import_id` | text | Primärschlüssel | Lieferung. |
| `run_id` | text | Primärschlüssel | REF-Lauf. |
| `element_id` | text | Primärschlüssel | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |
| `start_t` | integer | Primärschlüssel | Beginn der Stunde. Zeitpunkt in Sekunden seit 1970 (Epoch), immer UTC. |
| `end_t` | integer |  | Ende der Stunde. |
| `energy_mwh` | text |  | Referenz-Energie in MWh (Dezimaltext). |
| `price_eur_per_mwh` | text |  | Preis in EUR je MWh. |
| `cost_eur` | text |  | Referenzkosten in EUR. |

## Betrieb (Zustand des PowerFactory-Skripts)

### `calculation_jobs`

Eine Zeile ist ein Berechnungsauftrag. Art, Inhalt, Status, Zeiten und Meldung. Jedes Szenario gehört zu einem Auftrag.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | text | Primärschlüssel | Auftragskennung (= Szenariokennung). |
| `kind` | text |  | Art des Auftrags (gridlens). |
| `payload` | text |  | Auftragsinhalt als JSON. |
| `status` | text |  | z. B. completed oder failed. |
| `created_at` | text |  | Angelegt. |
| `started_at` | text |  | Begonnen. |
| `finished_at` | text |  | Beendet. |
| `message` | text |  | Meldung, z. B. Fehlertext. |

### `calculation_progress`

Eine Zeile ist der aktuelle Fortschritt (nur eine Zeile). Was das Skript gerade tut; das Dashboard zeigt daraus den Fortschrittsbalken.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | integer | Primärschlüssel | Immer 1 (eine Zeile). |
| `state` | text |  | Zustand des Skripts. |
| `step` | text |  | Aktueller Schritt. |
| `detail` | text |  | Zusatztext. |
| `current` | integer |  | Erledigte Teilschritte. |
| `total` | integer |  | Teilschritte insgesamt. |
| `started_at` | text |  | Beginn. |
| `updated_at` | text |  | Letzte Meldung. |

### `study_catalog`

Eine Zeile ist der Katalog des letzten Imports (nur eine Zeile). Projekt, Zeitraum und geplante Freischaltungen. Dient nur als Ersatz, wenn ein Szenario keine eigene Herkunft hat.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `id` | integer | Primärschlüssel | Immer 1 (eine Zeile). |
| `payload` | text |  | Katalog des letzten Imports als JSON: Projekt, Zeitraum, geplante Freischaltungen. |
| `updated_at` | text |  | Stand. |

### `lodf`

Eine Zeile ist ein Betriebsmittel zu einer Freischaltung. LODF: Anteil des Leistungsflusses, der bei einem Ausfall auf ein anderes Betriebsmittel übergeht. Der heutige Ablauf füllt diese Tabelle nicht.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `outage_key` | text | Primärschlüssel | Schlüssel der Freischaltung. |
| `element_id` | text | Primärschlüssel | Interner Schlüssel des Betriebsmittels: SHA-256 aus Projektpfad und Objektpfad. In allen Läufen desselben Projekts gleich; Umbenennen oder Verschieben in PowerFactory ergibt einen neuen Schlüssel. |
| `lodf` | real |  | Line Outage Distribution Factor (ohne Einheit): Anteil des Flusses des ausgefallenen Betriebsmittels, der auf dieses übergeht. |
| `p_pre` | real |  | Wirkleistung vor dem Ausfall in MW. |
| `p_post` | real |  | Wirkleistung nach dem Ausfall in MW. |
| `computed_at` | text |  | Berechnungszeit. |

### `lodf_undefined`

Eine Zeile ist eine Freischaltung ohne berechenbaren LODF. Begründung, warum kein Wert bestimmt werden kann.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `outage_key` | text | Primärschlüssel | Schlüssel der Freischaltung. |
| `reason` | text |  | Warum kein LODF bestimmbar ist. |
| `computed_at` | text |  | Zeit. |

### `schema_migrations`

Eine Zeile ist eine Schemaversion. Technische Versionsnummer des Ergebnisschemas.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `version` | integer | Primärschlüssel | Version des Ergebnisschemas. |

## API- und Cache-Puffer (nicht persistent)

### `HTTP numeric buffers (RAM)`

Eine Zeile ist ein Feld des optionalen numerischen Übertragungsformats (HTTP/RAM, keine persistierte Tabelle). Kartenblöcke und native Zeitreihen verwenden versionierte, ausgerichtete Spaltenpuffer. Layout 24 bleibt bestehen. Statische Metadaten werden bei bekannter Layout-Kennung nicht erneut übertragen.

| Spalte | Typ | Schlüssel | Bedeutung |
|---|---|---|---|
| `layout` | string | Verweis | Kurzlebige Kennung der konkreten Reihenfolge von Elementen, Messgrößen und Grenzwerten. Kein Asset-Schlüssel. |
| `scenario_id` | string | Verweis | Szenario dieses Ergebnisblocks. Nie zwischen Analysen oder Berechnungsläufen wiederverwenden. |
| `run_id` | string | Verweis | QDS-Berechnungslauf; statische Zuordnung bleibt getrennt von den dynamischen Werten. |
| `t` | int64 |  | Studienzeitpunkte als Epoch-Sekunden UTC. Keine Interpolation oder automatische Verschiebung auf Nachbarstunden. |
| `v` | float64 |  | Native Ergebniswerte, zeitpunktweise in der Reihenfolge des Mappings. Keine Rundung; Null ist nicht NULL. |
| `validity` | uint8 |  | Separater Byte-Puffer: 0 bedeutet NULL, 1 bedeutet vorhandene Zahlenbits. Auch bei nativer Null bleibt die Gültigkeit eindeutig. |
| `q` | uint8 |  | Index in quality, versioniert durch quality_version: Zahl, ungültig/fehlend, Reihe nicht aufgezeichnet oder Studienzeitpunkt fehlt. |
| `planned` | uint8 |  | Geplante Freischaltung am Studienzeitpunkt, zugeordnet über eindeutige lokale PowerFactory-Pfade. Kein Nachweis eines tatsächlichen elektrischen Zustands. |
| `m` | int32 |  | Statischer Messgrößenindex je Kartenelement; aktuelle automatische Auswahl: loading, voltage, active_power. |
| `lo` | float64 |  | Statische untere native Grenze je Kartenelement; NULL bedeutet keine gespeicherte Grenze. |
| `up` | float64 |  | Statische obere native Grenze je Kartenelement; NULL bedeutet keine gespeicherte Grenze. |
| `terminal_side` | string/null |  | Historische Ergebnisreihen ohne explizite Anschlussdimension melden unbekannt; keine Ableitung einer bestätigten Seite aus Namen. |
| `code` | int64 |  | Nur native Zeitreihen: unveränderter, vorzeichenbehafteter PowerFactory-Rückgabecode; NULL bleibt NULL. |
| `state` | int32 |  | Nur native Zeitreihen: Index in das mitgelieferte Wörterbuch der ursprünglichen Zellzustände. |
| `row_present` | uint8 |  | Nur n-1-Zeitreihen: native Kontingenzzeile vorhanden, unabhängig von Spaltenpräsenz und Zellwert. |
| `column_present` | uint8 |  | Nur n-1-Zeitreihen: native Spalte zu diesem Zeitpunkt vorhanden. Impliziter Code 3 setzt Zeile UND Spalte voraus. |
