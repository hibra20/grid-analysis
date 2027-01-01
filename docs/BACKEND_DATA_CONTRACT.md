# Backend Data Contract

**Dokumentationsversion 1.0.0.** Integrationsvertrag für externe Entwickler, die Ergebnisse anderer Werkzeuge in der bestehenden Anwendung visualisieren möchten. Maßgeblich sind die versionierten Dateien [versions.json](data-contract/versions.json), [schema.sql](data-contract/schema.sql) und [run-bundle.schema.json](data-contract/run-bundle.schema.json). Das vollständige Spaltenverzeichnis folgt unten und wird direkt aus dem Backend generiert.

Die Anwendung liest gespeicherte Berechnungsergebnisse. Sie führt keine Netzberechnung durch. Eine SVG-Karte enthält keine Messwerte und ersetzt weder Betriebsmittelstammdaten noch Szenarien. Ein lesbares SQLite-Format allein genügt nicht: Kennungen, Zuordnungen, Einheiten, Zeiten und Zustände müssen zusammenpassen.

## 1. Unterstützte Integrationswege

| Weg | Tatsächlich vorhanden | Verwendung |
|---|---|---|
| Source-neutraler QDS-JSON-Vertrag `RunBundle` | Python-Modell `app.analysis.models.RunBundle`; Import durch `AnalysisRepository.import_bundle`; HTTP-Prüfung `/validation/bundle` | Einzelne berechnete Läufe mit Betriebsmitteln, Messgrößen und Zeitreihen. Allein noch kein vollständiger Szenario-/N-1-Import. |
| SQLite-Datenbank | Auswahl im Dashboard über `POST /api/simulation/database` | Vollständige Analyse mit Szenarien, REF/OUTAGE-Verknüpfung und optionalen nativen Kontingenzergebnissen. Die Datei muss bereits existieren. |
| Vollständiges Parquet-Archiv | Bestehender Export und atomarer Restore über `/archives/export` und `/archives/import` | Austausch eines bereits vollständigen, kompatiblen Analysepakets. Das Archiv enthält ein Manifest und alle referenzierten Dateien. |
| Redispatch-CSV | `/redispatch/import` sowie Streaming-Route `/redispatch/import-csv` | Explizite UTC-Stundenmengen und Preise, getrennt vom Lastfluss. |
| PowerFactory | `powerfactory/start_assessment.py`, native Import-Bridge | Bestehender nativer Berechnungs- und Importweg; kein universeller Adapter für fremde Python-Objekte. |

**Kein vorhandener universeller N-1-JSON-Upload:** `/validation/bundle` prüft QDS-RunBundle-JSON und speichert nichts. Die Beispiel-Datei `n1-rows.json` ist ein dokumentierter Satz SQL-Zeilen für den beigefügten Adapter, kein angeblich vorhandenes HTTP-Importformat. Ein zusätzlicher universeller N-1-Upload wäre eine vorgeschlagene API-Erweiterung und ist nicht Bestandteil dieses Vertrags.

## 2. Mindestdaten und Kennungen

Für ein `RunBundle` sind `run`, eine nichtleere `elements`-Liste, eine nichtleere `metrics`-Liste und `samples` erforderlich. `schema_version` ist 1. Für tatsächlich nutzbare Ergebnisse ist mindestens ein Sample erforderlich.

- `run`: `id`, `name`, `project`, `study_case`, `source`; optional `status` = `completed`, `partial` oder `failed` (Standard `completed`).
- `elements[]`: `id`, `name`, `type`; optional `className`, `path`. Anzeigenamen ersetzen keine stabilen IDs. IDs müssen über REF, OUTAGE und Kontingenzergebnisse identisch bleiben. Die native Bridge verwendet Hashes; externe stabile Text-IDs sind im vorhandenen Schema ebenfalls zulässig.
- `metrics[]`: `id`, `name`, `unit`; optional `lower`, `upper`, jeweils endliche Zahlen; bei beiden Grenzen gilt `lower < upper`.
- `samples[]`: `timestamp`, `element_id`, `metric_id`, `value`; optional `status` = `ok`, `warning`, `failed`. `value` ist eine endliche Zahl oder ausdrücklich `null`, niemals ein numerischer String oder Boolean. Ein fehlgeschlagenes Sample wird als `NULL` gespeichert.
- Pflichtfelder, Stringlängen, Listenlimits und erlaubte Zusatzfelder ergeben sich exakt aus dem JSON-Schema. Zusatzfelder sind verboten. Ein RunBundle erlaubt höchstens 10.000 Betriebsmittel und 250.000 Samples; für große vollständige Datenbestände den SQLite-/Parquet-Weg verwenden, nicht künstlich mehrere Lauf-IDs für denselben Lauf erfinden.

`loading_percent` ist **kein vorhandenes Backend-Feld**. Ein externer Wert `loading_percent: 87.5` muss auf `metric_id: "loading"`, `value: 87.5` und die Messgrößeneinheit `%` abgebildet werden. `"87.5 %"` oder `"87.5"` werden nicht als Zahlen akzeptiert.

Für eine vollständige benannte Analyse zusätzlich:

1. `assessments`: stabile Analyse-ID, `native_run_id` als externe Laufkennung, Projekt, Study Case, Erstellungszeit, Settings und Konfiguration als JSON, Importstatus und Ergebnis-Schemaversion. `source_system` kann das externe Werkzeug benennen. Für externe Systeme keine erfundene PowerFactory-Version angeben; `engine_version` benennt die tatsächlich verwendete Engine/Version.
2. `elements`: analyseweite Stammdaten mit `element_id`, Name, Klasse, Pfad und Grid; Nennspannung in kV oder `NULL`, niemals 0 für unbekannt. `mrid` nur bei tatsächlich gelieferter/verifizierter Kennung.
3. `calculation_jobs` und `scenarios`: Szenario-ID, Name, Projekt, Study Case, JSON-Ausfallkennungen, Erstellungszeit, `analysis_id`. Diese bestehenden Tabellennamen werden auch für externe Ergebnisse verwendet.
4. `scenario_runs`: Szenario → Lauf, mit `kind='REF'` oder `kind='OUTAGE'`. Ein REF-Lauf darf von mehreren Szenarien gemeinsam verwendet werden. Jeder OUTAGE-Lauf muss zu seinem Berechnungsfall passen.
5. `analysis_runs`, `analysis_elements`, `analysis_metrics`, `analysis_series`, Werte in `analysis_values` bzw. Parquet. Ein vorhandener Lauf ohne Serien/Werte gilt nicht als vollständig.
6. `scenario_provenance.payload`: vollständiger JSON-Kontext des Falls. Insbesondere Ausfalldefinitionen mit `id`, Name und UTC-Fenster ermöglichen den Vergleich innerhalb derselben Freischaltungszeiten. Ohne diese Metadaten können ältere Ergebnisse nur über den gesamten Lauf betrachtet werden; das ist eine gekennzeichnete Einschränkung.

