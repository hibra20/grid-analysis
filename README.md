# Multi-Source Intelligence Dashboard

The PowerFactory script launches the Multi-Source Intelligence Dashboard through its embedded PowerFactory runtime (publisher 8.2): its case manager
selects cases and settings, its native QDS/n-1/(n-1)' pipeline calculates and keeps `ElmRes` results. Instead
of a PDF report the raw results are imported into a local database and the dashboard opens as soon as the first
case is stored. Workflow, result contract and widget API: [docs/GRIDLENS.md](docs/GRIDLENS.md).

Dashboard for exploring planned outages calculated in PowerFactory. The PowerFactory script
opens the Multi-Source Intelligence Dashboard, calculates the chosen scenarios and stores complete native results in a SQLite file; the dashboard
reads that file and shows, per scenario, whether the outage is permissible, conditionally
permissible or not permissible, with the reasons.

Everything runs on one PC, as a normal user: no administrator rights, no firewall rule, no
service and no extra network port. The dashboard listens on `127.0.0.1` on one port (default 8765).
One script sets everything up (`scripts/setup.cmd`), one script runs in PowerFactory (`powerfactory/start_assessment.py`).

## Quick start (Windows, PowerFactory PC)

1. Copy the project folder (or unpack the release package) to the PC, for example to
   `C:\GridLens`.
2. In PowerFactory add **one** script: create a `ComPython` object (external script file) that points to

   ```
   C:\GridLens\powerfactory\start_assessment.py
   ```

3. Activate the project and study case and execute the script. On first start it automatically prepares
   the backend packages and frontend build. A Windows progress window shows the six setup steps, an activity
   indicator and live output. Missing Node is downloaded locally; Python is chosen to match PowerFactory.
   Internet access is needed for downloads. PowerFactory must use Python 3.12 or newer.
4. After setup the case manager opens automatically. Enter a **Calculation name** for the whole run,
   define its cases and assessments, and calculate. The name groups its cases in the dashboard.
   **The browser opens as soon as the first case is stored** (default `http://127.0.0.1:8765`).

Later starts reuse the installation. Incomplete or outdated frontend builds and missing backend packages trigger automatic repair.

**Look at results again without PowerFactory:** double-click `scripts\start-dashboard.cmd`. It serves the database that is
already there, opens the browser and calculates nothing. Another file: `scripts\start-dashboard.cmd -Database D:\Results\outages.sqlite3`.
Setup failures display the reason and point to `.tools\setup.log`; run the script again after fixing the cause.
An incompatible existing backend environment is preserved as `backend/.venv.backup-<id>` before replacement.
`scripts/setup.cmd` / `scripts/setup.ps1` remain available for manual setup, offline installation and advanced options.

**Release package on a Mac:** the package contains no Python environment; it is created on that computer. Run
`sh scripts/setup.command` once (needs an installed Python 3.12, from python.org or Homebrew), then `sh scripts/start-dashboard.command`
(add `--db /path/to/results.sqlite3` for another file). The start script runs the setup itself if it is still missing and
replaces an environment built with another Python version. Stop with Ctrl+C.

Build a Multi-Source Intelligence Dashboard release package for other PCs with `.\scripts\setup.ps1 -Package`
(`release\gridlens-v<version>.zip`). The ZIP, `*.sha256` and `*.manifest.json` are created together.
More options: `Get-Help .\scripts\setup.ps1 -Detailed`.

### Automatisiertes Release in Visual Studio Code

Mit **Tasks: Run Task** stehen `Release: Validate`, `Release: Build ZIP`,
`Release: Publish to GitHub` und `Release: Build & Publish` zur Verfügung. Die lokale
Erstellung veröffentlicht nichts. `Release: Inventory` zeigt die Positivliste; `Release: Candidate ZIP`
erzeugt einen ausdrücklich ungeprüften lokalen Kandidaten während laufender Entwicklung. Die Veröffentlichung
verlangt geprüfte Artefakte desselben sauberen Commits und eine Projektlizenzdatei. Details und Git-Hygiene:
[Release-Anleitung](docs/RELEASE.md).

Die Release-Dateien liegen zentral in `release/`:

- `gridlens-vX.Y.Z.zip`
- `gridlens-vX.Y.Z.sha256`
- `gridlens-vX.Y.Z.manifest.json`

