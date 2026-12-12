# Network map (from Figma)

## Required files and Figma export

The SVG alone is enough to view the map: it is drawn without a results database, without an equipment mapping
and without QDS results (zoom, pan, overview and full screen work; nothing is selectable or coloured). An
optional `<map>.mapping.csv` next to the SVG makes assigned equipment selectable; with matching QDS results the
measurements follow. The three levels are independent. Only that CSV assigns map objects: legacy layer names and
links stored by earlier dashboard imports are offered as suggestions in the template, never applied. See
[Figma-Struktur und Zuordnung](FIGMA-ZUORDNUNG.md) for the format and checks.

For measurements, the dashboard needs the results database (`.sqlite3`) containing equipment master
data, analyses and scenarios. For runs stored in Parquet, copy the corresponding `<database-stem>.values/`
folder too, retaining its relative location next to the database. A complete analysis archive is the alternative
supported transfer format. Redispatch additionally requires the hourly energy/price CSV described in
[REDISPATCH.md](REDISPATCH.md). The SVG alone contains no simulation or cost results.

For UUID-based maps, name each equipment group with its underscore-prefixed UUID, export the frame as SVG
with **Include “id” attribute**, and link each group to an equipment ID in `<map>.mapping.csv` in the map folder
(written by hand or by the checked upload in the dashboard).
The German guide covers the Figma hierarchy, CSV workflow and what happens after a rename.
[Figma-Struktur und Zuordnung](FIGMA-ZUORDNUNG.md).

