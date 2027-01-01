# Where the PowerFactory code comes from

## The calculation is a copy, never edited here

`powerfactory/outage_assessment/` is an unmodified copy of the package `outage_assessment` of GridLensAssessment
(`outage-assessment/outage_assessment`). That repository decides how the case manager works, how QDS and contingency
analysis are calculated, how settings are restored and which limits apply. `outage_assessment.manifest.json` names the
version and the SHA-256 of every copied file.

```bash
python3 scripts/sync_calculation.py           # take over the current state of GridLensAssessment
python3 scripts/sync_calculation.py --check   # is the copy unmodified and current?
```

Change the calculation in GridLensAssessment, run its tests, then sync. `backend/tests/test_calculation_copy.py` fails
when a file of the copy was edited. After a sync run the backend tests: `test_gridlens_dashboard.py` and
`test_native_sweeps.py` drive the copied package against PowerFactory stand-ins.

## What belongs to the dashboard

| File | Task |
|---|---|
| `start_assessment.py` | Entry for ComPython: preflight, dashboard server, case manager, calculation, import |
| `export_results.py` | Entry for the package itself: its option *Export to dashboard* calls `export()` here; before that, `default_database()` and `describe_database()` tell its case manager which file it would be and what is in it |
| `gridlens_dashboard.py` | Reads the kept native results after the restoration and stores them |
| `native_rows.py` | Reads n-1 results and keeps rows whose contingency PowerFactory does not name clearly |
| `restore_journal.py` | Writes down every setting before it is changed, so a run PowerFactory did not survive can be undone |
| `gridlens_runtime.py` | The names of the package the files above use, in one place |
| `check_n1_results.py` | Read-only diagnosis of kept n-1 results and their import |
| `first_run.py` | Setup from inside PowerFactory |

The package offers three places to attach to: `result_consumer` (called with the native results after the verified
restoration, instead of the evaluation and the reports), `StateGuard.watcher` (told about every setting before it is
written and after it is restored; the journal uses it) and the recorded variables of `for_database`, which add active
power, reactive power and current to the QDS.

## Rules of the import

- Convergence comes from PowerFactory's flags only: `b:noconv` in the QDS, `b:inoconv` in the contingency analysis. A
  missing flag means unknown. The values of a step or contingency without a solution are never stored as numbers.
- A missing value stays missing. It never becomes 0.
- In an n-1 result, row 0 is the base case and PowerFactory repeats the last contingency in a trailing row. Neither is a
  contingency of its own.
- A row without a clear contingency is stored in `unresolved_rows` with what PowerFactory returned; the result is
  marked incomplete. Row numbers and names are never taken as an identity.
- The `retry` of contingencies that did not converge and the runs added after a screening are merged by the package's
  own functions.
- Internal nodes (`ElmTerm.iUsage` = 2) are not monitored, as in the package.
- Results are neither shortened nor limited in size.

## Verified and open

The tests run the real package against stand-ins for the PowerFactory objects. A run in PowerFactory 2026 on Windows
with this version is still open; `TODO.md` lists what to look at.

The dashboard components originate from `DashB/Api-main/frontend`, commit
`6134be87e2dd3629510cbbf10d054cec68dc3a53`.
