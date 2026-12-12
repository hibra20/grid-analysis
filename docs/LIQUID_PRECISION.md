# Liquid Precision and Scenario Intelligence

The Multi-Source Intelligence Dashboard keeps its local React/TypeScript, ECharts and SVG frontend and the existing
FastAPI, SQLite, Parquet and DuckDB data path. Liquid Precision adds shared optical
controls and a scenario investigation matrix in the main dashboard overview.
The former `/intelligence` route now opens that overview while preserving the calculation and filters. It does not run
calculations, change imported results or migrate a database when opened.

## Dashboard integration

The product is named **Multi-Source Intelligence Dashboard** in the header and throughout the interface; `gridlens` remains only in technical identifiers (modules, API routes, environment variables, release file names).
The matrix is the first evidence view in the main assessment overview, with the shared calculation,
network, time and calculation-status filters. It is also available for n-1-only analyses, which have
no QDS assessment rows. There is no separate Intelligence navigation entry. Map and Chart Studio
handoffs retain their selection, and map return links point to the overview.

`components/intelligence/ScenarioMatrix.tsx` owns matrix view state and uses the existing
`useAcrossData` cache. Scenario columns share available width and retain a minimum readable width
when horizontal scrolling is needed. Equipment labels and scenario headers stay pinned. Less frequent
controls open under **Ansicht & Vergleich**. Overlay layers sit above the persistent dashboard header.

`benchmarks/production/dashboard-integration-flow.js` checks old links, matrix width, filtering,
grouping, reference selection, CSV, keyboard focus, overlays and responsive views at 1920, 1200,
768 and 390 pixels. Its n-1-only and mixed-status regressions deliberately simulate scenario-index
responses against the isolated IEEE39 example backend; these cases are UI checks, not native
PowerFactory acceptance tests. `liquid-ui-flow.js` covers the native time-series, Chart Studio and
map handoff; the older sidebar persistence assumption in that flow is independent of this integration.

## Material and motion

The sidebar motion reference is an approximately 18-second, 352 × 560, 60-frame/s
portrait clip. The visible rail grows from roughly 40px to 176px in that recording,
with a separate round toggle, broad corner radii, a bright double rim, blurred
background colour and a moving selection lens. Opening appears to take about
0.3–0.5 seconds. These are visual estimates from frames, not instrumented timings.

The Multi-Source Intelligence Dashboard scales that geometry for desktop engineering use: a 68px rail, a 264px
expanded overlay and 104px reserved space. A 480ms CSS spring curve moves the shell
and selection lens. Expansion does not repeatedly resize the technical canvas.
The existing local network backgrounds supply the colours behind the glass.
The reference's brand, room scene, account and presence indicators are not application
data and are not included.

`components/liquid/LiquidGlass.tsx` provides shared surfaces, buttons, toolbars,
dialogs, tooltips and inspectors. `liquid-precision.css` defines light/dark optical
tokens, blur, inner reflections, contours and shadows. A small SVG displacement
filter acts only on an edge optical layer behind the content. Technical tables and
charts retain readable surfaces and the existing assessment palette.

Pointer highlights update CSS variables in one animation frame without React state
updates. Reduced motion disables decorative movement and pointer highlights; explicit
simulation playback remains under user control. Without backdrop-filter support the
surface becomes solid. High-contrast mode also uses solid surfaces. Native dialog
focus handling, Escape, visible focus rings and keyboard navigation remain available.
SVG backdrop-filter behaviour varies by browser; blur and contours provide the
fallback. Chromium is covered by the recorded browser checks; Safari and Firefox
still require visual verification on target systems.

## Data flow and state

```mermaid
flowchart LR
  PF[PowerFactory native results] --> Import[Existing import and validation]
  Import --> DB[SQLite metadata and summaries]
  Import --> Values[Parquet or historical SQLite values]
  DB --> Index[Scenario index and bounded summary pages]
  Index --> Matrix[Virtualized scenario matrix]
  Matrix --> Inspector[Lazy asset inspector]
  Values --> ExistingAPI[Existing views and time-series API]
  ExistingAPI --> Inspector
  Inspector --> Map[Existing Figma/SVG map and typed block cache]
  Inspector --> Charts[Existing Custom Charts and ECharts]
  Time[Shared UTC simulation selection] --> Inspector
  Time --> Map
  Time --> Charts
```

The central `WORKSPACES`, `NAVIGATION_GROUPS` and `PAGES` definitions supply the rail,
search and links. There is no second route registry. The rail stores its expanded
state locally; Cmd/Ctrl+K searches all analysis areas and Cmd/Ctrl+backslash toggles
the rail. Theme controls share the existing persisted theme, including system mode.