Legacy drawings can use one named child per item under **Elements** or **Generators**; their layer IDs are the
`figma_id` of the mapping CSV, and the template suggests the element whose name, grid/name or path they match. Keep the original voltage colours in either drawing format.
See [Figma's export documentation](https://help.figma.com/hc/en-us/articles/13402894554519-Export-formats-and-settings-for-static-designs).

## Hover comparison and emphasis

Hovering equipment opens a scrollable table of **all its recorded QDS metrics at the selected exact timestamp,
across every scenario**. Each metric includes unit, REF and delta. Generators additionally show their own hourly
Redispatch MWh, price and cost, independent of the map's colouring mode. Missing values are dashes; offline
equipment is labelled. This is an equipment comparison, not network-wide costs or N-1 contingency summaries.
Move the pointer into the table to read/scroll it; Escape dismisses it. Clicking equipment selects it and also
opens the comparison. Requests are debounced, cancelled on equipment/time changes and briefly cached; only the
hovered equipment's exact samples are read. The API is `GET /network/equipment-at-time?element=...&t=...&analysis=...`.

Heatmap contrast defaults to **Dezent**, with narrow backgrounds and stronger emphasis only for critical values.
**Stark** increases opacity moderately. Hover adds a thin, translucent white-separated dark contour; selection adds a thin blue contour, both
behind the original SVG strokes. Transparent hit areas make thin lines easier to hover/click. `?contrast=normal`
keeps the softer setting in a link. Neither contrast nor outlines replace voltage-level colours.

Maps above 2,000 equipment open in a **Detailansicht** with readable equipment labels. **Gesamtnetz** shows the
overview; **Detailansicht** centres the selected equipment (or a central equipment in drawing order). Zoom and pan update the native SVG viewBox.
A spatial index selects equipment in the visible area plus a small edge buffer. Large contiguous groups of
equipment can be culled together while preserving drawing order. Drawings with embedded styles or symbol
references retain their original group hierarchy. Backgrounds
and wider hit areas are created on demand, and only visible equipment receives colour updates. The counter
reports active equipment out of the full matched total; all equipment and results remain available.

In the large overview, text smaller than 7 screen pixels and uncritical backgrounds are suppressed to reduce
clutter and drawing cost. Generator cost labels are shown in detail views. The analysis, scenario comparisons
and time-series clock continue to cover the complete network, independently of the viewport.

## Map colouring, focus mode and loading another map

The original SVG stroke/fill colours are preserved, including the operator's voltage-level colours. A separate,
wide translucent background below all equipment shows the heatmap: **Auslastung** uses loading bands for branches
and voltage bands for busbars; **Kosten** uses signed hourly Redispatch cost behind generators. Larger amounts
have stronger colour, positive costs are red, negative costs turquoise, zero is neutral, missing values have no
heat background. The cost scale is shared by all scenarios at the selected hour. Filtered equipment is dimmed
without replacing its colours. Scenario × time views and Redispatch quantities and costs over time are not part of the map page; build them as custom charts.

A single click selects mapped equipment; a double click opens its time series in a floating window. Selecting
equipment on the drawing keeps the camera still so the second click reaches the same object. Each window has its own scenario,
measurement and UTC period selection, a zoomable chart, tooltips and a clickable legend. Multiple windows can
remain open for comparison; selecting the same equipment restores and raises its existing window. Drag the
title bar to move a window and its bottom-right grip to resize it. Both controls also support arrow keys.
The title bar offers minimize, maximize/restore and close; the plot buttons at the bottom restore minimized
windows. Matching coloured contours and P-numbers associate each window with its equipment without replacing
the original voltage colours or result heatmap. Missing values remain gaps; unavailable measurements produce
an explicit empty state. Large courses retain extremes and missing markers in their reduced display points.

**Zu Custom Charts** saves the window's equipment, resolved analysis, scenario, measurement and UTC period in
the existing local dashboard view. Saved charts keep this scope independently of global scenario/time controls,
and survive navigation and reloads. Saving the same scope again does not add a duplicate; an edited saved chart
is compared using its current scope. Storage failures are reported in the window.

Planned switching is also marked with a construction symbol. Markers use the already loaded planning flags,
cached equipment bounds and one shared SVG symbol. Only visible, unfiltered equipment receives markers;
neighbours in a 36-pixel screen cell share a counted marker and separate again when zooming in. The renderer
reuses its nodes and does not request additional data, clone equipment geometry or animate the symbols.

**Karten-Vollmodus** displays only the network drawing, open plot windows and a small exit button. Navigation,
the inspector, scenario controls, legends, reports, analysis sections and the global clock are hidden. Plot
selection, positioning and individual plot controls remain available. Exit with **Vollbild verlassen** or Escape;
existing plots retain their settings. It also requests browser fullscreen where supported; the map-only layout
works without browser fullscreen. **Details ausblenden** can hide the right inspector independently.

Open the **i** button (**Informationen zur Netzkarte**) in the map toolbar to read the colour legend, controls,
mapping status and file instructions. These details stay closed in the overview. The same bubble shows the actual folder of the current database.
Copy another SVG into it (for example `nord.svg`, `sued.svg`), click **Karten neu laden**, then choose it in **Karte**.
Reload also refreshes an overwritten drawing. No server restart is needed. `?map=nord` keeps the map in a link;
`?layer=cost&focus=map` opens cost colouring in map-only mode.

On desktop, hovering over the navigation expands it to the right without resizing the map. Leaving it collapses
the navigation again. Keyboard focus can keep it expanded until focus leaves; the toggle remains available for
keyboard and touch interaction.

The **Netzkarte** link opens `/network`, a standalone map page with an inspector across all scenarios, exact UTC
time navigation, a scenario/time heatmap and generator Redispatch costs. A map click selects equipment without
leaving the page. Heatmap clicks choose the scenario and the actual peak timestamp; the slider, previous/next-hour
buttons and date/time field update the map, inspector and costs together. Large heatmap windows retain peaks;
the slider uses the complete clock. Missing measurements remain missing. See [REDISPATCH.md](REDISPATCH.md).

Generator symbols can be grouped in **Generators**, one child group with an id per PowerFactory generator, using
the same name/grid/path matching as **Elements**. Alternatively put them directly in **Elements**. Their recorded
active power is shown in MW; imported costs are labelled per generator and hour. Generators without a matching
SVG layer remain available in the table and selector. The IEEE39 example now includes ten source symbols.

The dashboard places result backgrounds behind the operator's own network map for one scenario at one time:
branches (lines, transformers) by loading, busbars by voltage, switched-off equipment dashed with no heat. The map is drawn in Figma and
exported as SVG; the dashboard never contacts Figma.

```mermaid
flowchart LR
  fig[Figma network map<br/>one layer per equipment] -->|Export SVG,<br/>Include id attribute| svg["maps/&lt;name&gt;.svg<br/>next to the results database"]
  svg --> match[GET /maps/&lt;name&gt;/match<br/>layer id ↔ element of the analysis]
  db[(results database)] --> match
  match --> view[Network at a time → map]
  vals[GET /maps/&lt;name&gt;/values<br/>numbers at time t, compact] --> view
  db --> vals
```

## Drawing a legacy name-based map in Figma

1. Put every piece of equipment into a group named **`Elements`**. Each layer in it is one element: a line is
   a path, a transformer a group (for example two circles and its connections), a busbar a rectangle or thick line.
2. Name each layer like the PowerFactory element: its name (`Line 01 - 02`), or, when the same name exists in
   several grids, the grid and the name (`Area West Line 01 - 02`), or its full path. Case, spaces and punctuation
   do not matter (`Line_01_-_02` matches `Line 01 - 02`).
3. Background, free labels and legends stay outside `Elements`; they are drawn but not coloured. Generator
   symbols can instead use one named child group each under `Generators`. Keep free labels outside the equipment
   layers, so their geometry is not included in result backgrounds.
4. Export the frame as **SVG** with **Include id attribute** and save it as `maps/<name>.svg` in the folder of the
   results database (or in the folder named by `OA_MAP_DIR`). Several maps are offered in a list.

The heat background follows equipment geometry, including nested transforms, and cannot intercept clicks.
Original strokes, fills and labels retain their SVG colours. Only result backgrounds follow the loading bands
of the dashboard (Limits dialog) and the voltage band of the run. In the separate IEEE39 workspace demo the SVG
includes a voltage legend (345 / 230 / 138 / 16.5 kV); operator SVGs are never rewritten to this demo palette.

## In the dashboard

The map is optional and hidden by default: the button **Network map** in the section **Network at a time** shows
or hides it, and the browser remembers the choice. While it is hidden nothing of it is loaded (no code, no SVG,
no values), so the dashboard is exactly as fast as without a map.

Choose a scenario and a time (critical times or the time course). The map shows that time; hover shows name, grid,
nominal voltage and the exact across-scenario values described above; a click opens the
element in the **Asset** view. Wheel or +/− zooms, dragging moves, **Gesamtnetz** resets. Below the map the dashboard lists
layers without an element, names that exist in several grids, repeated layer names (Figma appends `_2`) and
elements of the analysis that have no layer.

## Speed

Historical measurements before the separate background layer, with a synthetic map of 20,000 equipment layers (10,000 branches, 10,000 busbars, 1.9 MB SVG, about
60,000 SVG nodes) in headless Chromium on an Apple M5, server on the same machine:

| Step | Time |
|---|---|
| Map visible after opening the section (SVG, match, values, drawing, colours) | 0.92 s |
| Next time (values of 20,000 elements + recolouring) | 0.19 s |
| Zoom (wheel, 40 steps) and hover | no frame over 25 ms, no long task |
| Move (drag) | no frame over 25 ms while moving; one frame of 40–50 ms when grabbing (the browser finds the element under the pointer) |

Those historical measurements used a compositor transform. It caused persistent blurry SVG text in Safari on
the 30,000-equipment stress map and has been replaced with native viewBox zoom plus viewport culling.
The server matches layers once per map file and analysis (cache),
and sends the values of a time as compact columns in the order of the matched elements (550 kB raw for 20,000
elements, a few kB compressed) instead of one object per element. Before these changes the same map took 4.5 s to
appear and stalled 90–120 ms at the start and end of every zoom or move.

Controls: wheel or trackpad pinch zooms around the pointer, drag moves, double-click zooms in (Shift: out),
two-finger pinch on touch screens, +/− around the centre, **Gesamtnetz** resets, **Detailansicht** centres equipment.

## Safety

The SVG is checked before use: a file with a DOCTYPE or entity declarations is refused (Figma writes none), the
browser removes scripts, embedded documents, event handlers and links out of the file before showing it, and the
server sends the raw file only with a policy that forbids scripts.

## Example

`scripts/try_example.sh` builds the IEEE 39-bus transmission system (39 busbars, 34 lines, 12 transformers;
topology public, loadings and planned outages synthetic) through the real import path, writes its map in the
Figma export format to `backend/data/ieee39-example/maps/ieee39.svg` and opens the dashboard. Drag that SVG into
Figma to see the expected layer structure, change it, and export it back.

## Limits

- The map is static: positions come from the drawing, not from PowerFactory.
- The supplied 30,000-equipment stress map uses indexed viewport rendering; far larger drawings still need measurement.
- Geographic routes (a JSON of line routes) are not supported yet; they would use the same matching.

## Map filter and scenario comparison

The network page has its own **Kartenfilter**, independent of the dashboard's grid/voltage-level filter:
voltage levels (several at once, e.g. 380 kV only), equipment kinds, grids, **Figma groups** and a name search.
Figma groups are the named groups around each equipment layer (`Leitungen 380 › LK1`, see
[FIGMA-ZUORDNUNG.md](FIGMA-ZUORDNUNG.md)); with more than 40 groups the chips give way to the search, which
also searches the group path. Patterns: `LK*`, `LK1, LK2`, exclusions `-LK9*`, `?` for one character.
**Ausblenden** removes filtered-out equipment from the drawing (no hover, no click, no background);
**Abblenden** keeps it faint. The filter is part of the link (`mkv`, `mkind`, `mgrid`, `mgroup`, `mq`, `mfilter`).

**Szenariovergleich der Auswahl** below the map evaluates exactly the filtered equipment at the chosen hour in
every scenario: highest loading (with the equipment, one click shows it on the map), counts at/above the warning
limit and above 100 %, lowest/highest voltage, busbars outside their band and switched-off equipment. It reads
each scenario's hour values once (the map's compact layout is reused) and reduces them in the browser. The table
can be sorted, filtered and exported as CSV.

