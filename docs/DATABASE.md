# Results database

The results live in **one SQLite file and the folder of the same name with `.values`** beside it (default
`backend\data\outage-assessment.sqlite3` and `outage-assessment.values\`, configured in
`outage-assessment.config.json`). SQLite holds analyses, scenarios, elements, limits and every summary written at
import; the folder holds the raw values, one immutable Parquet file per QDS run (`run_values` names it) and per n-1
result (`sweep_values` names it), see [STORAGE.md](STORAGE.md). Both belong together: copy, back up and delete them together. Runs imported
before layout 14, and databases restored by older releases, keep their values in `analysis_values`, n-1 results
imported before layout 27 their cells in `result_values`; the dashboard reads both. New archive restorations retain Parquet. PowerFactory writes native results. Redispatch
deliveries come from their producer through `POST /redispatch/import-csv` and use the same serialized write lock
(see [REDISPATCH.md](REDISPATCH.md)); the dashboard has no upload button.
The SQLite file uses WAL mode, so reading never blocks the script and the script never blocks a reader.

Layout version: **28** (`PRAGMA user_version`; results schema 2 in `schema_migrations`). Layout 28 stores every piece of equipment once ([Equipment stored once](#equipment-stored-once-layout-28)); layout 27 moves the cells of n-1 results into Parquet files ([n-1 results](#n-1-results-layout-27)); layout 26 names the tables
after their content ([Table names](#table-names-layout-26)); layout 25 adds `element_terminals`. The tables are defined in
`backend/app/analysis/migrations/002_analysis.sql` (results), `backend/app/simulation/store.py` (PowerFactory bridge,
summaries, views), `backend/app/simulation/gridlens_store.py` (analyses, master data, native results) and
`backend/app/simulation/sweeps.py` (n-1 results). An older
file is read through connection-local TEMP adapters without changing its schema, rows or layout number. Persistent extensions occur only at a controlled write boundary (import/worker), or an explicitly requested migration. Unknown SQLite files are refused and never initialized as results databases. Layout 24 adds `assets` and `element_assets` (durable equipment identity across analyses, see Identity below); they are filled for analyses imported from then on, nothing older is changed. Layout 22 adds `n1_pairs` (per sweep, contingency and overloaded branch: highest loading after the contingency, its time and the study times above the limit; written at import so the n-1 pairs chart never aggregates raw cells; results carry `metadata.n1_pairs = 1`); layout 23 its rank index. Layout 21 adds `redispatch_reference_hours` for explicit reference-run Redispatch costs. Layout 20 adds the cross-analysis table `map_element_links(map_id, figma_id, element_id)` with a composite primary key on the first two columns. [Figma mapping guide](FIGMA-ZUORDNUNG.md). Layout 19 indexes generator lookups and hourly Redispatch reads. Layout 18 adds `redispatch_imports` and `redispatch_hours`, defined in
`backend/app/simulation/redispatch.py`: immutable delivery revisions and supplied hourly MWh, EUR/MWh and exact
signed costs. These are distinct from native power-flow measurements and included in analysis archives.
The import contract is described in [REDISPATCH.md](REDISPATCH.md).

## Graph of the open database (one click)

The header of the dashboard has a **DB-Graph** button. It draws the database that is open right now: every table as a node
(size = rows, colour = topic), every reference as an arrow (solid = declared foreign key, dashed = recognised by a shared
key column). Clicking a table lists its columns, keys, row count and relations; the search field dims everything that
matches neither a table nor a column name. The left column lists what the file contains (analyses, scenarios, equipment
per class, measurement types with units, time range, Redispatch deliveries) and where the raw values live (the Parquet
folder next to the file). It is read from the file itself (`GET /api/simulation/database/graph`,
`backend/app/simulation/dbgraph.py`), so it also shows layouts and tables this document does not yet describe. The static
picture in `docs/database-graph.html` is the hand-made overview of layout 28.

## Messgrößen und Spaltenbeschreibungen

Jede Spalte jeder Tabelle ist mit Bedeutung und Einheit beschrieben: im Graphen
[database-graph.html](database-graph.html) (Abschnitt „Was jede Tabelle bedeutet“, mit Suche und „Alle Spalten
aufklappen“) und als Text in [DATABASE_VARIABLES.md](DATABASE_VARIABLES.md). Jede Messgröße eines Betriebsmittels
ist eine eigene Zeitreihe (`analysis_series`) mit einem Wert je Zeitpunkt; `NULL` bedeutet „kein gültiger Wert“.

| Messgröße | `metric_id` | Einheit | PowerFactory-Variable | In der QDS aufgezeichnet |
|---|---|---|---|---|
| Auslastung | `loading` | % | `c:loading` | Leitungen, Transformatoren |
| Spannung | `voltage` | p.u. | `m:u` | Sammelschienen |
| Wirkleistung P | `active_power` | MW | `m:P:bus1` / `m:P:bushv` | Zweige, Lasten, Erzeuger, externe Netze |
| Blindleistung Q | `reactive_power` | Mvar | `m:Q:bus1` / `m:Q:bushv` | Zweige, Lasten, Erzeuger, externe Netze |
| Strom I | `current` | kA | `m:I:bus1` / `m:I:bushv` | Zweige, Lasten, Erzeuger, externe Netze |

P, Q und I werden seit dem 28.11.2026 standardmäßig zur QDS hinzugefügt (noch nicht an einem echten
PowerFactory-Projekt geprüft). n-1-Rechnungen speichern Auslastung und Spannung. Die Bewertung nutzt Auslastung und
Spannung; P, Q und I stehen in Zeitreihen und Custom Charts zur Verfügung.

## Overview

Three groups of tables: the **analysis** of one PowerFactory run with its scenarios and QDS values (diagram 1), the
**native results** of the run as PowerFactory kept them, above all the n-1 sweeps (diagram 2), and a few
**operational** tables (diagram 3). Solid lines are foreign keys; dashed lines are links by the same identifier
(the element id is the same hash in `analysis_elements`, `elements` and `result_columns`). `analysis_elements`,
`analysis_series`, `element_limits` and `result_columns` are drawn as they are read; since layout 28 they are views
([Equipment stored once](#equipment-stored-once-layout-28)).

### 1 · Analysis, scenarios, runs and values

```mermaid
erDiagram
    assessments ||--o{ scenarios : "analysis_id"
    assessments ||--o{ elements : "master data"
    assessments ||--o{ branch_ends : "areas at both ends"
    scenarios ||--o{ scenario_runs : "REF and OUTAGE"
    scenarios ||--o| scenario_provenance : "catalog it was calculated with"
    scenarios ||--o{ scenario_cells : "evaluation summary"
    scenario_runs }o--|| analysis_runs : run
    analysis_runs ||--o{ analysis_elements : contains
    analysis_runs ||--o{ analysis_metrics : measures
    analysis_runs ||--o{ analysis_series : has
    analysis_elements ||--o{ analysis_series : of
    analysis_metrics ||--o{ analysis_series : of
    analysis_series ||--o{ analysis_values : "one value per time"
    analysis_elements ||--o{ element_limits : "limits per metric"
    analysis_runs ||--o| run_notes : "why not completed"
    analysis_runs ||--o{ run_times : "per time: extremes, violations"
    analysis_runs ||--o{ area_times : "per area and time: load, generation"
    analysis_runs ||--o{ area_flows : "per area pair and time: flow"
    analysis_runs ||--o| run_values : "values in <db>.values/<run>.parquet"
    elements |o..o{ analysis_elements : "same element id"
    branch_ends |o..|| elements : "branch"
    assets ||--o{ element_assets : "same equipment"
    elements ||--o| element_assets : "is asset"

    assessments {
        text id PK
        text native_run_id
        text project
        text study_case
        text status "importing, complete, failed"
        int period_start
        int period_end
    }
    scenarios {
        text id PK "assessment id - case id"
        text name
        text outages "JSON outage ids"
        text analysis_id FK
    }
    scenario_runs {
        text scenario_id PK
        text run_id PK
        text kind "REF or OUTAGE"
    }
    analysis_runs {
        text id PK
        text name
        text status
    }
    analysis_elements {
        text run_id PK
        text id PK "SHA-256 of project and element path"
        text name
        text className "ElmLne, ElmTr2, ElmTerm, ElmLod ..."
        text type "line, transformer, bus, load, generator, external"
    }
    analysis_series {
        int id PK
        text run_id
        text metric_id "loading, voltage, active_power ..."
        text element_id
    }
    analysis_values {
        int series_id PK
        int t PK "epoch seconds UTC"
        real value "NULL: no valid value"
    }
    elements {
        text assessment_id PK
        text element_id PK
        text grid "area"
        real nominal_kv
        text mrid "CIM RDF ID, else NULL"
    }
    assets {
        text id PK
        text mrid "unique, NULL if unknown"
        text first_assessment_id
    }
    element_assets {
        text assessment_id PK
        text element_id PK
        text asset_id FK
        text match "mrid, element, new, ambiguous"
    }
    branch_ends {
        text assessment_id PK
        text element_id PK
        text from_grid "bus1 or bushv"
        text to_grid "bus2 or buslv"
    }
    run_times {
        text run_id PK
        int t PK
        real loading_max
        int loading_over
        real voltage_min
        int voltage_outside
    }
    area_times {
        text run_id PK
        text area PK
        int t PK
        real load
        real generation
        real external
        int missing
    }
    area_flows {
        text run_id PK
        text from_area PK
        text to_area PK
        int t PK
        real p "positive from_area to to_area"
    }
    run_values {
        text run_id PK
        text format "parquet"
        text path "file in <db>.values"
        int rows
        text sha256
    }
```

`analysis_values` (series × time → value) keeps the values of runs without a `run_values` row; a run file has the
same three columns (`series_id`, `t`, `value`), in row groups of 1,000 series × one week.

### 2 · Native results (QDS runs and n-1 sweeps as PowerFactory kept them)

```mermaid
erDiagram
    assessments ||--o{ cases : "planning cases"
    assessments ||--o{ assessment_results : "kept results"
    assessment_results ||--o{ result_times : "study times"
    assessment_results ||--o{ result_columns : "recorded columns"
    assessment_results ||--o{ contingencies : "n-1 contingencies"
    assessment_results ||--o| sweep_values : "file of the n-1 cells"
    assessment_results ||--o{ n1_times : "per study time: worst, extent, convergence"
    contingencies ||--o{ n1_pairs : "overloads branch"
    assessment_results ||--o{ n1_columns : "per column: extremes"
    assessment_results |o..o| analysis_runs : "analysis_run_id (QDS)"

    assessment_results {
        text id PK
        text assessment_id FK
        text case_id
        text kind "QDS, n-1, (n-1)'"
        text status
        text analysis_run_id
    }
    sweep_values {
        text result_id PK
        text path "file in <db>.values"
        int rows
        int bytes
        text sha256
    }
    n1_times {
        text result_id PK
        text metric PK
        int t PK
        real high
        text high_contingency "the outage that triggered it"
        int elements "beyond a limit"
        int not_converged
    }
    n1_pairs {
        text result_id PK
        text contingency_id PK
        int column_id PK
        real post
        int over_n
    }
```

### 3 · Operational tables (no links)

`calculation_jobs` (calculation requests; one per scenario id), `calculation_progress` (what the script is doing right now),
`study_catalog` (last import's catalog, fallback only), `lodf` / `lodf_undefined` (by `outage_key`, no data
source in the current workflow), `schema_migrations` (results schema version).

A **scenario** is one named planned-outage case. It has two **runs**: `REF` (every planned outage
disabled) and `OUTAGE` (its planned outages enabled). All scenarios of one calculation share the same
REF run: it is stored once and linked to each of them.

## Tables

### Results

| Table | One row per | Columns |
|---|---|---|
| `analysis_runs` | run | `id`, `name`, `project`, `study_case`, `source`, `status` |
| `analysis_elements` | element of a run | `run_id`, `id`, `name`, `className` (ElmLne, ElmTr2, ElmTerm, ElmLod …), `type` (line, transformer, bus, load, generator, external), `path` (full PowerFactory path) |
| `analysis_metrics` | measured quantity of a run | `run_id`, `id` (loading, voltage …), `name`, `unit`, `lower`, `upper` |
| `analysis_series` | time series: run × metric × element | `id` (integer), `run_id`, `metric_id`, `element_id` |
| `analysis_values` | value of a series at one time | `series_id`, `t` (epoch seconds, UTC), `value` (`NULL` = no valid value, e.g. a de-energised busbar) |

### PowerFactory bridge

| Table | Content |
|---|---|
| `study_catalog` | one row: project, Study Case, simulated period and every planned outage (JSON) as seen by the **last** import. The dashboard uses the provenance of each scenario instead; this row is only a fallback for scenarios without one |
| `calculation_jobs` | calculation requests and their outcome (`completed`, `failed`, message) |
| `scenarios` | saved scenarios: `id`, `name`, project, Study Case, `outages` (JSON list of outage ids), `created_at`, `analysis_id` (the analysis it belongs to; NULL for scenarios saved without one) |
| `scenario_runs` | `scenario_id`, `run_id`, `kind` (`REF` / `OUTAGE`) |
| `scenario_provenance` | per scenario the catalog it was calculated with (JSON): project and Study Case paths, period, run period, its planned outages with windows and equipment, settings, `assessment_id` |
| `element_limits` | voltage band per busbar and run: `lower`, `upper` |
| `run_notes` | only for a run that is not `completed`: `status` (`not_converged`: the calculation ended with an error code and the results stop there; `incomplete`: time points without any value) and the explanation `note` |
| `scenario_cells` | per scenario the dashboard's summary (reduced values per element, JSON), prepared by the script right after it saved the scenario, so the first view does not read every value again (measured: 23 ms instead of 780 ms per scenario with 455 series × 8,784 h). Used only while it matches the loading limits and the LODF it was made with; otherwise the dashboard reduces the values itself. Can be deleted at any time |
| `lodf` | `outage_key`, `element_id`, `lodf` (signed fraction at the bus1 side), `p_pre`, `p_post`, `computed_at`; the current PowerFactory workflow fills it no more (no LODF is calculated), the dashboard then shows "not calculated" |
| `calculation_progress` | one row: what the script is doing right now (`state` running / finished / failed / stopped, `step`, `detail`, `current` of `total` scenarios, `started_at`, `updated_at`); the dashboard shows it as a banner while the script calculates |
| `lodf_undefined` | `outage_key`, `reason`: outages whose LODF is not defined (no contingency, no solution, no equipment), see [ASSESSMENT.md](ASSESSMENT.md) |

### Analyses (layout 10)

Every import of a PowerFactory run is one **analysis** (`assessments`). The dashboard shows the scenarios of one
analysis at a time, by default the newest one that has a scenario (`GET /api/simulation/analyses`); scenarios of
different imports are never evaluated together. Columns added in layout 10: `status` (`importing`, `complete`,
`failed`; `unknown` only for imports before layout 10), `source_system`, `calculation_types` (JSON list such as
`["QDS","n-1","(n-1)'"]`), `project_path`, `study_case_path`, `created_by`, `period_start`, `period_end` (epoch seconds
of the period the runs covered) and `result_schema_version` (5; 1 to 4 for earlier imports).

`elements` holds the master data of every monitored element of an analysis: `element_id` (the internal key below),
`name`, `class_name`, `path`, `grid`, `nominal_kv` and `mrid`. `mrid` is the PowerFactory object's CIM RDF ID (`cimRdfId`, since 28.11.2026; to be
confirmed on a real project) and NULL when it has none or several different ones; nothing is guessed.

A file of layout 9 is read without migration. Connection-local views derive scenario ownership and analysis facts
from the recorded provenance, result kinds and case status. Missing master-data tables remain empty. The original
rows and `PRAGMA user_version` stay unchanged. An import may explicitly persist these extensions before writing.

### Equipment stored once (layout 28)

Every run and every n-1 result has the same equipment. Up to layout 27 each of them repeated its id (64 characters),
name, class and path. Since layout 28 these are stored once and referred to by integer keys:

| Table | One row per | Read and written as |
|---|---|---|
| `equipment` | piece of equipment: `key`, `id`, `name`, `class_name`, `path`. Another name or path under the same id is another row, so a run keeps what it was saved with | – |
| `run_keys`, `result_keys` | run, native result: its short `key`. A trigger adds the row, it is deleted with its run or result | – |
| `metric_names`, `quantities` | metric; PowerFactory variable with metric and unit | – |
| `run_equipment` | equipment of a run, with its `type` | `analysis_elements` |
| `run_series` | time series of a run; `id` is the `series_id` of the values | `analysis_series` |
| `run_limits` | limits of an element for a metric in a run | `element_limits` |
| `result_equipment` | recorded column of a native result | `result_columns` |

The names on the right are **views** with the same columns as the earlier tables. Triggers accept `INSERT` and `DELETE`
on them. `UPDATE` is not possible, and there is no `rowid`: take the id of a new series from
`metadata.next_series_id`. In a `LEFT JOIN`, choose the rows of such a view by run or result first (a subquery or CTE);
joined directly, SQLite builds the whole view. The definitions are in `backend/app/analysis/metadata.py` and
`migrations/002_analysis.sql`.

- **An earlier file keeps its four tables**, also when it is written again: its layout number becomes 28, but it does
  not get smaller. Every reader works with both forms.
- **A dashboard before layout 28 is not made for a new file.** Update dashboard and PowerFactory script together.
- After an import SQLite measures these tables (`ANALYZE`, under a second), not the value tables; a new file starts with typical figures,
  because without any the first import would look up each element by reading the whole run.
- Equipment that no run or result refers to any more stays in `equipment`.

To store an earlier file in the new form, copy it:

```
backend/.venv/bin/python scripts/compact_database.py <results.sqlite3> <new.sqlite3>
```

The source and its `.values` folder are only read. The script compares row counts, the content of the four tables and
the checksum of every value file, and the new file appears only when all of it matches. It needs space for a second copy.

| Measured | Tables (layout 27) | Shared equipment (layout 28) |
|---|---|---|
| the four tables, 30,000 elements, 7 QDS runs, 12 n-1 results | 465 MB | about 50 MB |
| that demo file, copied (it also holds 835 MB n-1 cells from before layout 27) | 1,448 MB | 1,107 MB |
| new import: 5,000 branches, 6 cases (synthetic) | 215 MB, 96 s | 98 MB, 98 s |

### n-1 results (layout 27)

Each n-1 or (n-1)' result has one Parquet file `<database>.values/<result id>.parquet`, sorted by column, contingency
and time, read-only, with its SHA-256 in `sweep_values`:

| Column | Meaning |
|---|---|
| `column_id` | the recorded quantity (`result_columns`); −1 in rows that only say that a contingency was calculated |
| `contingency_id` | the contingency; empty in a row that says that a column was not recorded at that time |
| `t` | study time, epoch seconds UTC |
| `value` | the value, NULL when there is none |
| `code` | what PowerFactory returned for the cell, NULL when unknown |
| `state` | `value`, `not_converged`, `missing_column`, `read_error` or `invalid` |

What is **not** in the file is an answer, too. In this order: no row −1 for the contingency at that time: it was not
calculated (`missing_row`). Row −1 with `not_converged`: no solution, no value. A `missing_column` row: not recorded.
Otherwise the value lies inside PowerFactory's recording limits (`not_recorded`). The dashboard's readers in
`sweeps.py` apply this order; do not read a missing cell as "no violation" without it.

Three summaries are written in the same transaction, so that no view aggregates cells it does not need:

| Table | One row per | Answers |
|---|---|---|
| `n1_times` | study time and metric | When is it tight, how much is affected, what did not converge? |
| `n1_columns` | element and metric | Which elements are worst, how often beyond a limit? |
| `n1_pairs` | contingency and overloaded branch | Which contingency overloads which branch? |

The metadata of the result (`assessment_results.metadata`) say how it was calculated and what it covers: `method`,
`only_critical`, `screening`, `requested_times`, `calculated_times`, `missing_times`, `left_out_times` (left out on
purpose by the method), `uncalculated_times`, `cut_off`, `retried`, `calculated_loadflows`, `not_converged_loadflows`,
`unreadable_cells`, `unresolved_rows`.

Results imported before layout 27 stay as they are, in `result_values`, `result_pairs`, `result_time_columns` and
`n1_hourly`. Every view reads both forms; only the course over the study time needs a new import. An older dashboard
cannot read a file of layout 27.

### Native terminals (layout 25)

`element_terminals` records each monitored element's actual native cubicle terminal: `assessment_id`,
`element_id`, `terminal` (`bus1`, `bus2`, `bushv`, `busmv`, `buslv`), `bus_id`, `bus_name`, `bus_path` and the
terminal's own `nominal_kv` (NULL when unknown). The key is analysis + element + terminal. `bus_id` uses the same
project/path identity as `elements`, but a referenced bus may be outside the monitored equipment selection.
These are structural native connections, not an assertion that a switch is closed. The PowerFactory script does
not write them; opening a file never fills or guesses them. Layout-24 archives remain valid without this optional table.

### Table names (layout 26)

Up to layout 25 the tables carried the prefix of the software that wrote them. Since layout 26 they do not:

| Up to layout 25 | Since layout 26 |
|---|---|
| `gl_…` and `pf_…` | the same name without the prefix, for example `gl_elements` → `elements`, `pf_run_values` → `run_values` |
| `rd_imports`, `rd_hours`, `rd_reference_hours` | `redispatch_imports`, `redispatch_hours`, `redispatch_reference_hours` |
| `gl_columns`, `gl_times`, `gl_time_columns`, `gl_values` | `result_columns`, `result_times`, `result_time_columns`, `result_values` |
| `gl_pairs`, `gl_results` | `result_pairs`, `assessment_results` |
| `pf_jobs`, `pf_catalog`, `pf_progress` | `calculation_jobs`, `study_catalog`, `calculation_progress` |

The full list is `RENAMED` in `backend/app/simulation/names.py`.

- **Viewing an older file** changes nothing: the connection reads it under the current names through TEMP views.
- **The first write** (a PowerFactory run on the file, or an import through the API) renames its tables and indexes
  in one transaction and keeps every row. Back the file and its `.values` folder up before that.
- **Older dashboard versions cannot read a new or renamed file.** Update dashboard and PowerFactory script together.
- Archives written earlier still restore, and earlier `*.pf_element_limits.parquet` sidecars are still found.
- Your own SQL queries against a renamed file need the new names.

### Time summary (layout 11)

`run_times` holds per QDS run and time the highest branch loading (`loading_max`), how many branches exceed their
limit (`loading_over`), the lowest and highest node voltage (`voltage_min`, `voltage_max`) and how many nodes leave
their band (`voltage_outside`), with the limits of `element_limits`. The bridge writes it while it imports the run
(about 1 s per run of 660 series over a year); the time-point view reads it by key. For runs imported before layout 11
the dashboard aggregates the same figures from the stored values once (a few seconds) and keeps them in memory.

### Areas (layout 13)

`area_times` holds per QDS run, area (grid) and time the summed active power of loads, generators and external
grids (NULL when the area has no such element recorded) and how many of its series had no valid value;
`area_flows` the summed active power of the branches between two areas, positive from `from_area` to `to_area`.
`branch_ends` records the grids at both ends of every branch, read from its terminals at import. The bridge writes
all three while it imports a run, only for what PowerFactory recorded; see [AREAS.md](AREAS.md).

Layout 12 adds the index `analysis_elements_name (run_id, name)` for the equipment list in name order and the
switched-off equipment of a scenario (100,000 elements: from 970 ms to 1.5 ms for the scenario index).

`result_columns_element (result_id, element_id, metric, column_id)` finds the columns of one element in a result; since
layout 28 it is an index of `result_equipment`. The n-1 comparison of whole sweeps no longer depends on it: it reads the
columns of the reference sweep once (30,000 elements: 0.05 s; before, without the index, not finished within 40 s). A new
database gets it with its tables and every import creates it; an existing database is **not** changed by being opened. To add it there (81 MB, 0.5 s for that database; no result,
table or layout number changes, `DROP INDEX result_columns_element` removes it):

```
backend/.venv/bin/python scripts/add_indexes.py <database.sqlite3>            # report only
backend/.venv/bin/python scripts/add_indexes.py <database.sqlite3> --apply    # create, under the import lock
```

An import prepares the evaluation of every scenario (`scenario_cells`). One prepared by an earlier program version is not
used; the dashboard then calculates it again after every start (30,000 elements: 7 s per scenario). To prepare it again
(results are not changed):

```
backend/.venv/bin/python scripts/refresh_summaries.py <database.sqlite3>            # report only
backend/.venv/bin/python scripts/refresh_summaries.py <database.sqlite3> --apply    # store, under the import lock
```

`<database>.checked.json` beside the database keeps what the scan of every value file found, by the SHA-256 of the file, so
that the next start need not read all values again. The checksums themselves are calculated at every start: a changed file
is scanned again and reported. The file is only a shortcut and can be deleted; a backup does not need it.

### States

Every value the API cannot give as a number carries a state from one versioned catalogue
(`backend/app/simulation/states.py`, `GET /api/simulation/states`): cell states such as `invalid_or_missing`
and `de_energised` (both NULL in `analysis_values`), `not_recorded` (n-1, PowerFactory code 3), `missing_row`, `missing_column`, `invalid`,
`read_error`; element state `outaged`; result, case and analysis states. A missing value is never 0.

### Identifiers

| Identifier | Built from | Stable across |
|---|---|---|
| element `id` | SHA-256 of `<project path>|<element path>` | all runs and calculations of one project; renaming or moving the element in PowerFactory starts a new identity. The CGMES mRID (`elements.mrid`) is kept beside it and links the element to its asset (below) |
| outage id | SHA-256 of the planned outage's PowerFactory path | all calculations |
| `outage_key` | the sorted outage ids of a scenario, comma-separated | scenarios with the same outages |
| run `id` | random per stored run (REF and every case); a scenario is `<assessment id>-<case id>` | – |

### Identity across analyses (layout 24)

`assets` is a piece of equipment independent of any analysis; `element_assets` says which asset each element
of an analysis is (`app/simulation/assets.py`, written when an import completes). `match` records the evidence:

| match | Meaning |
|---|---|
| `mrid` | same mRID as an asset seen before; the only confirmed match (renaming and moving are recognised) |
| `element` | same element id (project and object path), not confirmed by an mRID |
| `new` | first sighting |
| `ambiguous` | several elements of the analysis carry this mRID, so it is used for none of them |

An element with another mRID at a known path is another asset. Names are never used. Analyses imported before layout
24 have no links and are not back-filled. `element_id` stays the key of all results; no view reads the asset tables
yet.

### Consistency check

```
backend/.venv/bin/python scripts/check_database.py <database.sqlite3> [--quick] [--json]
```

Reads only. It runs SQLite's `quick_check` and `foreign_key_check`, follows the references the schema does not
declare (results to runs, n-1 summaries to columns and contingencies, map links, asset links), reports incomplete
analyses and repeated mRIDs, warns about a missing index, and verifies every value file against `run_values` (present, size, SHA-256, row
count) and lists files no run refers to. Exit code 1 when there are errors. `--quick` skips the checksums.

The grid (ElmNet) of an element is the folder name before `.ElmNet` in its `path`
(`…\D7 Grid.ElmNet\L1.ElmLne` → `D7 Grid`); the views below provide it as the column `grid`.

## Why it is built this way

Almost all of the file is `analysis_values`: about 455 series × 8,760 hours × 21 runs ≈ 84 million
values for a year. Each value is therefore stored as three numbers only, in key order:

- `analysis_series` gives every series a short integer key; the long text identifiers (run, metric,
  64-character element hash) are stored once per series instead of once per value.
- Times are epoch seconds (an integer), not text.
- `analysis_values` is a `WITHOUT ROWID` table: the table *is* its key order, so one series is one
  contiguous range on disk and no second copy of the key exists.

Measured with 7.1 million values (455 series × 744 hours × 21 runs):

| | schema 1 | schema 2 |
|---|---|---|
| file size | 3,069 MB (430 bytes per value) | **179 MB (25 bytes per value)** |
| scenario list / equipment dropdown | 1,000 ms (read every stored value) | **< 1 ms** |
| loading statistics of one run (core of the key figures) | 95 ms | **48 ms** |
| one time series (SQL) | 0.26 ms | 0.20 ms |
| saving one scenario (338,000 values) | – | 0.44 s |
| dashboard request while the script saves | waited for the write lock (up to 30 s) | **answers at once** |

Opening the file never writes: the schema is set up once per file (tracked in `PRAGMA user_version`).

## Reading the results with other tools

The file can be read while the dashboard runs. Open it **read-only**, never write to it by hand.

### Views

| View | One row per | Use |
|---|---|---|
| `v_scenarios` | scenario | name, outages, the ids of its REF and OUTAGE run |
| `v_planned_outages` | planned outage of the last run | name, equipment, window in UTC, whether it lies in the simulated period |
| `v_elements` | element of a run | name, class, type, grid, path |
| `v_series` | time series | run, metric, unit, element, grid |
| `v_runs` | calculated run | run, `case_kind`, `status` (`completed`, `not_converged`, `incomplete`), `note`, number of linked scenarios (0: a REF saved before its scenarios) |
| `v_run_storage` | run | storage format, relative Parquet path, row count, bytes and SHA-256; NULL file fields for SQLite |
| `v_samples` | SQLite value only | scenario (NULL for a REF no scenario links to yet), `case_kind` (REF/OUTAGE), element, grid, metric, unit, `timestamp_utc`, `epoch`, `value` |
| `v_lodf` | LODF value | scenario, element, grid, `lodf`, `p_pre`, `p_post` |
| `v_lodf_undefined` | scenario without LODF | scenario, reason |

Filter `v_samples` at least by scenario and element (or metric). It holds the values stored in SQLite only; the
values of runs in `run_values` are Parquet files any Parquet reader opens (DuckDB, pandas, Power BI, Excel via
Power Query), with `series_id` joining `analysis_series`.

### Complete access across SQLite and Parquet (layout 15)

`v_samples` cannot read Parquet through SQLite. Use the common `values.query()` / `values.iter_query()` for SQL
on one run, or `values.iter_samples()` for the complete named sample stream, including mixed databases.
`iter_samples` yields the same columns and scenario multiplicity as `v_samples`: shared REF runs appear for each
linked scenario, while an unlinked run has NULL scenario and case kind REF. Do not sum shared references across
scenarios as independent measurements. NULL values remain NULL. Filter by run/scenario and `[start, end)` UTC
epoch seconds. Batches bound Python output memory; a sorted DuckDB query may still use its own working memory.

```sh
backend/.venv/bin/python scripts/read_values.py /absolute/results.sqlite3 --format csv > samples.csv
backend/.venv/bin/python scripts/read_values.py /absolute/results.sqlite3 --run RUN_ID --start 1767225600 --end 1767312000 --format jsonl
```

The CLI opens a read-only SQLite transaction for a consistent snapshot. CSV uses an empty value field for NULL;
JSON Lines uses `null`. It never creates a database or writes a second value store.

```python
import sqlite3
from contextlib import closing
from app.simulation.values import iter_samples

with closing(sqlite3.connect('file:/absolute/results.sqlite3?mode=ro', uri=True)) as db:
    db.execute('BEGIN')
    for sample in iter_samples(db, scenario_id='SCENARIO_ID', batch_size=16384):
        consume(sample)  # stream to the consumer; avoid list(...) for large exports
```

The following SQL/pandas examples query **SQLite values only**. Check `v_run_storage` first or use the complete
CLI above for new imports. Layout 14 → 15 adds the storage view without moving or rewriting values. Analysis
schema and result contract remain at version 2. Redispatch deliveries use their own tables.

### Examples (SQL)

```sql
-- all scenarios with their outages
SELECT scenario, outage_ids, created_at FROM v_scenarios ORDER BY created_at;

-- REF and OUTAGE loading of one line in one scenario
SELECT case_kind, timestamp_utc, value FROM v_samples
WHERE scenario = 'NE_L1' AND element = 'Line A' AND metric = 'loading'
ORDER BY timestamp_utc, case_kind;

-- highest loading per element of one grid in one scenario
SELECT element, MAX(value) AS max_loading FROM v_samples
WHERE scenario = 'NE_L1' AND case_kind = 'OUTAGE' AND grid = 'D7 Grid' AND metric = 'loading'
GROUP BY element ORDER BY max_loading DESC LIMIT 10;

-- the largest |LODF| per scenario
SELECT scenario, element, lodf FROM v_lodf l
WHERE abs(lodf) = (SELECT MAX(abs(lodf)) FROM v_lodf WHERE scenario = l.scenario);
```

### Python (pandas)

```python
import sqlite3, pandas as pd
db = sqlite3.connect("file:backend/data/outage-assessment.sqlite3?mode=ro", uri=True)  # from the project folder
df = pd.read_sql("SELECT case_kind, timestamp_utc, value FROM v_samples "
                 "WHERE scenario=? AND element=? AND metric='loading'", db, params=("NE_L1", "Line A"))
```

### sqlite3 command line, DB Browser for SQLite

`sqlite3 -readonly outage-assessment.sqlite3` or the portable *DB Browser for SQLite* (open with
"Read Only"). Both run without installation rights. Excel and Power BI need an SQLite ODBC driver,
which usually has to be installed by IT; the Python route above writes a CSV for Excel without one
(`df.to_csv("result.csv", index=False)`).

## Backup

Copying the SQLite file while the dashboard runs is not safe (WAL). Use
`sqlite3 outage-assessment.sqlite3 ".backup backup.sqlite3"`, or stop the dashboard first
(`scripts/stop-dashboard.cmd`) and copy the file. **Copy the folder `outage-assessment.values` as well** (as
`backup.values` beside the copy): its files are never changed once written, so a plain copy is consistent.

## Rebuilding

Results-schema compatibility and metadata-layout compatibility are separate:

- A file written by an earlier schema version is refused with a clear message, by the PowerFactory
  script before it calculates anything and by the dashboard.
- To start over: `scripts/stop-dashboard.cmd -DeleteDatabase` (stops the dashboard, then deletes the file after
  a confirmation), then run `start_assessment.py` in PowerFactory. It creates a new, empty file.
- When the schema changes, `SCHEMA_VERSION` in `backend/app/analysis/schema.py` is raised together
  with the schema file; views and bridge tables are versioned by `LAYOUT_VERSION` in
  `backend/app/simulation/store.py`. Opening and selecting a file use read adapters; controlled writes call `prepare_write`. No automatic layout migration runs on opening.

## Interrupted imports

The bridge owns `<database>.import.lock` using an OS file lock (Windows byte lock / Unix flock). The file stays
in place and records diagnostic owner details; an old file by itself does not mean an import is running. A second
import fails immediately with a retry message. Dashboard readers do not acquire this lock.

After the next importer acquires ownership it marks interrupted `importing` assessments as `failed`, marks
unstored cases `IMPORT FAILED`, and removes generated UUID/hash Parquet/sidecar/partial files absent from
`run_values`. Committed runs and unrelated files remain. Reimport the kept native results through the case
manager; this appends a new assessment and retains the partial earlier analysis for audit.

A raw file and sidecars become final before their SQLite commit. A crash can therefore leave orphan files, but
cannot publish a completed run before its files exist. Recovery is an explicit import operation, never a side
effect of a dashboard read. Use the same serialized owner for any future external importer. Network-share locking
and native Windows process termination remain acceptance checks; no multi-host writer guarantee is claimed.

Archive restore stages the database and `.values` folder, validates schema/checksums, raw series ownership,
duplicate keys, foreign keys and integrity, then publishes the folder before the database under the destination
import lock. Existing files/folders are refused. Handled failures remove the staged output. A hard process/power
failure may leave a hidden `.restore-*` staging folder or a destination `.values` folder without a database;
inspect/remove that orphan folder before retrying the same restore destination. Existing databases are never
overwritten.


Layout 16 adds `evaluations(assessment_id, case_id, payload)` for original 8.2 source verdicts,
n-0 episodes with locations, and n-1 statistics. Analysis schema remains 2; the native result contract is 3.
Existing layouts upgrade without rewriting values. Archives include evaluations; older contract-2 archives
remain restorable without this optional table. Original evaluation status is separate from native import
success: `evaluating` blocks archiving until the assessment becomes `complete`.


Layout 17 / native result contract 4 adds `unresolved_rows(result_id,t,row_index,diagnostic,cells)`.
These are native contingency rows with unreadable identities, kept independently from identified
`contingencies` and the cells of the result. Their native result has status `incomplete` and metadata
`unresolved_rows`; the original n-1 evaluation stays NOT EVALUATED. Archives include the diagnostic rows;
contract-2/3 archives without this optional table remain compatible. Names of complete calculations are
stored in `assessments.configuration.analysis_name` and exposed as `name` by the analysis APIs.

## Optional numeric transfer and bounded caches

See [the production data path and measurements](PERFORMANCE_ARCHITECTURE.md) and the [numeric protocol](NUMERIC_API.md). The numerical API is versioned independently of the database layout.