The matrix reads `useAcrossData`, the current evaluation scope and the selected
calculation. The scenario index is deduplicated across consumers through
`api/scenarioIndex.ts`. Full summary requests are aborted when their context changes;
shared small requests retain their existing deduplication and discard stale results
at subscribers. Row and scenario-column virtualization limit mounted matrix cells.
The inspector loads raw series only for the selected asset and actual case IDs.

Matrix filters, scenario selection, multiselection, inspector selection and scroll
position persist in session storage, scoped by database source and analysis. Up to
256 matrix cells can be selected. Chart handoff is a one-use local session token
carrying actual asset/scenario IDs; selections beyond 64 assets or scenarios are
explicitly rejected. It opens the existing time-series query in Chart Studio.
No entire annual raw dataset is sent merely to display the matrix.

The shared simulation provider stores integer epoch seconds in `?t`. The time dock
advances through actual stored timestamps, including irregular/subhourly series.
A date input chooses the nearest stored point and announces when it differs from
the request. Map values, inspector selection and compatible time-axis charts use
the same UTC selection. Optional ECharts synchronization connects only time axes;
category, distribution and numerical axes stay independent. Chart layout movement,
resizing, saved layouts and exports remain in the existing chart framework.

## Meaning of the matrix

| Layer | Grain and source | Interpretation |
| --- | --- | --- |
| Maximum loading | Equipment × scenario summary | Maximum inside recorded outage windows, native percent |
| Minimum/maximum voltage | Bus × scenario summary | Window extremum in the stored unit; no implicit kV/p.u. conversion |
| Limit exceedance | Equipment × scenario | Window maximum minus active loading limit, in percentage points |
| Overload duration | Equipment × scenario summary | Stored hours over the limit across the selected evaluation range |
| Difference to REF | Equipment × scenario summary | Stored coincident difference in the outage window; an explicitly selected alternate case uses a labelled difference of window extrema |
| N-1 and contingencies | Sweep × scenario | Stored coverage and gaps; complete coverage alone does not establish security |
| Island hints | Scenario | Only stored findings; neither zero voltage nor missing LODF proves an island |
| Redispatch energy/cost | Scenario and current filter | Stored delivered energy and known signed costs; partial costs remain labelled partial |
| Quality and convergence | Scenario | Native solver state distinguished from value-derived plausibility |

Missing values remain null and visibly unavailable. Actual zero remains zero.
Planned disconnections and unconfirmed quality have explicit labels. Known numerical
violations remain visible even when other quality evidence is incomplete. The map
uses the same quality distinction and native voltage units; p.u. limits are never
applied to kV values without explicit stored limits.

The inspector preserves raw gaps, shows the applicable limit, locates raw extrema
inside the recorded windows and compares the reference at that same timestamp when
available. It distinguishes that comparison from differences between aggregate
extrema. Relative change is unavailable for a zero reference. Contiguous violation
samples form intervals only with the known study step; unknown cadence does not
produce invented durations. Relevant stored sweeps link into the existing N-1 area.

The criticality navigator sorts documented violations by native unit, limit
exceedance and recorded duration, or ranks assets/scenarios by affected-cell count.
The current layer, scope, grid, voltage, type and text filters apply. There is no
inferred AI score or cross-unit weighted risk number. Its list displays at most 100
entries at once; search and previous/next navigation address the entire filtered
list. Mini charts retain their raw observations and mark recorded critical intervals.

## Additive full-summary pagination

The existing `GET /api/simulation/across-scenarios/cells` contract remains the default.
Large existing summaries may select relevant equipment before transmission. The UI
shows this restriction and offers **Gesamter Bestand**.

Optional query parameters:

| Parameter | Meaning |
| --- | --- |
| `full=true` | Read every summary row without relevance pruning; at most two scenario IDs per request |
| `offset` | Nonnegative row offset, shared by line and bus lists |
| `limit` | 1–1000 rows per equipment dimension, default 500 |
| `start`, `end`, `over` | Existing range and threshold semantics are preserved |

Each scenario adds `page: {offset, limit, lines, buses, next}`. `lines` and `buses`
are the full dimension counts; `next=null` ends the sequence. Existing numbers,
IDs, native units and quality fields are unchanged. The response cache remains
bounded at 64 MiB. Complete native summaries use a separate four-entry cache with
a conservative 128 MiB accounting budget and database-revision/scenario/criteria/
range keys. Oversized summaries are returned without retention. Source queries may
still need memory proportional to one stored summary; pagination bounds retained
and transmitted pages rather than turning every legacy query into streaming SQL.

