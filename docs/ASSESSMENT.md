# Multi-Source Intelligence Dashboard assessment and evaluation across all scenarios

## Views added in phase 3

- **Network at a time** (follows the chosen scenario): per time the worst value of the scenario against REF and
  the number of elements beyond their limit, the most critical times, and for one time every element with REF,
  scenario value and change (CSV) plus the restore package of that time.
- **Asset**: one element across every scenario of the analysis, its n-1 extremes per case and its course against
  REF (CSV).
- **Restore package**: a JSON hand-over for PowerFactory (analysis, run, case, planned and background outages with
  paths and windows, settings, native result objects, optional time). Its `limitations` list what is not recorded;
  rebuilding is PowerFactory's job.
- Header: **Voltage level** filter (nominal kV of the master data), **Copy link** (pins analysis, grid and level as
  `?analysis=…&grid=…&kv=…`). Every chart offers a PNG download; the detail table, the equipment lists of the network state matrix, the time point and the asset view
  a CSV download.

## Limits, large analyses, bookmarks (phase 3b)

- **Limits** (header): the thresholds of this evaluation (loading bands, voltage band and margin, thermal reserve,
  aggravation) form a versioned criteria profile of the results database (`<database>.criteria.json`,
  `GET/POST /api/simulation/criteria`): every save is a new immutable version with name and time, an earlier version
  can be made active again (a value that was only the default of its time follows the default of today), and every browser that opens the database uses the active version (the button shows it,
  e.g. *Limits · v3*). A server that does not allow changes keeps them in the browser only and says so. Defaults stay in `frontend/src/config/`. The hours above the limit in the n-1 charts and the counts of the time-point view use the limits set
  for the run in PowerFactory instead.
- **Large analyses** (more than 5,000 elements per scenario): only the relevant elements are listed, with a note
  saying how many of how many; verdicts and key figures are complete.
- **Equipment field**: up to 2,000 elements it is loaded whole; a larger run is searched on the server as you type.
- **Bookmarks** (header): named views (analysis pinned, grid, voltage level, scenario), each a link; the list can be
  saved to a file and read back. The address bar always holds the current view.
- **Time course**: longer than 2,000 times it comes as the worst value per interval, at the real time of the worst
  value; the critical times are always ranked at full resolution.

## Where the results come from

The PowerFactory script runs the case manager and calculation of the package `outage_assessment` and imports the kept native results
case by case; see [GRIDLENS.md](GRIDLENS.md). Everything below works **read-only** on that database, on the
scenarios of **one analysis** (the *Analysis* field in the header; default: the newest import). Each scenario is
evaluated with the outage windows and equipment of its own import.

## Reading order

The navigation and the page follow the path of an assessment:

| Section | Question |
|---|---|
| Scenario catalogue | Which scenarios, outages, windows and calculation states are there? |
| Assessment overview | What verdicts, extremes and calculation context apply; network state matrix and verdict per grid |
| Outage analysis | Key figures of the chosen scenario |
| Loading analysis | Verdict per scenario with its statements, distribution over the period, change against REF, which elements |
| Scenario comparison | Matrix, ranked charts and the detail table of the comparison cases |
| Voltage | Which busbar leaves the band? |
| Matrix | Which equipment is loaded how much in which scenario? |
| Scenario comparison | Ranked loading, overload duration and loading change for the chosen comparison cases, with a configurable limit per plot |
| Detail table | Every number, sortable |

The **Grid** dropdown in the filter bar restricts the whole page to one PowerFactory grid (ElmNet),
e.g. *D7 Grid*: the equipment dropdown, key figures, verdicts, distributions, voltage, matrix, charts,
detail table and the added scenario charts. The grid of an element comes from its stored PowerFactory
path, so it works for databases written before the filter existed. The choice is remembered per browser.

Heavy sections load only when they come close to the viewport (see "Large databases").
Explanations are off by default; open them per card with **i** or for everything with
**Explanations**.

## Global filters

The header's **Grid** and **Voltage level** (and the toolbar's **Time range**) apply to every view and chart; each
is part of the address, so a link or bookmark keeps them. **Equipment**, **Measurement** and **Add** are in the
header of every workspace; added time series are drawn under **Charts** (elsewhere a chip offers "Show in Charts").

| View | Grid | Voltage level |
|---|---|---|
| Assessment, matrix, comparison, detail table, scenario charts of **Add chart** | yes | yes |
| Network at a time, network map (elements outside are greyed) | yes | yes |
| n-1 review and n-1 charts | the overloaded branch lies there (the failing one may lie anywhere) | yes |
| Compare A against B (elements) | yes | yes |
| Equipment list of the header, asset view | yes | yes |

