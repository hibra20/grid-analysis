# Active runtime of the Multi-Source Intelligence Dashboard (version 8.2.0)

`gridlens_runtime.py` is `GridLensAssessment/outage-assessment/main_qt.py` (publisher 8.2.0,
PyQt6/PyQt5 case manager), source SHA-256 `29a41b791908145d3353e78f30310461df7b1b0216e68f51d9337598339425ea`.
Local integration changes are limited to `execute_outage_assessment`, calculation naming in
`empty_case_config` / `validate_case_config` / `CaseManagerDialog` / `obtain_case_request`, and native row
identity reading in `_read_n1_sub` via the added `contingency_row_object` helper. Calculation commands,
state restoration and engineering classification rules remain those of the source.

Result size limits are removed (user decision 2026-11-21: every result is needed): the source's
`MAX_RESULT_ROWS` (35,040), `MAX_RESULT_CELLS` (20 million per ElmRes) and `MAX_RUN_CELLS` (120 million per run)
no longer exist; `check_run_budget` only counts. The dashboard import streams one column at a time and is not
bounded by memory.

Taken over from the current `main_qt.py` (SHA-256 `089e8598e78afbba…`, user request 2026-11-22: "exactly as in
main_qt.py"), unchanged: `DEFAULT_VARIABLES`, `PARALLEL_OPTION`, `enable_parallel_computation`,
`selected_variables`, `class_wide_selection`, `_add_default_monitor`, `_delete_monitors`,
`ensure_default_variables`, `_pairs_text` and `restore_default_variables`, called at the same places as there:
before the first QDS the bound result object gets the default variables it does not select yet (one class-wide
IntMon per class: ElmLne/ElmTr2/ElmTr3 `c:loading`, ElmTerm `m:u`) and the ComStatsim option 'Parallel
computation' (`iEnableParal`) is switched on; step 5 removes the added variable sets again and the QDS guard puts
the option back with the QDS period. The rest of the newer source was not merged into this copy.

Local change (user request 2026-11-28): `DEFAULT_VARIABLES` additionally records P, Q and I
(`m:P:*`, `m:Q:*`, `m:I:*`) of lines (`bus1`), two- and three-winding transformers (`bushv`), loads, synchronous and
static generators, PV systems and external grids (`bus1`) in the QDS, one class-wide IntMon per class and variable,
removed again in step 5 like the others. They are recorded and stored, not assessed. n-1 results stay as before
(loading and voltage). Compared with loading and voltage only, a run records and imports considerably more columns.
Not yet verified on a real PowerFactory project.

Not converged time steps are excluded by the dashboard import (`gridlens_dashboard._read_qds`), as `main_qt.py`
read_qds excludes them from its evaluation: steps PowerFactory flags with `b:noconv` != 0 stay on the time axis but
every value of the step is stored as missing. They are never shown as numbers nor used in figures, verdicts, profiles
or maps; the run gets status `not_converged` with a note, and the result metadata lists `not_converged_times`. Unlike
`main_qt.py`, the import derives nothing from the values: a step without loading values that PowerFactory does not flag
is stored as a step with missing values, and without a `b:noconv` column the convergence of a run is unknown.

The dashboard handoff changes `execute_outage_assessment` in three places:

1. Optional `result_consumer` and `assessment_consumer` callbacks select dashboard mode and bypass IntReport.
2. After verified PowerFactory state restoration, the native bundle is passed to `result_consumer`, including
   `n0` and `n1_grid`. Import commits each native result independently and opens the browser on the first case.
3. Dashboard mode returns right after the import (user decision 2026-11-21): PowerFactory only calculates and
   exports the native results; the original evaluator (phase 2: value reading, reference application, case
   judgments) and `assessment_consumer` no longer run, so nothing is held in memory for an evaluation. The dashboard
   evaluates everything itself.

The case manager requires a name for the whole calculation before starting. It is saved as optional
`analysis_name` in the backwards-compatible case configuration and in each assessment's configuration JSON.
Existing imports without a name get a readable project/run fallback in the API; names do not change native
run stamps, case IDs, calculation fingerprints or engineering criteria.

`contingency_row_object` reads the native row-axis object explicitly, supports direct objects and status/value
pairs, and resolves exact stored object indices with `GetObj`. It accepts actual `ComOutage` identities;
row numbers, case labels and name order are never treated as contingency IDs. See the local
`PythonReference_en.pdf`, ElmRes.GetObjectValue/GetValue/GetObj, and the DIgSILENT result-reading FAQ.
Both the importer and evaluator use this helper. Unresolved rows stay in `unresolved_rows` with cells
and API diagnostics and mark the native result incomplete. When several rows at the same study time resolve
to the same identity, the importer stores all of them as unresolved and continues with the uniquely assigned rows.
The original n-1 evaluator reports unresolved and duplicate identities as NOT EVALUATED.

`gridlens_dashboard.py` imports native QDS/n-1/(n-1)' results and persists original judgments, n-0 episodes,
locations and n-1 statistics separately in `evaluations`. Tuple-keyed source counters use JSON
`{"entries": [{"key": [...], "value": ...}]}`; sets become sorted lists. Native PowerFactory handles and
large result value arrays are excluded. Browser assessment criteria remain separate from source judgments.

n-1-only runs use the source's own outage-window time grid, create dashboard scenario records without
inventing QDS runs, and appear in the source assessment panel with contingency extremes. QDS-dependent
profiles and before/after comparisons require actual QDS data.

The starter automatically runs setup with a Windows progress window when backend dependencies or frontend
assets are missing. Setup installs PyQt6 and matches PowerFactory's Python major/minor version so
the host can reuse the environment's PyQt/pyarrow packages. The starter
refuses a missing Qt binding before opening the manager rather than silently calculating saved cases.

Local change (2026-12-13): a run that PowerFactory does not survive can be undone. `RestoreJournal` appends every
value `StateGuard` is about to write, the added variable sets and the 'Planned Outages' option to
`<database>.restore.jsonl` before writing them, and drops each entry once it is restored.
`execute_outage_assessment` takes the file as `journal` and calls `restore_interrupted_run` before it reads
anything; a value changed by hand since then is left alone, objects of another project stay listed. Warnings
(`_warn`) replace silent handlers where a result copy, its mark, the grid list or a case manager error was lost
without a trace; a failing `Delete`/`Release` is reported once per step and run (`_cleanup`). After the import,
`_log_outage_findings` writes the dashboard's outage check (`quality.outage_findings`) into the output window.
Not yet verified on a real PowerFactory project.

Layout (2026-12-13): the code of `gridlens_runtime.py` is kept in `gridlens_parts/`, one file per subject. The file
itself holds `PUBLISHER_VERSION` and `PARTS` and runs the parts in that order in its own namespace, so imports,
globals and behaviour are those of one module. Joined in `PARTS` order the parts are the former single file (without
its docstring and version line), which is what to compare against `main_qt.py`. A new part is added to `PARTS` and to
`scripts/release_policy.py`. Ruff checks undefined names on the joined parts (`backend/tests/test_runtime_parts.py`).

The dashboard components originate from `DashB/Api-main/frontend`, commit
`6134be87e2dd3629510cbbf10d054cec68dc3a53`. The original source projects are not changed.

Native PowerFactory 2026 acceptance on Windows is still required, including Qt hosting, contingency
creation/reuse, outage windows and ElmRes timestamps.