The browser reads one full scenario at a time, at most 200 pages, and retains at
most 500,000 equipment-scenario summary cells. Exceeding a limit produces a visible
error with a request to narrow the scenario selection. This is a summary matrix,
not a browser copy of the underlying raw result cube. CSV export is bounded at
250,000 filtered cells and includes units, references, quality and reasons.

## Verification and limits

`benchmarks/production/liquid-ui-flow.js` exercises the local browser path from
matrix multiselection through inspector, native extreme timestamp, Chart Studio,
return selection, map focusing and simulation playback, as well as sidebar
persistence, search, focus mode, chart fullscreen and theme switching. It records
page errors, console errors and external requests. Use an isolated database copy;
the script creates chart layout preferences in that browser session.

```bash
cd frontend
npm run check
cd ../backend
.venv/bin/python -m pytest -q
```

Frontend regression tests cover null versus zero, planned and unconfirmed states,
known violations, native voltage units, reference semantics, raw gaps, unknown
cadence, exact study-point navigation and chart handoff. Backend pagination tests
compare concatenated pages to existing native summaries, including filtered ranges,
and check cache separation and bounds.

The validated build passes TypeScript, ESLint, 158 frontend tests and 465 backend
tests. The backend comparison also covers every fixture scenario when custom
loading thresholds change: a planned disconnection masks its OUTAGE results but
does not suppress recalculation of the valid REF intensity.

The recorded large-matrix run loads 14,900 branch rows across six scenarios from
the existing 30,000-equipment source. Thirty rows (180 cells) are mounted at once.
The additional complete-summary read took 24.7 seconds through 180 pages, with
about 81 MiB of JavaScript heap afterwards. This single bulk measurement has no
controlled baseline and is not an estimate of map-hour latency or animation FPS.
The fast default relevance selection remains available. Raw runs:
[UI flow](../benchmarks/production/results/liquid-ui.json) and
[large matrix](../benchmarks/production/results/liquid-matrix.json).

Browser verification uses existing local IEEE39/native-import examples and the
existing 30,000-equipment stress dataset. Their synthetic origin remains visible;
they are not evidence of a new PowerFactory execution on production hardware.
Hardware-specific 60 FPS, multi-monitor behaviour, Safari/Firefox optical fidelity,
touch drag/resize, screen-reader operation and full-scale simultaneous annual chart
workloads require separate target-system measurements. Existing performance raw
measurements and storage architecture remain documented in [PERFORMANCE.md](PERFORMANCE.md)
and [PERFORMANCE_ARCHITECTURE.md](PERFORMANCE_ARCHITECTURE.md).

Additional engineering dimensions that are not present in the selected database
remain unavailable. N-1 security and exact topology provenance require the existing
native sweep and model metadata; the UI does not invent equipment-level costs,
convergence, terminal identities or analysis-to-analysis equivalence.

## Collapsible areas and plots

Workspace headings, evidence cards, the scenario matrix, filters, individual result plots,
redispatch plots and map panels have disclosure controls. **Alles einklappen** / **Alles ausklappen**
apply to the whole current page, including nested plots. On the map these actions also minimize /
restore its open plot windows. A sidebar jump opens its target workspace.

`SectionExpansionProvider` owns bulk actions; `useCollapsible` combines them with individual choices
in the existing per-tab `pageView` storage. A new bulk revision overrides prior individual choices.
Stable workspace/card scopes keep repeated chart titles independent. The collapsed header remains
reachable by keyboard and exposes `aria-expanded` and `aria-controls`. React Activity boundaries
preserve component state while suspending hidden effects. Plot zoom and legend choices survive
suspension; changed configured view limits and newer chart interactions take precedence.

`benchmarks/production/collapse-ui-flow.js` checks nested toggles, repeated bulk actions, reload,
retained filters, zoom/legend state, deferred plots, custom-chart panels, map fullscreen and plot
windows, keyboard focus, mobile controls and reduced motion against an isolated example database.
Expanding the n-1 review does not replace its separate explicit result-loading action.

## Compact network-map controls

The map uses a single composed toolbar (`NetworkMap.toolbarStart` / `toolbarEnd`) for its
fold switch, equipment filters, map/view settings, zoom, information and plot access. Current
simulation time is shown and controlled in the bottom time dock; the map/inspector headers
do not repeat it. Filters open above the drawing and close with Escape or their close button.
On narrow screens view settings and zoom use the sliders menu, the header actions scroll
horizontally, and the time dock uses a compact grid. The drawing fills the remaining desktop
height; full-mode toolbar placement follows the measured context height rather than a fixed offset.

`benchmarks/production/map-compact-ui-flow.js` verifies control density, absence of the duplicate
timestamp, overlay filters, mobile zoom, plot access, responsive sizing and full-mode alignment.