Das Beispieldatenbank-Skript erzeugt alle leeren Tabellen mit `ScenarioStore`; es erfindet keine verkürzte, inkompatible SQL-Struktur. Nicht verwendete Zusatzbereiche dürfen leer bleiben. SQL-Pflichtspalten ohne Default dürfen nicht ausgelassen werden.

## 3. Beziehungen und Analysearten

```mermaid
flowchart LR
 A[assessments.id] --> S[scenarios.analysis_id]
 A --> E[elements.assessment_id]
 S --> SR[scenario_runs: REF / OUTAGE]
 SR --> R[analysis_runs.id]
 R --> SE[analysis_series: run + element + metric]
 SE --> V[analysis_values: series_id + t + value]
 A --> NR[assessment_results: QDS / n-1 / n-1 prime]
 NR --> C[result_columns: column_id + element_id + metric + unit]
 NR --> T[result_times: UTC t]
 NR --> F[contingencies: contingency_id]
 C --> NV[Parquet-Datei aus sweep_values: column + contingency + t]
 T --> NV
 F --> NV
```

### N-0 und QDS

N-0-Werte stehen nicht in einer Tabelle namens `n0_loading` und benötigen kein erfundenes Flag `is_n0`. Die native Ergebnisart heißt **`QDS`** in `assessment_results.kind`. `analysis_run_id` verknüpft diesen Datensatz mit einem `analysis_runs.id`. `scenario_runs.kind` unterscheidet den Referenzlauf (`REF`, ohne die geplante Freischaltung) vom Falllauf (`OUTAGE`, mit der geplanten Freischaltung). Eine OUTAGE-QDS-Rechnung ist weiterhin ein Lastfluss ohne zusätzlich ausgelöste N-1-Kontingenz.

Zeitreihenschlüssel: `(run_id, metric_id, element_id)` identifiziert eine `analysis_series.id`; `(series_id,t)` identifiziert einen Messwert. Kein Join allein über Anzeigenamen. `analysis_elements` und `analysis_metrics` sind pro Lauf definiert; `elements` enthält die gemeinsamen Stammdaten pro Analyse.