Das Paket enthält nur Backend-Anwendung, gebauten Frontend-Stand, PowerFactory-Code,
Setup-/Startskripte, Konfigurationsvorlage, Anwenderdokumentation und Release-Informationen.
Tests, Testdaten, Benchmarks, virtuelle Umgebungen, lokale Datenbanken, Zugangsdaten,
Git-Dateien und alte Releases werden nicht aufgenommen.

The automatic setup matches PowerFactory's Python major/minor version. For manual setup, use
`.\scripts\setup.ps1 -PythonVersion 3.12 -Python C:\path\to\python.exe` (replace 3.12 with PowerFactory's version).
Untick **n-0** to run n-1 without QDS: the **n-1 time step** in Settings samples the outage windows.
The imported PowerFactory findings and contingency extrema are available through the
[API of the Multi-Source Intelligence Dashboard](docs/GRIDLENS.md). The dashboard assessment uses adjustable criteria.

## Try it on this computer

```bash
scripts/try_example.sh
```

Builds the IEEE 39-bus transmission system as a synthetic run through the real import path (with its network map
in the Figma export format) and opens the dashboard; `--fresh` builds it again. Map: [docs/MAP.md](docs/MAP.md). [Figma-Struktur und UUID-Zuordnung](docs/FIGMA-ZUORDNUNG.md).
For a test on a Windows PC before the rollout, `backend/.venv/bin/python scripts/package_example.py` builds
`release/ieee39-example.zip` (see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), "Test before the rollout").

## Quick start (macOS, development)

Requirements: Node.js >= 22.13, npm and Python 3.12.

```bash
./scripts/start-dashboard.command                 # choose the database in the dashboard
./scripts/start-dashboard.command --db /path/to/results.sqlite3 --port 18017
```

Double-clicking `scripts/start-dashboard.command` asks for nothing: it starts an empty, temporary session and
opens the dashboard with its database dialog, where the results database is chosen and validated before it is
used. With `--db` the given database is checked first and served directly; it can still be changed in the same
dialog. The starter installs the dependencies, builds the frontend, never creates or overwrites a results
database and opens the browser. **Ctrl+C** stops the server.

Data model for other tools that write results: [BACKEND_DATA_CONTRACT.md](docs/BACKEND_DATA_CONTRACT.md)
(tables, required fields, units, validation, examples in [examples/data-contract/](examples/data-contract/)).

## What the dashboard shows

**Scenario Intelligence** (`/intelligence`) adds a virtualized scenario matrix, a native-value
asset inspector, a criticality navigator and linked map/chart investigation. The floating
Liquid Precision navigation and UTC time dock support light/dark themes and keyboard use.
Data granularity, optional full-summary pagination and verification limits:
[Liquid Precision](docs/LIQUID_PRECISION.md).

Loading and imports validate the existing backend contract. Critical data errors explain the affected file,
scenario, expected/actual structure and required correction; explicit gaps remain marked warnings. When validation
finds issues, the report appears on loading and can be exported as JSON. Details and a valid loading example:
[Data validation](docs/VALIDATION.md).

**Netzkarte** opens a dedicated `/network` page: a large interactive SVG map, equipment results across every
scenario at the same time, a scenario/time heatmap and UTC hour navigation. Generator costs use explicitly
imported hourly Redispatch MWh × EUR/MWh; missing costs stay unavailable. Import contract and demo:
[Redispatch](docs/REDISPATCH.md). `scripts/prepare_network_demo.py` creates a separate synthetic live-test dataset.

**Assessment overview** shows key figures and calculation context for all included scenarios or one selected
scenario. The detailed assessment shows the reasons for each verdict. **Scenario comparison** shows ranked
loading, overload duration and loading change in stacked plots with a choice of 12, 25, 50 or 100 equipment items
per plot. The comparison also offers an equipment matrix and detail table.

- **Little text:** explanations are off. The **i** on a card opens its explanation; **Explanations**
  shows all of them.
- **Large databases:** data loads scenario by scenario, heavy sections only when they are scrolled
  into view.
- The **time series overlay** is an optional view under the summary. Further charts of selected
  signals or of all scenarios come from **Add chart** (see [docs/ASSESSMENT.md](docs/ASSESSMENT.md)).
- Thresholds and criteria are central in `frontend/src/config/`.
- The page scrolls continuously; the left navigation highlights the visible section and jumps to it on click.
- n-1 pair charts load after **Load n-1 results**.
- Histograms and duration curves open the list of the elements behind a bar or a point (**Elements above 100 %**);
  their time series are then added under **Custom Charts**.