## Reproducible 30,000-equipment stress demo

`backend/.venv/bin/python scripts/prepare_network_stress_demo.py` builds a separate database in
`backend/data/network-stress-30000/`. It refuses to overwrite an existing database. The data goes through the
real native runtime/bridge import with synthetic PowerFactory objects, not merely copied SVG symbols.

The generated drawing has 100 regions and exactly **30,000 unique, matched equipment layers**: 13,410 lines,
1,490 transformers, 14,900 busbars and 200 generators. Six independent maintenance scenarios share 35 hourly
timestamps (a reference plus six scenario runs): 11,000,500 QDS values and 42,000 supplied synthetic Redispatch
rows, covering every generator/scenario/hour. Up/down volumes balance exactly. The SVG is approximately 3.76 MB.
This is a performance fixture, not an electrically validated network, an OPF or an N-1 benchmark.

Start with `backend/.venv/bin/python scripts/serve.py --db backend/data/network-stress-30000/network-stress.sqlite3 --host 127.0.0.1 --port 8767`.
Open `/network?map=stress-30000&focus=map&perf=1`. The optional performance panel shows matched equipment,
original geometry count, SVG size, fetch times, SVG background/hit-layer construction and drawing latency.
Hover timings omit the 120 ms debounce. Drawing latency extends through two animation frames; it does not
guarantee GPU completion. Construction excludes XML parsing. These are local browser observations, not an SLA.