Seit Layout 28 sind `analysis_elements`, `analysis_series`, `element_limits` und `result_columns` Sichten mit denselben Spalten; `INSERT` und `DELETE` funktionieren wie bei Tabellen, `UPDATE` nicht. `lastrowid` und `RETURNING` liefern bei ihnen keine Kennung: die `id` einer neuen Zeitreihe selbst vergeben (`app.analysis.metadata.next_series_id`). Fremdschlüssel eigener Tabellen auf Zeitreihen verweisen auf `run_series(id)`. Siehe [DATABASE.md](DATABASE.md#equipment-stored-once-layout-28).

### Freischaltung

`scenarios.outages` ist eine JSON-Liste von Ausfallkennungen. Die fachlichen Ausfalldefinitionen befinden sich in der Szenarioprovenienz, insbesondere `outages[]` mit `id`, `name`, optionalem `equipment_name`, `start`, `end`. `cases.definition` speichert zusätzlich native Falldefinitionen, etwa Fenster und Zustandsintervalle. Ein hypothetisches Feld `outage_status` ersetzt diese Zuordnung nicht.

Die Bewertung verwendet OUTAGE gegen die verknüpfte REF und die relevanten Ausfallfenster. Die neue UI-Auswahl eines anderen Referenzszenarios steuert den zusätzlichen Szenariovergleich, nicht die fachliche Definition der gespeicherten REF. Verschiedene Fallfenster dürfen nicht stillschweigend als identische Berechnungsbedingungen dargestellt werden.

### N-1 und N-1 während Freischaltung

- `assessment_results.kind='n-1'`: Kontingenzrechnung der Referenzkonfiguration.
- `assessment_results.kind="(n-1)'"`: Kontingenzrechnung während der geplanten Freischaltung. Das Apostroph gehört zum vorhandenen Wert.
- `assessment_results.case_id` gehört zu `cases.case_id` innerhalb derselben Analyse. Szenario-IDs der Bridge bestehen häufig aus Analyse-ID und Case-ID; externe Adapter sollten diese bestehende Zuordnung konsistent übernehmen, statt Case- und Szenario-ID zu verwechseln.
- `result_columns`: `column_id` ist nur innerhalb eines `result_id` eindeutig. `element_id` verweist fachlich auf das überwachte Betriebsmittel der Analyse. `variable` ist die tatsächlich gelieferte Ergebnisvariable; native Beispiele sind `c:loading` und `m:u`. `metric` ist die normalisierte Messgröße `loading` bzw. `voltage`.
- `contingencies`: `id`, Name, Pfad und JSON-`equipment` beschreiben den **auslösenden** Ausfall. Das ist nicht das überwachte Betriebsmittel der Ergebnisspalte.
- `result_times`: jeder untersuchte UTC-Zeitpunkt.
- `sweep_values`: nennt je N-1-Ergebnis die Parquet-Datei mit den Zellen (`column_id`, `contingency_id`, `t`, `value`, `code`, `state`). Zeilen mit `column_id = -1` halten fest, welche Kontingenz zu welchem Zeitpunkt gerechnet wurde und ob sie konvergiert ist; Zeilen mit leerer `contingency_id` und `state='missing_column'`, dass eine Spalte nicht aufgezeichnet wurde. Aufbau und Leseregel: [DATABASE.md](DATABASE.md#n-1-results-layout-27).
- `result_values`, `result_pairs`, `result_time_columns`, `n1_hourly`: dieselben Angaben für Ergebnisse, die vor Layout 27 importiert wurden. Neue Adapter füllen sie nicht.
- `n1_times`, `n1_columns`, `n1_pairs`: beim Import geschriebene Verdichtungen für den Verlauf über die Studienzeit, für Extreme und Grenzverletzungen je Betriebsmittel und für die Vorher/Nachher-Ansichten. Fehlende Verdichtungen nicht durch Nullwerte vortäuschen.

Externe Adapter schreiben N-1-Ergebnisse mit `app.simulation.sweeps.SweepWriter`: erst `rows()` mit den gerechneten und den nicht konvergierten Kontingenzen je Zeitpunkt, dann `cells()` je Spalte, zuletzt `close()`. Die Klasse erzeugt Datei, Prüfsumme und alle drei Verdichtungen; das Beispielskript zeigt den Aufruf. Kontingenzen, Überwachungsgrenzen und untersuchte Zeiten müssen aus dem Werkzeug des Adapters stammen. Ein `post`-Wert darf keine neu berechnete Näherung durch dieses Dashboard sein.

### Inselnetze

Im vorhandenen Schema gibt es **keine eigenständige Inselnetz-Topologie oder garantierte Felder `island_id`, `is_islanded` oder `island_count`**. `branch_ends` verbindet Gebiete/Grids, nicht vollständige elektrische Terminalknoten. Native Falldiagnosen, `lodf_undefined.reason`, Importgründe und Konvergenzzustände können Hinweise liefern; Nichtkonvergenz allein beweist keine Inselbildung. Der gemeinsame Menüpunkt zeigt diese vorhandenen Informationen und N-1-Ergebnisse.

**Vorgeschlagenes Erweiterungsschema, nicht implementiert:** Für eine spätere explizite Inselnetzanalyse wären versionierte Zuordnungen von Analyse/Szenario/Zeitpunkt zu Inseln und Mitgliedsbetriebsmitteln sowie ein belastbarer Herkunftsnachweis erforderlich. Diese Daten sind derzeit kein Pflichtbestandteil des Backend-Vertrags.

## 4. Messgrößen, Einheiten und fehlende Ergebnisse

| Messgröße / Tabelle | Tatsächlich erwartete Werte |
|---|---|
| `loading` | Prozent, `unit='%'`, endlicher numerischer Wert >= 0. 110 bedeutet 110 %, nicht 1.10. |
| `voltage` | `p.u.`/`pu`/`p.u` oder `kV`/`kv`, numerisch >= 0. Nennspannung separat in kV. Spannungsgrenzen müssen zur Einheit passen. |
| `active_power` | Konvention der vorhandenen Netz-/Gebietsansichten: MW. Generator-, Last- und Flussrichtung aus der dokumentierten Quelle übernehmen. Ein Lastfluss-Delta ist kein Redispatch. |
| Andere `analysis_metrics.id` | Der Source-neutral-Vertrag erlaubt IDs gemäß Regex im JSON-Schema und explizite Einheiten. Unbekannte Größen können als Zeitreihen dargestellt werden; spezielle technische Auswertungen setzen ihre bekannten Messgrößen voraus. |
| `element_limits` | Betriebsmittel-/Lauf-spezifische `lower`/`upper`; `NULL` bedeutet unbekannte Grenze. Nicht als 0 interpretieren. |
| `lodf.lodf` | Dimensionsloser Faktor; `p_pre`/`p_post` beziehen sich auf die verwendete Leistungsgröße. Nicht mit N-1-Auslastung gleichsetzen. |
| `run_times` | Je Lauf und `t`: maximale Auslastung, Zahl der thermischen Grenzverletzungen, kleinste/größte Spannung, Zahl der Spannungsbandverletzungen. `loading_max=NULL` bedeutet keine verfügbare gültige Branch-Auslastung an diesem Schritt. |
| `area_times`, `area_flows`, `branch_ends` | Voraggregierte Gebietsleistung und gerichtete Flüsse, Quelle und Vorzeichen dokumentieren. Ohne diese Daten fehlen entsprechende Gebietsansichten; sie dürfen nicht durch 0 ergänzt werden. |

Einheiten werden nicht anhand des Zahlenbereichs erraten. Daten dürfen nicht zwischen MW/kW oder p.u./kV umetikettiert werden, ohne dass der externe Adapter die Werte korrekt umgerechnet hat.

### Zeitformat

JSON-QDS: ISO 8601 mit expliziter Zeitzone, z. B. `2026-01-01T00:00:00Z` oder gleichwertigem Offset. Das Backend normalisiert nach UTC. SQLite und Run-Parquet: Ganzzahl-Epoch-Sekunden UTC. Gleiche Schlüssel nach Zeitzonennormalisierung sind Duplikate. Keine lokalen Zeitstrings, Millisekunden oder Excel-Datumszahlen als SQLite-`t` verwenden.

QDS-/Szenario-Zeitfenster werden in bestehenden Endpunkten inklusive Ende behandelt. Redispatch verwendet dagegen exakt eine vollständige UTC-Stunde als halboffenes Intervall `[start_t,end_t)` mit `end_t=start_t+3600` und `start_t%3600=0`. Unterschiedliche Zeitschritte sind in der jeweiligen Datenquelle und den Metadaten zu dokumentieren; die Oberfläche erfindet keine Messwerte zwischen gelieferten Zeitpunkten.

### Zustände statt erfundener Nullen

| Zustand (`state`) | Bedeutung |
|---|---|
| `value` | Endlicher tatsächlicher Messwert einschließlich echter 0. |
| `invalid_or_missing` | QDS: fehlender/ungültiger Messwert, `value=NULL`. |
| `de_energised` | QDS: Sammelschiene ohne Spannung (keine Zahl oder unter 0,1 p.u.) in einem konvergierten Schritt, `value=NULL`. Eigener Befund, keine Unterspannung; der Lauf bleibt vollständig. |
| `not_recorded` | N-1: innerhalb nativer Aufzeichnungsgrenzen (Code 3); der genaue Wert ist nicht gespeichert. Nicht als gemessene 0 darstellen. |
| `missing_row` | Keine Kontingenzzeile zu diesem Zeitpunkt. |
| `not_converged` | N-1: Die Kontingenz wurde gerechnet, hat aber keine Lastflusslösung (natives Flag). |
| `missing_column` | Spalte zu diesem Zeitpunkt nicht aufgezeichnet. |
| `invalid` | Native Zelle ohne endliche Zahl. |
| `read_error` | Wert konnte nicht gelesen werden. |

Die implizite Bedeutung einer nicht gespeicherten Zelle ergibt sich aus dem versionierten nativen Vertrag und den vorhandenen Paar-/Spalten-/Zeitzuordnungen, nicht allein aus ihrer Abwesenheit. Unaufgelöste native Zeilen gehören in `unresolved_rows` und dürfen nicht willkürlich einer Kontingenz zugeordnet werden.

**Nicht konvergierte Zeitschritte:** Ein QDS-Zeitschritt, den PowerFactory mit `b:noconv` ≠ 0 markiert, bleibt in der Zeitachse (`result_times`, `run_times`), aber **alle** Werte dieses Schritts werden als `NULL` gespeichert – auch wenn das Ergebnisobjekt dort noch Zahlen der letzten Iteration enthält. Für diese Schritte werden keine Einzelzellen `invalid_or_missing` angelegt; der Lauf erhält `analysis_runs.status='not_converged'` mit Hinweis in `run_notes`, die QDS-Ergebnismetadaten enthalten `not_converged_times`. Das Dashboard zeigt und bewertet diese Schritte nicht. Über Konvergenz entscheidet ausschließlich dieses Flag von PowerFactory: aus den Ergebniswerten wird nichts abgeleitet. Ein Schritt ohne Werte, den PowerFactory nicht markiert, zählt als Schritt mit fehlenden Werten (`incomplete`); ohne `b:noconv`-Spalte ist die Konvergenz unbekannt. Externe Werkzeuge sollen nicht konvergierte Schritte ebenso als `NULL` liefern, niemals als 0.

`analysis_runs.status` wird für native Läufe zusätzlich mit `incomplete` und `not_converged` verwendet. `assessments.status` unterscheidet `importing`, `complete`, `failed`, `evaluating`, `evaluation_failed`, `unknown`. Native Ergebnissätze und Falldefinitionen haben eigene Statuskataloge; nicht dieselben Werte in alle Tabellen kopieren. Der vollständige Katalog ist `GET /api/simulation/states`.

## 5. Speicherung, Skalierung und abgeleitete Daten

Kleine Adapter können Werte in `analysis_values` schreiben. Große native Datenbestände speichern Rohwerte pro Lauf als `<database-stem>.values/<run>.parquet`, mit Spalten `series_id:int64 NOT NULL`, `t:int64 NOT NULL`, `value:float64 NULL`. `run_values` muss Pfad, Format, Zeilenanzahl, Byteanzahl und SHA-256 korrekt nennen. Optionale Metadaten-Snapshots neben der Run-Datei müssen SQLite entsprechen. Dateien innerhalb des `.values`-Ordners dürfen nach Abschluss nicht verändert werden.

Die SQLite-Datei **zusammen mit ihrem `.values`-Ordner** übertragen. Ein ZIP nur der SQLite-Datei kann vollständig gültige Metadaten und trotzdem unlesbare Zeitreihen enthalten. Alternativ das vollständige Dashboard-Archiv verwenden; dessen `manifest.json` enthält Dateien, Spalten, Typen, Größen, Prüfsummen und Versionen.

Für 30.000 Assets Zeitreihen blockweise schreiben und nicht den kompletten Datensatz in ein JSON-Request laden. Die vorhandene `ValueWriter`-Klasse schreibt pro Lauf immutable Parquet-Dateien; `imports.serialized` koordiniert genau einen Importeur pro Datenbank. SQLite-Lauf, Serien und File-Manifest müssen gemeinsam sichtbar werden. Das Beispiel schreibt bewusst eine neue, kleine SQLite-Datei; produktive externe Adapter benötigen denselben transaktionalen/append-only Vertrag.

`scenario_cells` ist ein abgeleiteter UI-Cache mit JSON-Payload, kein externes Messwertformat. Er kann für passende REF/OUTAGE-Szenarien mit `across.prepare_cells` aufgebaut werden. Keine Handpflege von Cache-Payloads. `evaluations` enthält native Originalbewertungen, nicht den vom Dashboard berechneten Freischaltungsentscheid. Neue Importquellen dürfen diese Inhalte nicht als angeblich nativ berechnet ausgeben.

## 6. Redispatch

Exakt diese CSV-Kopfzeile in dieser Reihenfolge:

```csv
scenario_id,element_id,start_utc,end_utc,energy_mwh,price_eur_per_mwh
```

Szenario-ID und Generator-ID müssen in der gewählten Analyse existieren; unterstützte Generator-Klassen sind `ElmSym`, `ElmGenstat`, `ElmPvsys`. Für Referenzmengen `REF:<run_id>` verwenden; `REF` ist nur bei genau einem eindeutigen Referenzlauf zulässig. `source` und `quantity_kind` (`requested`, `planned`, `delivered`) werden beim Import separat angegeben. Jede Lieferung ist eine vollständige neue Revision; die neueste wird angezeigt, fehlende Zeilen bleiben unbekannt.

Menge und Preis sind vorzeichengetreue Dezimalzahlen mit Punkt, höchstens neun Nachkommastellen und Betrag <= 1e12. In den SQL-Tabellen werden diese Dezimalwerte als **TEXT** gespeichert, um exakte Rechnung mit `Decimal` zu erhalten. `cost_eur` wird durch den Import als MWh × EUR/MWh erzeugt; nicht durch unbestätigte Float-Rundungen ersetzen. `redispatch_hours` enthält Szenariolieferungen, `redispatch_reference_hours` Referenzläufe. Die Anwendung leitet keine Redispatch-Mengen aus REF/OUTAGE-Lastflussdifferenzen ab.

## 7. Prüfung und Integration

1. [Beispieldateien](../examples/data-contract/README.md) kopieren und zunächst unverändert testen.
2. Mit `backend/.venv/bin/python examples/data-contract/create_database.py --out /absolut/neue-datei.sqlite3` eine neue kompatible Beispieldatei erzeugen. Eine existierende Zieldatei wird abgewiesen.
3. Eigene QDS-Bundles vorab prüfen:

   ```bash
   curl -H 'Content-Type: application/json' --data-binary @examples/data-contract/n0-run.json \
     'http://127.0.0.1:8765/api/simulation/validation/bundle?filename=n0-run.json'
   ```

4. Python-seitig `validate_bundle(payload, filename)` bzw. `inspect_database(path, analysis_id)` verwenden. Kritische Fehler kommen als strukturierter Bericht mit Feldpfad, Soll, Ist, Schweregrad und Korrekturhinweis. Die Prüfung importiert bzw. repariert die Quelldaten nicht.
5. Neue Datei im Dashboard über **Database contents → Open SQLite** laden oder ein vorhandenes vollständiges Archiv über **Reopen Parquet** wiederherstellen. Der Starter kann ohne Datenbankpfad ausgeführt werden; die Auswahl erfolgt im Dashboard.
6. Bei Warnungen oder Fehlern den beim Laden angezeigten Bericht prüfen und bei Bedarf als JSON exportieren. Kritische Fehler sperren die Ergebnisansicht; Warnungen erlauben gültige Teilresultate. Fehlende oder nicht konvergierte Werte sind keine technische Freigabe.
7. Für große Adapter zunächst einen REF-Lauf und einen OUTAGE-Fall, dann N-1, Gebietsgrößen und Redispatch ergänzen. Jede Teilmenge mit bekannten Quellwerten vergleichen. Das Frontend zeigt nur gelieferte Messgrößen und beweist keine fachliche Richtigkeit der externen Netzberechnung.

Der generische QDS-Python-Import selbst ist atomar und lehnt doppelte Lauf-IDs ab. Vollständige Archive werden vor Veröffentlichung geprüft; vorhandene Dateien werden nicht überschrieben. Der zusätzliche HTTP-Prüfweg ist kein stiller Schreibzugriff auf die laufende Datenbank.

## 8. Figma-Karte laden und Grids zuordnen

1. Den vorhandenen Netzplan in Figma als **SVG mit „Include id attribute“** exportieren. Für UUID-Zuordnung heißen Betriebsmittelgruppen `_<UUID>`; im älteren Namensformat sind sie direkte Kinder von `Elements` oder `Generators`.
2. SVG nach `<Ordner der geöffneten SQLite-Datei>/maps/<name>.svg` kopieren; alternativ gilt der explizite Serverpfad `OA_MAP_DIR`. Die tatsächlich verwendete Position zeigt **Figma-Karte laden · Speicherort & Zuordnung** in der bestehenden Karte.
3. Unten rechts das Figma-Symbol öffnen, **Karten neu laden** klicken und die SVG wählen. Der Server muss nicht neu gestartet werden. Das Dashboard kontaktiert Figma nicht.
4. Bei UUID-Karten den Betriebsmittelkatalog und die Zuordnungs-CSV laden. Die CSV verknüpft `figma_id` mit der tatsächlichen `element_id`; Import über die vorhandene Zuordnungsfunktion schreibt `map_element_links`. Exakte CSV-Struktur: [MAP.md](MAP.md) und exportierte Vorlagen des Endpunkts `/maps/<name>/mapping.csv` verwenden.
5. Ein Figma-Frame- oder SVG-Dateiname definiert **kein** Netzmodell. Die Analyse kommt aus `assessments`, das Grid aus den Betriebsmittelstammdaten und dem `.ElmNet`-Pfad. Die Karte zeigt die aktive SVG und die tatsächlich zugeordneten Grids; unbekannte und mehrdeutige Zuordnungen werden separat ausgewiesen. Einheiten/Farben und ungeklärte Zuordnungen dürfen nicht durch Umbenennung von Messwerten vorgetäuscht werden.

SVG benötigt außerdem eine Ergebnisdatenbank mit passenden Stammdaten und für Zeitpunkte gültige Messwerte. Heatmap-Farben sind Ergebnis-Hintergründe; die originalen Spannungsebenenfarben des Netzplans bleiben erhalten. Details: [Kartenvertrag](MAP.md).

## 9. Pflege und Kompatibilität

Nach tatsächlichen Schemaänderungen `backend/.venv/bin/python scripts/export_data_contract.py` ausführen und die Änderungen an SQL, JSON-Schema, Versionsdatei und diesem Verzeichnis gemeinsam reviewen. Das Skript erzeugt die Referenz in einer In-Memory-Datenbank, nicht aus lokalen Ergebnisdateien. Bestehende Funktionen und Endpunkte bleiben erhalten; die Profil- und Zeitverlaufs-Endpunkte akzeptieren zusätzlich optionale Zeit-/Scope-Parameter, ohne bisherige Aufrufe zu ändern.

## Optionale numerische Lese-API

JSON bleibt kompatibel. Große Kartenblöcke und begrenzte native Ergebniszeitreihen können das unabhängig versionierte [GLC1-Protokoll](NUMERIC_API.md) verwenden. Native Zahlen, NULL-Gültigkeit und n-1-Präsenzinformationen bleiben getrennt. Dies ist kein zusätzlicher Importvertrag und kein Layoutwechsel.

<!-- GENERATED SCHEMA: scripts/export_data_contract.py -->

## Vollständiges Tabellen- und Spaltenverzeichnis

Automatisch aus dem laufenden Backend erzeugt: SQLite-Schema **2**, Layout **29**, natives Ergebnisschema **5**, Zustandskatalog **4**.

Die Kennzeichnung `NOT NULL` entspricht exakt `PRAGMA table_info`; fachlich erforderliche Kennungen müssen zusätzlich nichtleere Zeichenketten sein. `DEFAULT` bedeutet, dass die SQL-Spalte beim Insert ausgelassen werden kann. Die vollständigen CHECK-Constraints und Indizes stehen in [schema.sql](data-contract/schema.sql).

### `analysis_metrics`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `unit` | `TEXT` | NOT NULL | `—` |
| `lower` | `REAL` | NULL erlaubt | `—` |
| `upper` | `REAL` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.

### `analysis_runs`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `project` | `TEXT` | NOT NULL | `—` |
| `study_case` | `TEXT` | NOT NULL | `—` |
| `source` | `TEXT` | NOT NULL | `—` |
| `status` | `TEXT` | NOT NULL | `—` |

### `analysis_values`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `series_id` | `INTEGER` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `value` | `REAL` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `series_id` → `run_series.id`; ON DELETE `NO ACTION`.

### `area_flows`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `from_area` | `TEXT` | NOT NULL; PK 2 | `—` |
| `to_area` | `TEXT` | NOT NULL; PK 3 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 4 | `—` |
| `p` | `REAL` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.

### `area_times`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `area` | `TEXT` | NOT NULL; PK 2 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `load` | `REAL` | NULL erlaubt | `—` |
| `generation` | `REAL` | NULL erlaubt | `—` |
| `external` | `REAL` | NULL erlaubt | `—` |
| `missing` | `INTEGER` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.

### `assessment_results`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `assessment_id` | `TEXT` | NOT NULL | `—` |
| `case_id` | `TEXT` | NOT NULL | `—` |
| `kind` | `TEXT` | NOT NULL | `—` |
| `native_name` | `TEXT` | NOT NULL | `—` |
| `native_path` | `TEXT` | NOT NULL | `—` |
| `status` | `TEXT` | NOT NULL | `—` |
| `reason` | `TEXT` | NOT NULL | `—` |
| `metadata` | `TEXT` | NOT NULL | `—` |
| `analysis_run_id` | `TEXT` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `assessments`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `native_run_id` | `TEXT` | NOT NULL | `—` |
| `project` | `TEXT` | NOT NULL | `—` |
| `study_case` | `TEXT` | NOT NULL | `—` |
| `engine_version` | `TEXT` | NOT NULL | `—` |
| `created_at` | `TEXT` | NOT NULL | `—` |
| `settings` | `TEXT` | NOT NULL | `—` |
| `configuration` | `TEXT` | NOT NULL | `—` |
| `mode` | `TEXT` | NOT NULL | `—` |
| `status` | `TEXT` | NOT NULL | `'unknown'` |
| `source_system` | `TEXT` | NOT NULL | `'PowerFactory'` |
| `calculation_types` | `TEXT` | NOT NULL | `'[]'` |
| `project_path` | `TEXT` | NOT NULL | `''` |
| `study_case_path` | `TEXT` | NOT NULL | `''` |
| `created_by` | `TEXT` | NOT NULL | `''` |
| `period_start` | `INTEGER` | NULL erlaubt | `—` |
| `period_end` | `INTEGER` | NULL erlaubt | `—` |
| `result_schema_version` | `INTEGER` | NOT NULL | `1` |

### `assets`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `mrid` | `TEXT` | NULL erlaubt | `—` |
| `first_assessment_id` | `TEXT` | NOT NULL | `—` |
| `created_at` | `TEXT` | NOT NULL | `—` |

### `branch_ends`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `from_grid` | `TEXT` | NULL erlaubt | `—` |
| `to_grid` | `TEXT` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `calculation_jobs`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `kind` | `TEXT` | NOT NULL | `—` |
| `payload` | `TEXT` | NOT NULL | `—` |
| `status` | `TEXT` | NOT NULL | `—` |
| `created_at` | `TEXT` | NOT NULL | `—` |
| `started_at` | `TEXT` | NULL erlaubt | `—` |
| `finished_at` | `TEXT` | NULL erlaubt | `—` |
| `message` | `TEXT` | NOT NULL | `''` |

### `calculation_progress`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `state` | `TEXT` | NOT NULL | `—` |
| `step` | `TEXT` | NOT NULL | `—` |
| `detail` | `TEXT` | NOT NULL | `''` |
| `current` | `INTEGER` | NULL erlaubt | `—` |
| `total` | `INTEGER` | NULL erlaubt | `—` |
| `started_at` | `TEXT` | NOT NULL | `—` |
| `updated_at` | `TEXT` | NOT NULL | `—` |

### `cases`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `case_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `status` | `TEXT` | NOT NULL | `—` |
| `reason` | `TEXT` | NOT NULL | `—` |
| `definition` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `contingencies`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `path` | `TEXT` | NOT NULL | `—` |
| `equipment` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `NO ACTION`.

### `element_assets`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `asset_id` | `TEXT` | NOT NULL | `—` |
| `match` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `elements.assessment_id`; ON DELETE `NO ACTION`.
- FK 0: `element_id` → `elements.element_id`; ON DELETE `NO ACTION`.
- FK 1: `asset_id` → `assets.id`; ON DELETE `NO ACTION`.

### `element_terminals`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `terminal` | `TEXT` | NOT NULL; PK 3 | `—` |
| `bus_id` | `TEXT` | NOT NULL | `—` |
| `bus_name` | `TEXT` | NOT NULL | `—` |
| `bus_path` | `TEXT` | NOT NULL | `—` |
| `nominal_kv` | `REAL` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `elements`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `class_name` | `TEXT` | NOT NULL | `—` |
| `path` | `TEXT` | NOT NULL | `—` |
| `grid` | `TEXT` | NOT NULL | `—` |
| `nominal_kv` | `REAL` | NULL erlaubt | `—` |
| `mrid` | `TEXT` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `equipment`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `key` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `id` | `TEXT` | NOT NULL | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `class_name` | `TEXT` | NULL erlaubt | `—` |
| `path` | `TEXT` | NULL erlaubt | `—` |

### `evaluations`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `case_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `payload` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `lodf`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `outage_key` | `TEXT` | NOT NULL; PK 1 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `lodf` | `REAL` | NOT NULL | `—` |
| `p_pre` | `REAL` | NULL erlaubt | `—` |
| `p_post` | `REAL` | NULL erlaubt | `—` |
| `computed_at` | `TEXT` | NOT NULL | `—` |

### `lodf_undefined`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `outage_key` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `reason` | `TEXT` | NOT NULL | `—` |
| `computed_at` | `TEXT` | NOT NULL | `—` |

### `map_element_links`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `map_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `figma_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `element_id` | `TEXT` | NOT NULL | `—` |

### `metric_names`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `key` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `id` | `TEXT` | NOT NULL | `—` |

### `n1_columns`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `column_id` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `metric` | `TEXT` | NOT NULL | `—` |
| `low` | `REAL` | NULL erlaubt | `—` |
| `low_t` | `INTEGER` | NULL erlaubt | `—` |
| `low_contingency` | `TEXT` | NULL erlaubt | `—` |
| `high` | `REAL` | NULL erlaubt | `—` |
| `high_t` | `INTEGER` | NULL erlaubt | `—` |
| `high_contingency` | `TEXT` | NULL erlaubt | `—` |
| `lower` | `REAL` | NULL erlaubt | `—` |
| `upper` | `REAL` | NULL erlaubt | `—` |
| `severity` | `REAL` | NULL erlaubt | `—` |
| `violation_times` | `INTEGER` | NOT NULL | `—` |
| `violations` | `INTEGER` | NOT NULL | `—` |

### `n1_hourly`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `column_id` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `low` | `REAL` | NULL erlaubt | `—` |
| `low_contingency` | `TEXT` | NULL erlaubt | `—` |
| `high` | `REAL` | NULL erlaubt | `—` |
| `high_contingency` | `TEXT` | NULL erlaubt | `—` |
| `violations` | `INTEGER` | NOT NULL | `—` |

### `n1_pairs`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `contingency_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `column_id` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `post` | `REAL` | NOT NULL | `—` |
| `t` | `INTEGER` | NOT NULL | `—` |
| `over_n` | `INTEGER` | NOT NULL | `—` |
| `upper` | `REAL` | NULL erlaubt | `—` |

### `n1_times`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `metric` | `TEXT` | NOT NULL; PK 2 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `low` | `REAL` | NULL erlaubt | `—` |
| `low_column` | `INTEGER` | NULL erlaubt | `—` |
| `low_contingency` | `TEXT` | NULL erlaubt | `—` |
| `high` | `REAL` | NULL erlaubt | `—` |
| `high_column` | `INTEGER` | NULL erlaubt | `—` |
| `high_contingency` | `TEXT` | NULL erlaubt | `—` |
| `violations` | `INTEGER` | NOT NULL | `—` |
| `elements` | `INTEGER` | NOT NULL | `—` |
| `contingencies` | `INTEGER` | NOT NULL | `—` |
| `calculated` | `INTEGER` | NOT NULL | `—` |
| `not_converged` | `INTEGER` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `NO ACTION`.

### `quantities`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `key` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `variable` | `TEXT` | NOT NULL | `—` |
| `metric` | `TEXT` | NOT NULL | `—` |
| `unit` | `TEXT` | NOT NULL | `—` |

### `redispatch_hours`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `import_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `scenario_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 3 | `—` |
| `start_t` | `INTEGER` | NOT NULL; PK 4 | `—` |
| `end_t` | `INTEGER` | NOT NULL | `—` |
| `energy_mwh` | `TEXT` | NOT NULL | `—` |
| `price_eur_per_mwh` | `TEXT` | NOT NULL | `—` |
| `cost_eur` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `scenario_id` → `scenarios.id`; ON DELETE `NO ACTION`.
- FK 1: `import_id` → `redispatch_imports.id`; ON DELETE `NO ACTION`.

### `redispatch_imports`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `analysis_id` | `TEXT` | NOT NULL | `—` |
| `source` | `TEXT` | NOT NULL | `—` |
| `quantity_kind` | `TEXT` | NOT NULL | `—` |
| `created_at` | `TEXT` | NOT NULL | `—` |
| `contract_version` | `INTEGER` | NOT NULL | `—` |
| `rows` | `INTEGER` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `analysis_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `redispatch_reference_hours`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `import_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `run_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 3 | `—` |
| `start_t` | `INTEGER` | NOT NULL; PK 4 | `—` |
| `end_t` | `INTEGER` | NOT NULL | `—` |
| `energy_mwh` | `TEXT` | NOT NULL | `—` |
| `price_eur_per_mwh` | `TEXT` | NOT NULL | `—` |
| `cost_eur` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.
- FK 1: `import_id` → `redispatch_imports.id`; ON DELETE `NO ACTION`.

### `result_equipment`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result` | `INTEGER` | NOT NULL; PK 1 | `—` |
| `column_id` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `equipment` | `INTEGER` | NOT NULL | `—` |
| `quantity` | `INTEGER` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `quantity` → `quantities.key`; ON DELETE `NO ACTION`.
- FK 1: `equipment` → `equipment.key`; ON DELETE `NO ACTION`.
- FK 2: `result` → `result_keys.key`; ON DELETE `NO ACTION`.

### `result_keys`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `key` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `result_id` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `CASCADE`.

### `result_pairs`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `contingency_id` | `TEXT` | NOT NULL; PK 2 | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `contingencies.result_id`; ON DELETE `NO ACTION`.
- FK 0: `contingency_id` → `contingencies.id`; ON DELETE `NO ACTION`.

### `result_time_columns`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `column_id` | `INTEGER` | NOT NULL; PK 3 | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `NO ACTION`.

### `result_times`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 2 | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `NO ACTION`.

### `result_values`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 4 | `—` |
| `contingency_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `column_id` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `value` | `REAL` | NULL erlaubt | `—` |
| `code` | `INTEGER` | NULL erlaubt | `—` |
| `state` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `NO ACTION`.

### `run_equipment`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run` | `INTEGER` | NOT NULL; PK 1 | `—` |
| `equipment` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `type` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `equipment` → `equipment.key`; ON DELETE `NO ACTION`.
- FK 1: `run` → `run_keys.key`; ON DELETE `NO ACTION`.

### `run_keys`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `key` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `run_id` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `CASCADE`.

### `run_limits`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run` | `INTEGER` | NOT NULL; PK 1 | `—` |
| `equipment` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `metric` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `lower` | `REAL` | NULL erlaubt | `—` |
| `upper` | `REAL` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run` → `run_equipment.run`; ON DELETE `NO ACTION`.
- FK 0: `equipment` → `run_equipment.equipment`; ON DELETE `NO ACTION`.
- FK 1: `metric` → `metric_names.key`; ON DELETE `NO ACTION`.

### `run_notes`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run_id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `status` | `TEXT` | NOT NULL | `—` |
| `note` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.

### `run_series`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `run` | `INTEGER` | NOT NULL | `—` |
| `equipment` | `INTEGER` | NOT NULL | `—` |
| `metric` | `INTEGER` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run` → `run_equipment.run`; ON DELETE `NO ACTION`.
- FK 0: `equipment` → `run_equipment.equipment`; ON DELETE `NO ACTION`.
- FK 1: `metric` → `metric_names.key`; ON DELETE `NO ACTION`.

### `run_times`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `loading_max` | `REAL` | NULL erlaubt | `—` |
| `loading_over` | `INTEGER` | NOT NULL | `—` |
| `voltage_min` | `REAL` | NULL erlaubt | `—` |
| `voltage_max` | `REAL` | NULL erlaubt | `—` |
| `voltage_outside` | `INTEGER` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.

### `run_values`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `run_id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `format` | `TEXT` | NOT NULL | `—` |
| `path` | `TEXT` | NOT NULL | `—` |
| `rows` | `INTEGER` | NOT NULL | `—` |
| `bytes` | `INTEGER` | NOT NULL | `—` |
| `sha256` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.

### `scenario_cells`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `scenario_id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `limits` | `TEXT` | NOT NULL | `—` |
| `lodf_stamp` | `TEXT` | NULL erlaubt | `—` |
| `payload` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `scenario_id` → `scenarios.id`; ON DELETE `NO ACTION`.

### `scenario_provenance`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `scenario_id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `payload` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `scenario_id` → `scenarios.id`; ON DELETE `NO ACTION`.

### `scenario_runs`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `scenario_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `run_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `kind` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `run_id` → `analysis_runs.id`; ON DELETE `NO ACTION`.
- FK 1: `scenario_id` → `scenarios.id`; ON DELETE `NO ACTION`.

### `scenarios`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `project` | `TEXT` | NOT NULL | `—` |
| `study_case` | `TEXT` | NOT NULL | `—` |
| `outages` | `TEXT` | NOT NULL | `—` |
| `created_at` | `TEXT` | NOT NULL | `—` |
| `analysis_id` | `TEXT` | NULL erlaubt | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `id` → `calculation_jobs.id`; ON DELETE `NO ACTION`.

### `schema_migrations`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `version` | `INTEGER` | NULL erlaubt; PK 1 | `—` |

### `study_catalog`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `id` | `INTEGER` | NULL erlaubt; PK 1 | `—` |
| `payload` | `TEXT` | NOT NULL | `—` |
| `updated_at` | `TEXT` | NOT NULL | `—` |

### `sweep_values`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NULL erlaubt; PK 1 | `—` |
| `format` | `TEXT` | NOT NULL | `—` |
| `path` | `TEXT` | NOT NULL | `—` |
| `rows` | `INTEGER` | NOT NULL | `—` |
| `bytes` | `INTEGER` | NOT NULL | `—` |
| `sha256` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `NO ACTION`.

### `unresolved_rows`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `result_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `row_index` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `diagnostic` | `TEXT` | NOT NULL | `—` |
| `cells` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `result_id` → `assessment_results.id`; ON DELETE `NO ACTION`.

### `variation_stages`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `t` | `INTEGER` | NOT NULL; PK 2 | `—` |
| `variation` | `TEXT` | NOT NULL; PK 3 | `—` |
| `stage` | `TEXT` | NOT NULL; PK 4 | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

### `variation_states`

| Spalte | SQLite-Typ | Pflicht / Schlüssel | SQL-Standardwert |
|---|---|---|---|
| `assessment_id` | `TEXT` | NOT NULL; PK 1 | `—` |
| `element_id` | `TEXT` | NOT NULL; PK 2 | `—` |
| `position` | `INTEGER` | NOT NULL; PK 3 | `—` |
| `name` | `TEXT` | NOT NULL | `—` |
| `class_name` | `TEXT` | NOT NULL | `—` |
| `path` | `TEXT` | NOT NULL | `—` |
| `mrids` | `TEXT` | NOT NULL | `—` |
| `state` | `TEXT` | NOT NULL | `—` |
| `start_t` | `INTEGER` | NULL erlaubt | `—` |
| `end_t` | `INTEGER` | NULL erlaubt | `—` |
| `stage` | `TEXT` | NOT NULL | `—` |

SQL-Fremdschlüssel (gleiche FK-Nummer = zusammengesetzte Beziehung):

- FK 0: `assessment_id` → `assessments.id`; ON DELETE `NO ACTION`.

## Vorhandene SQL-Views

Die View-Definitionen stehen ebenfalls in `schema.sql`. Die Raw-Views zeigen die in SQLite liegenden Werte; Parquet-Werte müssen über `values.query` bzw. den Parquet-Export gelesen werden.

- **`analysis_elements`**: `run_id`, `id`, `name`, `className`, `type`, `path`
- **`analysis_series`**: `id`, `run_id`, `metric_id`, `element_id`
- **`element_limits`**: `run_id`, `element_id`, `metric_id`, `lower`, `upper`
- **`result_columns`**: `result_id`, `column_id`, `element_id`, `name`, `path`, `class_name`, `variable`, `metric`, `unit`
- **`v_elements`**: `run_id`, `element_id`, `element`, `element_class`, `element_type`, `grid`, `path`
- **`v_lodf`**: `scenario_id`, `scenario`, `outage_key`, `element_id`, `element`, `element_class`, `grid`, `lodf`, `p_pre`, `p_post`, `computed_at`
- **`v_lodf_undefined`**: `scenario_id`, `scenario`, `outage_key`, `reason`, `computed_at`
- **`v_planned_outages`**: `outage_id`, `outage`, `equipment`, `start_utc`, `end_utc`, `in_simulated_period`, `path`
- **`v_run_storage`**: `run_id`, `storage_format`, `relative_path`, `parquet_rows`, `bytes`, `sha256`, `location`
- **`v_runs`**: `run_id`, `run`, `case_kind`, `status`, `note`, `scenarios`
- **`v_samples`**: `scenario_id`, `scenario`, `case_kind`, `run_id`, `element_id`, `element`, `element_class`, `element_type`, `grid`, `metric`, `unit`, `timestamp_utc`, `epoch`, `value`
- **`v_scenarios`**: `scenario_id`, `scenario`, `analysis_id`, `project`, `study_case`, `created_at`, `outage_ids`, `ref_run_id`, `outage_run_id`
- **`v_series`**: `series_id`, `run_id`, `run`, `metric`, `unit`, `element_id`, `element`, `element_class`, `element_type`, `grid`