- Light and dark themes; the database button in the header loads another results file (only when
  the server is not exposed to the network).

Definitions, criteria, LODF, API and customisation: [docs/ASSESSMENT.md](docs/ASSESSMENT.md).

## Scenarios

Define cases, fixed background outages, network scope and n-1 options in the **case manager** that opens when
the script runs. Its Results choice loads a kept run without recalculation. Period, step size, profiles and
result variables come from the active `ComStatsim`; the script restores every PowerFactory setting it changes
(verified) and creates no `IntScenario` objects. Details: [docs/GRIDLENS.md](docs/GRIDLENS.md).

## Settings

`outage-assessment.config.json` in the project folder, written by the setup
(`{"host": "127.0.0.1", "port": 8765}`), sets `host` and `port`. The results stay in `backend/data` of the folder the project is
in, so it can be moved or copied. Add `"database": "D:/Results/outages.sqlite3"` only for a place elsewhere. If there is no database
at that place, `start-dashboard` opens the dashboard and lets you choose one. The environment
variables `OA_DATABASE`, `OA_HOST` and `OA_PORT` take precedence. The PowerFactory script and the
autostart use the same file, so both work on the same database. The configuration and database filenames retain
their established legacy names for compatibility; the product is named Multi-Source Intelligence Dashboard throughout the interface and releases.

## Project structure

- `backend/`: FastAPI application, database schema and backend tests.
- `frontend/`: React application, unit tests and frontend-specific tools in `frontend/scripts/`.
- `powerfactory/`: native PowerFactory entry points, runtime and import bridge.
- `scripts/`: setup, start/stop, development, packaging and maintenance scripts. Windows development starts
  with `scripts/start-app.cmd`; manual setup with `scripts/setup.cmd`.
- `docs/`: technical documentation, [workflow](docs/ablauf.md), [development roadmap](docs/dev.md),
  [open items](docs/TODOs.md) and recorded benchmarks.

Commands below run from the project root unless stated otherwise. Local configuration stays in
`outage-assessment.config.json`; generated data, environments and packages remain ignored in their existing locations.

## Development and checks

```bash
bash scripts/dev.sh                                 # API and Vite dev server, both on 127.0.0.1
bash scripts/check.sh                               # ruff, pytest, frontend checks, build, npm audit
backend/.venv/bin/python scripts/smoke_production.py
```

`azure-pipelines.yml` runs the same checks on Azure DevOps (Linux) and then builds the release ZIP on Windows
(`scripts/setup.ps1 -Package`), sets it up on a clean folder and publishes it as the artifact `gridlens-release`.

Backend tests use a synthetic results database (`backend/tests/qds_fixture.py`) and a native API
replacement for PowerFactory. To try the dashboard with a large amount of data without PowerFactory,
`backend/tests/large_dataset.py` runs the real path (calculation package, restoration, case-by-case import, n-1
summaries) against synthetic PowerFactory objects: by default 330 branches and 330 busbars over a year, REF and 6
planning cases, n-1 and (n-1)' with 100 contingencies (about 28 million QDS values, 95 million n-1 cells, 1 GB,
one minute). It is development only and not part of the release ZIP.

```bash
cd backend
.venv/bin/python -m tests.large_dataset          # options: --branches --cases --contingencies --window --spacing --db
# 100,000 branches without n-1 over a few days (2 GB, about 2.5 min):
.venv/bin/python -m tests.large_dataset --branches 100000 --cases 2 --contingencies 0 --window 24 --spacing 48 --db data/big.sqlite3
.venv/bin/python ../scripts/run_dashboard.py --db data/synthetic-large.sqlite3
```

A real PowerFactory 2026 run on Windows is still required; the mapping of ElmRes timestamps to outage windows
is part of that acceptance.

More: [PowerFactory workflow and data](docs/GRIDLENS.md) · [Database](docs/DATABASE.md) ·
[Deployment](docs/DEPLOYMENT.md) · [Storage and Parquet archive](docs/STORAGE.md) ·
[Areas: load, generation, transit](docs/AREAS.md) ·
[Performance review and restore benchmarks](docs/PERFORMANCE.md) · [Complete SQLite/Parquet export](docs/DATABASE.md#complete-access-across-sqlite-and-parquet-layout-15) · [Troubleshooting](docs/DEBUGGING.md).