`backend/.venv/bin/python scripts/benchmark_network_stress_demo.py` independently measures seven HTTP requests
per endpoint against the running loopback server and writes `http-benchmark.json` next to the database.
It includes gzip transport, decompression and JSON decoding, not browser rendering. Existing server/OS caches
may be warm; the report does not claim a cold disk or cold process.

Historical observations on 2026-11-20, before native vector zoom and viewport rendering:

| Observation | Time |
|---|---:|
| SVG + layer matching fetch | 257 ms |
| SVG background/hit-layer construction | 961 ms |
| First drawing through two animation frames | 3,598 ms |
| Subsequent hour: values fetch | 2,045 ms |
| Subsequent hour: drawing through two animation frames | 300 ms |
| One equipment's six-scenario hover data | 71 ms |

The independent HTTP run's median was 917 ms for map values, 219 ms for the all-scenario hour summary and
60 ms for equipment hover (seven samples; see the saved report for every measurement). These observations
cover different requests/cache states and should not be added into a single page-load estimate.

A subsequent cost-mode scenario switch showed 2,403 ms for values, 300 ms through the drawing frames and
1,275 ms for rebuilding 200 generator cost labels. Cost labels have their own timer in the panel; concurrent
page/map requests mean these times are not a serial end-to-end latency breakdown. The saved browser report
includes these slower observations as well. Cost labels use direct equipment-node references rather than
searching the entire large SVG once per generator.