## Adding charts

**Add chart** offers the charts that make sense for the exported signals: loading (L), voltage (U), and where the
result file records them active power (P), reactive power (Q) and current (I):

- **Scenario evaluation** (no selected signals needed): highest loading, overload duration, change of
  loading, **LODF per line of one outage** (zoomable), LODF and change (zoomable), **voltage per busbar** and **voltage change (ΔU)**.
- **n-1 contingencies** (no selected signals needed): **n-1: before → after per branch** — one row per pair
  "branch overloaded ← contingency that causes it", the loading before the contingency (hollow dot) and after it
  (coloured by band), worst first; **n-1: contingency → overloaded branches (Sankey)** — the failing branches on the
  left, the branches they overload on the right, the width the hours above the limit or the highest loading above
  it. Both choose on the chart: the scenario, *during the maintenance* ((n-1)', before = the planning case) or
  *without maintenance* (n-1, before = REF), and the worst 10, 25 or 50 pairs; the time range of the toolbar
  applies, the tooltip gives both loadings, the time of the highest one and the hours above the limit.
- **Time series, distribution, limits:** time series overlay, aggregated trend, rolling mean, anomaly
  score, histogram, boxplot, duration curve, threshold exceedance, multi-level threshold lines,
  voltage compliance.
- **Correlation:** correlation scatter (Pearson, Spearman, Kendall), colour-coded scatter, 3D scatter
  and correlation matrix.

Options of the scenario evaluation charts:

- **Selection:** *Automatic* shows the most conspicuous N (5 to 30). *Selected* shows exactly the chosen
  equipment (or busbars) from a searchable list, one group per equipment item with one bar per
  scenario. The **scenarios** can be narrowed as well (codes S01, S02 … stay those of the full list).
  The type (all, lines, transformers) filters line and transformer charts.
- **Voltage:** bars start at the nominal voltage 1.000 p.u. and go left and right, the band 0.90 and
  1.10 is drawn; ΔU is the change against REF on the side closer to the band.
- The cards share their data with the summary, load nothing twice, follow new scenarios by themselves
  and are saved with the view.

All templates are registered in `frontend/src/components/charts/chartTemplates.ts`.

## Definitions

- **Scenario value:** maximum OUTAGE loading in the outage window of the scenario.
- **Base:** maximum REF loading over the whole period.
- **Δ loading (at the same time):** the coincident change OUTAGE(t) − REF(t) of largest magnitude inside the outage
  windows, in percentage points (pp), from the stored values of both runs; only time steps where both have a value
  count (`delta`, its time `delta_time`, the largest increase `delta_up`, the compared steps `delta_pairs`).
- **Difference of maxima:** scenario value minus the REF maximum in the same windows (`maxima_delta`); the two maxima
  may lie at different times, so it is printed apart and never called a change.
  Example: REF 55, 105, 60, 75, 60 and the case 60, 95, 110, 85, 65 % give a difference of maxima of +5 pp, at the same
  time +50 pp at most and −10 pp at least.
- **Overload rate:** time above 100 % in the worst scenario, relative to the **simulation period**
  (not to the number of scenarios).
- **Excess:** `max(loading − 100 %, 0)` in pp; sum, maximum and mean are in the table.
- **Cause** against REF at every time step in the outage windows, with the rules and tolerances of the calculation
  package (`backend/tests/test_assessment_equality.py` compares both): *caused* (above 100 % at a time step at which REF is
  not, and REF is above it at no time of the period), *aggravated* (at the same time step more than 0.1 pp above an
  overload of REF, or a new overload of a branch REF overloads at another time), *already in REF* (not more than 0.1 pp
  higher at any time step), *unknown* (REF has no value at that time: the violation stands, its cause cannot be told; a
  missing REF value is never read as "caused"). The most severe of them counts. For busbars the same holds for each end of
  the band with 0.001 p.u.: an overvoltage is new beside an undervoltage in REF.
- **Without voltage:** a busbar below 0.1 p.u., or without a number, at a converged time step at which REF has a voltage. A
  finding of its own with its hours (`deenergised_hours`); such a time step is no undervoltage, counts in no voltage figure
  and does not make the run incomplete.
- Equipment switched off in a scenario is not assessed while it is off. During the other outages of the scenario it is back
  in service and counts like any other equipment; its loading, REF and Δ come from these time steps. "OFF" is equipment
  without load at every time step of the outage windows. The n-1 comparison leaves the same times out, in both sweeps.
  Distributions leave the equipment out for the whole scenario.

## Assessment

All equipment is assessed: lines and transformers by loading, busbars by voltage.

| Verdict | Criterion |
|---|---|
| Not permissible | overload or voltage violation caused or aggravated by the outage |
| Conditionally permissible | no new violation, but busbars without voltage because of the outage, load > 100 % already in REF, reserve < 5 pp, warning range ≥ 80 % newly reached or voltage closer than 0.01 p.u. to a limit |
| Permissible | otherwise, with highest loading and reserve, and only when PowerFactory's own convergence flag (`b:noconv`) confirms that REF and OUTAGE converged at every time step |
| Not assessable | no result values; a violation, or a loading ≥ 80 %, without a REF value (cause unknown) and nothing else decisive; or convergence not confirmed by PowerFactory (no quality record, no `b:noconv` flag, non-converged or missing steps) |

Reserve and warning-range findings count only as outage effects when REF has a value: a loading of 97 % without REF
is reported as known high load of unknown origin, not as "reserve < 5 pp because of the outage". Violations caused
by the outage stay "Not permissible" whatever the data quality.

The verdict is a decision aid according to these criteria, not an approval. The type filter
(All / Lines / Transformers) only narrows the comparison plots, matrix and table.

**Voltage:** the band is central, **0.90 to 1.10 p.u.**, and applies to all results stored in p.u.
Results in kV are judged against the limits stored with them; without limits no violation is derived.

## LODF

The dashboard shows line outage distribution factors (|LODF|, notable from 0.3) when the table `lodf` holds
them, and the reason per scenario from `lodf_undefined`. The current PowerFactory workflow calculates no LODF,
so both tables stay empty and the LODF parts of the dashboard show "not calculated".

## Large databases

The server reads only what is asked for, and the frontend asks only for what becomes visible.

Series and analyses (`/timeseries/...`, `/analytics/...`) are handled as epoch seconds and numbers, not as one datetime and
dictionary per value, and are sent without a second encoding pass: a year at 15 minutes (35 040 values) takes about
0.1 s per series, the duration curve, box plot and overload analysis 0.02-0.03 s.

1. `GET /across-scenarios/index` returns scenarios and outages **without reading samples**.
2. The frontend then fetches `GET /across-scenarios/cells?ids=…` in growing groups (3, 6, 12, then 24 scenarios,
   two groups at a time): the first verdicts appear quickly, and the summary is evaluated once per group instead
   of once per scenario. The scenarios appear in a fixed order, the codes S01, S02 … stay stable, and the first
   verdicts are there before the end. A progress bar shows the state.
3. Per scenario two grouped SQL passes over the loading series (REF and OUTAGE) plus a few for voltage
   are enough. The result is cached in the server; saved scenarios never change, so a refresh only
   loads new scenarios.
4. Sections below the assessment (details, distributions, voltage, matrix, charts, table) mount only
   when they come close to the viewport or the navigation jumps to them. Only then are their code and
   data loaded.
5. Matrix and table first show the most conspicuous equipment and page on. Above 60 rows (all equipment of a large
   grid, many busbars, a long detail table) only the rows around the visible part are rendered; the browser's page
   search then finds only those rows, the table filters find all of them.
6. Distributions are cached in the server as well; the same filter again reads nothing. The status of the PowerFactory
   script (`/outage-management`, asked every 3 s) carries an ETag: unchanged, the server answers with an empty 304.

Not measured: behaviour with millions of rows per run on the real PC. The split is prepared for it;
please check timings there.

## API (read-only)

| Path | Content |
|---|---|
| `GET /api/simulation/analyses` | every analysis (import) of the file, newest first, and the default one |
| `GET /api/simulation/states` | the versioned catalogue of result states |
| `GET /api/simulation/voltage-levels?analysis=` | nominal voltages of the analysis with their element count |
| `GET /api/simulation/scenarios/{id}/times?points=2000` | per time (or per interval, when longer) the extremes and violation counts of REF and the scenario; the most critical times |
| `GET /api/simulation/facilities/{run}/components?q=&grid=&kv=&limit=` | elements of a run, filtered and limited; `X-Total-Count` gives all matches |
| `GET /api/simulation/scenarios/{id}/snapshot?t=&metric=&limit=&offset=&grid=&kv=` | every element at one time against REF, most critical first, in pages |
| `GET /api/simulation/scenarios/{id}/restore-package?t=` | the facts PowerFactory needs to rebuild the scenario, with their limitations |
| `GET /api/simulation/assets/{element}?analysis=` | one element across the scenarios: master data, key figures, n-1 per case |
| `GET /api/simulation/across-scenarios/index?analysis=` | scenarios of one analysis (default: the newest), outages, period |
| `GET /api/simulation/across-scenarios/cells?ids=a&ids=b&over=…&warning=&band_lower=&band_upper=&margin=` | reduced values of up to 50 scenarios in one answer (`null` for an unknown one); a large scenario lists its relevant elements (`listing`) |
| `GET /api/simulation/across-scenarios/{id}/cells` | reduced values of one scenario (cached) |
| `GET /api/simulation/across-scenarios/quality-strip?analysis=` | the study period in up to 60 slices, each the worst state inside it (`ok`, `unknown`, `missing`, `failed`) and its heat (`heat`, 0..1: the share of its time steps with problems, missing values counting half; colours the data quality light from green to red), the number of time steps per state, the scenarios without PowerFactory's convergence flag and the planned outages that do not act as planned (`outage_findings`: `no_effect` = never off inside its window and nothing differs from REF, `persists` = its equipment stays off after the window, for `hours`) (ETag) |
| `GET /api/simulation/grids` | grids of the stored elements with their element count |
| `GET /api/simulation/across-scenarios` | everything together (index plus all scenarios) |
| `GET /api/simulation/outage-management` | catalog, jobs, saved scenarios and the script's progress (ETag, 304 when unchanged) |
| `GET /api/simulation/facilities`, `.../components`, `.../timeseries/...`, `.../analytics/...` | series and analyses for the signal charts |

The API has no write endpoints except switching the database (`POST /api/simulation/database`, only
while the server is not exposed to the network).

## Where to customise

| What | File |
|---|---|
| Loading bands, thresholds for patterns, weights of conspicuousness | `frontend/src/config/loadingBands.ts` |
| Assessment criteria, voltage band, reserve | `frontend/src/config/assessment.ts` |
| Assessment logic | `frontend/src/util/outageAssessment.ts` |
| Loading in parts | `frontend/src/hooks/useAcrossData.ts`, `frontend/src/util/across/acrossLoad.ts` |
| Aggregation, cache | `backend/app/simulation/across.py` |

## Distribution over the period

The **Loading** workspace shows, for REF and every scenario in the evaluation scope, a time-weighted histogram and the
cumulative duration curve (`GET /api/simulation/across-scenarios/distribution`), side by side or one below the other,
for loading (full range in %, overload beyond the limit in pp) or voltage (full range in p.u., distance below and above
the band of each busbar). Class width, range and the thresholds of the curve are set on the card and kept in the
browser.

- Counted on the server from every stored value (SQLite or the run's Parquet file through DuckDB), never from values
  reduced for a chart. The duration of a value is the time step of its run; several elements add up as element-hours.
- Classes are right-closed: (a, b] holds the values above a up to and including b; the first class holds everything up
  to the lower end, the last everything above the upper end, so the classes of a series sum to its time with a value.
- A point of a cumulative curve is the exact duration beyond the threshold, counted from the values, not from the
  classes. The area under the overload curve is the overload intensity (PP·h).
- Grid, voltage level, scenarios and time range of the evaluation apply; equipment a scenario switches off is not
  counted there. A value PowerFactory did not deliver adds nothing; the table under the charts gives the
  element-hours with and without a value per series and whether the classes sum to the time with a value.
- An answer for an older filter state is dropped; the card says while it updates.

## Network state matrix and verdict per grid

A click on a state or an arrow lists its equipment as a table: equipment, class, grid, kV, the value (or the two
compared values with their difference), the contingency and the finding. Every column sorts and filters, the search
covers equipment, grid and contingency, and **CSV** downloads all filtered rows. The *Detailed equipment table* with
all key figures across the scenarios stays under the scenario comparison.

- **Network state matrix** (Assessment, chosen scenario): n-0 (REF), n-0' (planning case), n-1 (REF with contingencies)
  and (n-1)' (planning case with contingencies), each assessed on its own (its equipment beyond the limit), and the four
  comparisons: n-0 → n-0' (caused or aggravated by the outage, without voltage, relieved), n-1 → (n-1)' (new or worse, better or
  resolved, each at the same contingency and study time; the most severe result of a branch counts, its row shows the pair
  with the highest loading of that kind; a pair without a result in one of the sweeps is listed as not comparable), n-0 → n-1 and n-0' → (n-1)' (critical only with a contingency). A click
  lists the equipment. The tables add, where a value exists: limit and exceedance, n-0 and n-0', the largest change at the same time step, hours above 100/110/120 %, overload intensity, LODF, for contingencies the time, the loading before it, the hours above the limit and the number of critical contingencies, and for busbars the voltage ranges. n-1 comes from `GET /api/simulation/scenarios/{id}/n1-states` (branches PowerFactory recorded
  above the recording limit, in the evaluation scope and time range); equipment the scenario switches off is no finding
  of it. A sweep that was not calculated reads "not calculated", never "within limits".
- **Verdict per grid and scenario** (Assessment): the same verdict as for the whole network, restricted to the branches
  and busbars of one grid; convergence and missing results concern the whole run and stay in every grid. The scope of
  the header is not changed by it.

## Time range of the evaluation

The time range of the toolbar applies to the whole evaluation, not only to time courses: the reduced values of every
scenario (`GET /api/simulation/across-scenarios/cells?…&start=…&end=…`) are formed inside it. The outage windows are
cut to the range; a scenario whose windows lie outside it has no window time step and therefore no value and no verdict
there; maxima, hours above the limits, intensities and the period cover only the range. Prepared cells of the import
apply only without a range. The range is a filter of the header next to grids, voltage levels and cases (*Time range
(UTC)*: from/to, the outage windows of every scenario as quick choices, *Whole period*); *Use as time range* in the
scenario catalogue sets it to one outage window and, pressed again, back to the whole period; *Evaluate everything*
resets it with the other filters. The timeline of the catalogue always shows the whole study period. While a new range is
evaluated the figures of the previous one stay on screen and are replaced in one step, never mixed. The redispatch costs
follow the same range (whole delivered hours).

## Intensity and coincident voltage change

- **Intensity** (detail table, column *Intensity PP·h*): sum of (loading − first limit) × hours over the time steps above
  it inside the outage windows, the largest over the scenarios, REF in the same windows in brackets (`window_intensity`,
  `ref_window_intensity`; `intensity` over the whole period).
- **ΔU** is the change at the same time step on the side closer to the band: the largest drop (`delta_down`) for the
  lower side, the largest rise (`delta_up`) for the upper side. The cause of a
  violation is decided per time step (see Definitions).

## Which elements: drill-down from the distribution

A click on a bar of a histogram or a point of a cumulative curve, or the button *Elements above 100 %* (voltage: *Below
the band*, *Above the band*), lists the elements behind it (`GET /api/simulation/across-scenarios/distribution/elements`):
name, PowerFactory element ID, grid, nominal voltage, in how many results (REF and scenarios) the element lies in that
class, and per result the hours there and the highest value. Elements that appear in several scenarios show how the
cases act together. Same scope, time range and switched-off equipment as the charts, so the hours of the listed elements
sum to the bar or the curve point. Searchable by name, ID or grid; CSV with the full IDs.

## Change against REF at the same time step

`GET /api/simulation/across-scenarios/change-distribution` (Loading workspace, card *Change against REF at the same time
step*): every element and time step inside the outage windows where REF and the case both have a value is one pair. The
histogram gives the element-hours per class of OUTAGE(t) − REF(t) (negative: relief, positive: worsening), the curves
the exact element-hours with a worsening above q and a relief below −q; the coverage gives the pairs against the case
values in the windows. Never the difference of two independently sorted duration curves.

## Technical verdict and redispatch cost

The redispatch workspace puts the technical verdict, the caused and aggravated findings and the overload intensity of
each scenario next to its known redispatch cost and the change against REF. They are never merged into one score: a
lower cost never makes a violation admissible, and the technical figures are from the network calculation before
redispatch.

## Data quality: expected time steps and n-1 coverage

*Result quality* counts per run the time steps the study expects (the analysis period on the run's grid, the period end
itself not expected), the steps without a row (before the first, between rows, after the last) and, as before, the
non-converged steps and steps with single missing series. A step without a row makes the result incomplete: no positive
verdict. Per scenario the n-1 and (n-1)' sweep show the study times calculated against requested, missing ones, cells
that could not be read and the recording limits (cells inside them are not recorded: OK only where the limit proves it).

The data quality light in the dashboard head shows the study period as a temperature map over all REF and OUTAGE runs:
red where PowerFactory flags a step as not converged (`b:noconv`), orange where values or rows are missing, green where
it converged, grey without the flag. A scenario without the flag is not counted as converged.