The initial stress test exposed repeated style/layout work while inserting equipment backgrounds. Backgrounds
and transparent hit areas now build in detached fragments and attach in two batches. Loading-colour maps also
avoid a full repaint when a selected asset refreshes unchanged Redispatch details.

A one-year variant (`--year`, written to `backend/data/network-stress-30000-year/`) calculates REF and the six
cases over all 8,760 hours with one-week planned outages spread over the year: about 2.75 billion QDS values in
seven Parquet files. Result rows and cells have no upper limit. Redispatch is supplied only for the
plants near each outage during its window (one delivery holds at most 50,000 hourly rows). `--hours N` builds
a shorter trial with the same layout. The same benchmark script works against it.

### Native-vector viewport update

The subsequent optimisation keeps the complete 30,000-equipment dataset but initially activates 271 equipment
in a readable detail view. Halo/hit geometry is now created only when required, cost labels use cached world
bounds, and native viewBox zoom stays sharp during and after a drag. The demo's bus labels were increased from
6 to 12 SVG units. Exact UTC map samples are fetched in one multi-metric scan per run instead of three; immutable
Parquet snapshots have an eight-entry, 60-second cache keyed by database/file identity. Legacy SQLite reads
remain uncached. Missing samples are never interpolated or turned into zeros.

One local Safari run with warm server/OS caches recorded 247 ms for map fetch, 1,203 ms for initial scene setup,
234 ms for values and 115 ms through two drawing frames. A subsequent pan activated 267 equipment and recorded
22 ms through the drawing frames; six-scenario generator hover took 65 ms. This is not an FPS measurement or
GPU-completion guarantee. See `browser-observations-vector.json`. The independent full-30,000-value HTTP run
recorded a median of 616 ms versus the previous 917 ms (`http-benchmark-vector.json`); first-run metadata work
and cache states differ from subsequent single-scenario hour changes in the browser.


## Hourly map API

`GET /api/simulation/maps/{name}/values?scenario=…&t=…` returns the full columns, including scenario values (`v`) and reference values (`r`), in match order. The dashboard sends `display=true` to request scenario values, outage indices and a layout token. The first such response includes metric (`m`) and limit (`lo`, `up`) columns. Subsequent requests can send the last token as `known_layout`. The server omits those three columns only when it confirms the same layout. A new token comes with a complete set of columns and replaces the client's previous layout.

## Available plot measurements and native neighbors

Map plot windows first read `/network/equipment-availability` for the chosen element. Scenario and metric
choices include only recorded finite OUTAGE values; explicit zero stays selectable, REF-only values do not
invent an OUTAGE series. `/network/equipment-clock` supplies its exact distinct timestamps. A regular clock
may use `{start,step,count}`; irregular gaps remain explicit. Day and time dropdowns contain only those
recorded samples, not arbitrary future dates or unrecorded intermediate instants. A wholly stale initial range
opens the actual full course. The applied bounds are inclusive recorded timestamps. More than one million
valid timestamps produce an explicit size error rather than a silently sampled date list.

Clicking monitored equipment opens **Elektrisch angeschlossen**. The list is based only on native terminal
references in `element_terminals` (layout 25), including per-side bus names and voltages. A bus lists the
recorded attached devices; a branch lists its buses and the imported devices sharing those buses. Neighbors
can be selected and focused on the map. Referenced buses outside monitoring are shown but cannot be requested
as measured equipment. This is the imported structural connection model, not switch status or proof that a
branch is energized. Names, grid membership and SVG proximity never create electrical connections.

The PowerFactory script does not record these references, so a calculated file shows that no connections are
stored. Files and archives that contain them are read as before. Each side of an ElmTr2 or ElmTr3 takes the
voltage-level colour of the busbar its lead is drawn to; where the drawing does not show the sides, distinct
winding colours of the SVG are kept, otherwise the element's `nominal_kv` applies. Heatmap backgrounds remain
separate from the winding strokes.

`benchmarks/production/equipment-measurements-ui-flow.js` checks the combined flow using an isolated IEEE39
fixture with explicit terminal references, two-coloured windings and one sparse-clock UI fixture. Native
PowerFactory acceptance on Windows remains necessary.
