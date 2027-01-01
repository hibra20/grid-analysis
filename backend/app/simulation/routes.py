import csv
import io
import importlib.util
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import uuid
import tempfile
from functools import partial
from datetime import datetime
from time import perf_counter
from threading import BoundedSemaphore
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic_core import from_json
from pydantic import BaseModel, Field, ConfigDict
from app.core.cache import TTLCache
from app.analysis.bootstrap import database_path, get_repository, select_database
from app.analysis.schema import OutdatedDatabaseError
from app.simulation import across, areas, columnar, criteria, files, gridlens_store, compare, data, distribution, grids,inventory, maps, network, redispatch, settings, states, sweeps, timepoint, variations
from app.simulation.store import ScenarioStore, catalog_signature, database_revision, now
from app.analysis.validation import inspect_database
from app.core.validation import DataValidationError, require_valid
from app.core.csv import spreadsheet_cell

router = APIRouter(prefix="/api/simulation", tags=["PowerFactory scenarios"])
MAP_WORKERS = BoundedSemaphore(4)

from app.simulation import dbgraph, redispatch_signals, equipment_availability, equipment_topology, equipment_totals
from app.simulation.chart_data import ChartQuery, EQUIPMENT_CLASSES


@router.post('/custom-charts')
def custom_chart(body: ChartQuery):
    from app.simulation.chart_analysis import calculate
    connection=ScenarioStore(settings.ANALYSIS_DB_PATH)
    try:
        return calculate(connection,body)
    except ValueError as error:
        raise HTTPException(422,str(error)) from None
    finally:
        connection.close()


@router.get('/custom-charts/catalog')
def custom_chart_catalog(analysis: str | None = Query(None,max_length=200), q: str = Query('',max_length=200),
                         grid: str | None = Query(None,max_length=500), kv: float | None = None,
                         global_grid: str | None = Query(None,max_length=500), global_kv: float | None = None,
                         equipment: str = Query('all',pattern='^(all|line|transformer|bus|branch|generator|load|external)$'),
                         excluded_grids: str = Query('[]',max_length=10000), excluded_kvs: str = Query('[]',max_length=10000),
                         offset: int = Query(0,ge=0), limit: int = Query(200,ge=1,le=1000)):
    connection=ScenarioStore(settings.ANALYSIS_DB_PATH)
    try:
        chosen=across.resolve_analysis(connection.db,analysis)
        clauses=['assessment_id=?','lower(name) LIKE ?']
        params=[chosen,'%'+q.lower()+'%']
        for key,value in [('grid',grid),('nominal_kv',kv),('grid',global_grid),('nominal_kv',global_kv)]:
            if value is not None:
                clauses.append(key+'=?')
                params.append(value)
        scope=grids.parse_scope(excluded_grids,excluded_kvs)
        for field,items in [('grid',scope[0]),('nominal_kv',scope[1])]:
            if items:
                clauses.append('('+field+' IS NULL OR '+field+' NOT IN ('+','.join('?' for _ in items)+'))')
                params.extend(items)
        if equipment!='all':
            classes=EQUIPMENT_CLASSES[equipment]
            clauses.append('class_name IN ('+','.join('?' for _ in classes)+')')
            params.extend(classes)
        where=' AND '.join(clauses)
        total=connection.db.execute('SELECT COUNT(*) FROM elements WHERE '+where,params).fetchone()[0]
        kinds=' '.join("WHEN class_name IN ("+','.join(repr(c) for c in classes)+") THEN '"+kind+"'"
                       for kind,classes in EQUIPMENT_CLASSES.items() if kind!='branch')
        items=[dict(r) for r in connection.db.execute("SELECT element_id AS id,name,class_name,grid,nominal_kv,"
            "CASE "+kinds+" ELSE 'other' END AS type FROM elements WHERE "+where+
            ' ORDER BY name,element_id LIMIT ? OFFSET ?',(*params,limit,offset))]
        scenarios=[{'id':r['id'],'name':r['name']} for r in across._scenario_rows(connection.db,chosen)]
        return {'items':items,'total':total,'scenarios':scenarios}
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from exc
    finally:
        connection.close()


class DatabaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=4096)


@router.get("/database")
def database():
    return {"path": settings.ANALYSIS_DB_PATH}


@router.get("/database/graph")
def database_graph():
    """Tables, relations and contents of the open database, for the one-click picture in the dashboard."""
    store = ScenarioStore(settings.ANALYSIS_DB_PATH)
    try:
        return dbgraph.graph(store.db, settings.ANALYSIS_DB_PATH)
    finally:
        store.close()


@router.get("/database/files")
def database_files(path: str | None = Query(None, max_length=4096), all_files: bool = False, hidden: bool = False):
    """Folders and database files of this PC for the file browser of "Open SQLite"."""
    if not settings.ALLOW_DB_SWITCH:
        raise HTTPException(403, "Browsing local folders is disabled in this mode.")
    try:
        return files.listing(path, current=settings.ANALYSIS_DB_PATH, all_files=all_files, hidden=hidden)
    except FileNotFoundError:
        raise HTTPException(404, "This folder does not exist.") from None
    except PermissionError:
        raise HTTPException(403, "No permission to open this folder.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except OSError as error:
        raise HTTPException(422, f"This folder cannot be opened ({error.strerror or error}).") from None


@router.post("/database")
def change_database(body: DatabaseRequest):
    if not settings.ALLOW_DB_SWITCH:
        raise HTTPException(403, "Switching the database is disabled in this mode.")
    try:
        return {"path": select_database(body.path.strip())}
    except DataValidationError:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/database/preview')
def preview_database(body: DatabaseRequest):
    """Read metadata without selecting the file or scanning measurement values."""
    archive_access()
    path = database_path(body.path.strip())
    require_valid(inspect_database(path, upgrade=True))
    connection = ScenarioStore(str(path))
    try:
        return inventory.contents(connection)
    finally:
        connection.close()


@router.post('/database/validate')
def validate_database(body: DatabaseRequest):
    """Validate all analyses in a staged file without changing the displayed database."""
    archive_access()
    path = database_path(body.path.strip())
    result = inspect_database(path, all_analyses=True)
    require_valid(result)
    return result


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    directory: str = Field(min_length=1, max_length=4096)
    analysis: str | None = Field(None, max_length=200)
    context: dict = Field(default_factory=dict)


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    archive: str = Field(min_length=1, max_length=4096)
    database: str = Field(min_length=1, max_length=4096)


def archive_access():
    if not settings.ALLOW_DB_SWITCH:
        raise HTTPException(403, "Local archive access is disabled in this mode.")


@router.post("/archives/export")
def export_archive(body: ExportRequest):
    from app.archive.parquet import export_analysis, ArchiveError
    archive_access()
    if not Path(body.directory).expanduser().is_absolute():
        raise HTTPException(422, "Use an absolute archive directory path.")
    if len(json.dumps(body.context)) > 1_000_000:
        raise HTTPException(422, "Saved view context is too large.")
    try:
        connection = ScenarioStore(settings.ANALYSIS_DB_PATH)
        try:
            chosen = across.resolve_analysis(connection.db, body.analysis)
        finally:
            connection.close()
        path = export_analysis(settings.ANALYSIS_DB_PATH, chosen, Path(body.directory).expanduser(), context=body.context)
        return {"path": str(path), "analysis_id": chosen}
    except (ArchiveError, OSError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/archives/import")
def import_archive(body: ImportRequest):
    from app.archive.parquet import import_analysis, ArchiveError
    archive_access()
    try:
        # Reuse normal database selection after a complete, atomic restore.
        result = import_analysis(body.archive, body.database)
        select_database(result["path"])
        return result
    except DataValidationError:
        raise
    except (ArchiveError, OSError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc


def store():
    connection = ScenarioStore(settings.ANALYSIS_DB_PATH)
    try:
        yield connection
    finally:
        connection.close()


def optional_store():
    """The results database for views that work without one (the network map): None when the file does not exist
    or cannot be opened. Unlike `store`, it never creates a database."""
    path = Path(settings.ANALYSIS_DB_PATH)
    try:
        connection = ScenarioStore(settings.ANALYSIS_DB_PATH) if path.is_file() else None
    except (OSError, sqlite3.Error, OutdatedDatabaseError):
        connection = None
    try:
        yield connection
    finally:
        if connection is not None:
            connection.close()


@router.get('/validation')
def validation_report(analysis: str | None = Query(None, max_length=200)):
    return inspect_database(settings.ANALYSIS_DB_PATH, analysis)


@router.post('/validation/bundle')
def validate_import_bundle(body: dict, filename: str = Query('RunBundle.json', max_length=4096)):
    from app.analysis.validation import validate_bundle
    return validate_bundle(body, filename, with_report=True)[1]


@router.get("/database/contents")
def database_contents(db=Depends(store)):
    """Contents of the open database: analysis/case/result metadata, without loading measurement values."""
    return inventory.contents(db)


@router.get("/states")
def state_catalogue():
    """Every result state the API reports, with its meaning (versioned)."""
    return states.catalogue()


@router.get('/network/timeline')
def network_timeline(request: Request, analysis: str | None = Query(None, max_length=200), element: str | None = Query(None, max_length=200),
                     metric: str = Query('loading', pattern='^(loading|voltage|active_power|redispatch)$'),
                     points: int = Query(180, ge=12, le=500), start: int | None = None, end: int | None = None,
                     compact: bool = False, grid: str | None = Query(None, max_length=500), kv: float | None = None,
                     xgrid: str | None = Query(None, max_length=20000), xkv: str | None = Query(None, max_length=2000),
                     bucket_seconds: int | None = Query(None, ge=60, le=366 * 86400), db=Depends(store)):
    require_valid(inspect_database(db.path, analysis))
    if start is not None and end is not None and end < start:
        raise HTTPException(422, 'The range ends before it starts.')
    if metric == 'active_power' and element is None:
        raise HTTPException(422, 'Select a generator for active power.')
    def render():
        result = network.timeline(db, analysis, element, metric, points, start, end, grid, kv, _scope(xgrid, xkv), bucket_seconds)
        if compact:
            result["clock"] = data.compact_clock(result.pop("times"))
        return JSONResponse(result).body

    key = ("timeline", database_revision(db.db), analysis, element, metric, points, start, end, compact, grid, kv, xgrid, xkv,
           bucket_seconds)
    return _encoded_resource(request, key, render, "application/json", _course_bytes)


@router.get('/network/at-time')
def network_at_time(t: int, analysis: str | None = Query(None, max_length=200),
                    element: str | None = Query(None, max_length=200), grid: str | None = Query(None, max_length=200),
                    kv: float | None = None, xgrid: str | None = Query(None, max_length=20000),
                    xkv: str | None = Query(None, max_length=2000), db=Depends(store)):
    require_valid(inspect_database(db.path, analysis))
    return JSONResponse(network.at_time(db, analysis, t, element, grid, kv, _scope(xgrid, xkv)))


@router.get('/network/equipment-at-time')
def network_equipment_at_time(t: int, element: str = Query(..., min_length=1, max_length=200),
                              analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    result = network.equipment_at_time(db, analysis, t, element)
    if result is None:
        raise HTTPException(404, 'Element not found in this analysis.')
    return JSONResponse(result)


@router.get('/redispatch/comparison')
def redispatch_comparison(request: Request, analysis: str | None = Query(None, max_length=200),
                          grid: str | None = Query(None, max_length=200), kv: float | None = None,
                          xgrid: str | None = Query(None, max_length=20000), xkv: str | None = Query(None, max_length=2000),
                          start: int | None = None, end: int | None = None,
                          db=Depends(store)):
    """Scenario vs REF redispatch cost over the whole delivery, or over the delivered hours lying completely inside
    [start, end] (the time range of the evaluation). With grid/kv/xgrid/xkv only generators inside that scope count
    (scenario and REF alike); without them the whole network."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, 'The range ends before it starts.')
    analysis = across.resolve_analysis(db.db, analysis)
    delivery = redispatch.latest(db.db, analysis)
    scope = _scope(xgrid, xkv)
    if delivery is None:
        return JSONResponse({"delivery": None, "scenarios": [], "scoped": False})
    def render():
        scenarios = across._scenario_rows(db.db, analysis)
        allowed = network.scoped_elements(db.db, analysis, grid, kv, scope)
        rows = redispatch.comparison(db.db, scenarios, redispatch.reference_runs(db.db, analysis), delivery, allowed,
                                     start, end)
        return JSONResponse({"delivery": delivery, "scenarios": rows, "scoped": allowed is not None,
                             "start": start, "end": end}).body
    key = ("redispatch-costs", database_revision(db.db), analysis, delivery["id"], grid, kv, xgrid, xkv, start, end)
    return _encoded_resource(request, key, render, "application/json", _course_bytes)


@router.get('/redispatch/profile')
def redispatch_profile(request: Request, analysis: str | None = Query(None, max_length=200),
                       grid: str | None = Query(None, max_length=200), kv: float | None = None,
                       xgrid: str | None = Query(None, max_length=20000), xkv: str | None = Query(None, max_length=2000),
                       start: int | None = None, end: int | None = None,
                       resolution: str = Query('month', pattern='^(month|day)$'), db=Depends(store)):
    """Known cost and energy per UTC month or day and the running total, REF and every scenario, in the scope and
    time range of the evaluation."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, 'The range ends before it starts.')
    analysis = across.resolve_analysis(db.db, analysis)
    delivery = redispatch.latest(db.db, analysis)
    scope = _scope(xgrid, xkv)
    if delivery is None:
        return JSONResponse({"delivery": None, "resolution": resolution, "buckets": [], "series": []})

    def render():
        scenarios = across._scenario_rows(db.db, analysis)
        allowed = network.scoped_elements(db.db, analysis, grid, kv, scope)
        found = redispatch.profile(db.db, scenarios, redispatch.reference_runs(db.db, analysis), delivery, allowed,
                                   start, end, resolution)
        return JSONResponse(dict(found, delivery=delivery, scoped=allowed is not None)).body
    key = ("redispatch-profile", database_revision(db.db), analysis, delivery["id"], grid, kv, xgrid, xkv, start, end,
           resolution)
    return _encoded_resource(request, key, render, "application/json", _course_bytes)


class RedispatchImport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    analysis: str | None = Field(None, max_length=200)
    source: str = Field(min_length=1, max_length=200)
    quantity_kind: str = Field(pattern='^(requested|planned|delivered)$')
    csv: str = Field(min_length=1, max_length=10_000_000)


@router.post('/redispatch/import')
def import_redispatch(body: RedispatchImport, db=Depends(store)):
    archive_access()
    from app.simulation.imports import ImportBusy
    try:
        return redispatch.import_csv(db, body.analysis, body.source, body.quantity_kind, body.csv)
    except ImportBusy as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post('/redispatch/import-csv')
async def import_redispatch_file(request: Request, source: str = Query(min_length=1, max_length=200),
                                 quantity_kind: str = Query(pattern='^(requested|planned|delivered)$'),
                                 analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    """Upload a complete annual delivery as UTF-8 CSV without keeping the file or all its rows in RAM."""
    from starlette.concurrency import run_in_threadpool
    from app.simulation.imports import ImportBusy
    archive_access()
    size = 0
    with tempfile.TemporaryFile() as upload:
        async for chunk in request.stream():
            size += len(chunk)
            if size > 4 * 1024 ** 3:
                raise HTTPException(413, "The CSV exceeds 4 GiB.")
            await run_in_threadpool(upload.write, chunk)
        upload.seek(0)
        try:
            with io.TextIOWrapper(upload, encoding='utf-8-sig', newline='') as stream:
                return await run_in_threadpool(redispatch.import_rows, db, analysis, source, quantity_kind, stream)
        except ImportBusy as exc:
            raise HTTPException(409, str(exc)) from None
        except (ValueError, csv.Error) as exc:
            raise HTTPException(422, str(exc)) from None


@router.get("/capabilities")
def capabilities():
    return {
        "mode": settings.ANALYSIS_MODE,
        "powerfactory_bridge": settings.ANALYSIS_MODE == "sqlite",
        "database_switch": settings.ALLOW_DB_SWITCH,
        "gridlens_raw_results": True,
        "parquet_archive": importlib.util.find_spec("pyarrow") is not None,
    }


@router.get("/outage-management")
def overview(request: Request, analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    result = db.overview()
    # The scenarios of one analysis (default: the newest), as everywhere else in the dashboard.
    chosen = across.resolve_analysis(db.db, analysis)
    owner = None if chosen == across.UNASSIGNED else chosen
    result["scenarios"] = [s for s in result["scenarios"] if s.get("analysis_id") == owner]
    result["analysis"] = chosen
    if result["catalog"]:
        result["catalog"]["signature"] = catalog_signature(result["catalog"])
    response = JSONResponse({
        **result,
        "database_path": settings.ANALYSIS_DB_PATH,
        "mode": settings.ANALYSIS_MODE,
    })
    return _revalidate(request, response)


def _revision_etag(key):
    return 'W/"' + hashlib.sha256(repr(key).encode()).hexdigest() + '"'


def _matches_etag(request, tag, *, exists=True):
    validators = {item.strip().removeprefix("W/") for item in request.headers.get("if-none-match", "").split(",")}
    return (exists and "*" in validators) or tag.removeprefix("W/") in validators


def _accepts_gzip(request):
    return "gzip" in {token.strip().lower() for token in request.headers.get("accept-encoding", "").split(",")}


def _revalidate(request, response):
    """Let the browser reuse an identical snapshot across reloads and database switches."""
    digest = hashlib.sha256(response.body).hexdigest()
    tag = f'W/"{digest}"'
    headers = {"ETag": tag, "Cache-Control": "no-cache", "Vary": "Accept-Encoding"}
    if _matches_etag(request, tag):
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return response


@router.get("/analyses")
def analysis_list(db=Depends(store)):
    """Every analysis (import of one PowerFactory run) of the file, newest first, and the one shown by default."""
    return {"analyses": across.analyses(db.db), "default": across.default_analysis(db.db)}


@router.get("/across-scenarios/index")
def across_index(analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    """Scenarios and what they switch off; reads no samples, so it answers at once on any database size."""
    require_valid(inspect_database(db.path, analysis))
    return across.scenario_index(db, analysis)


# Finished answers of figures that are read from the whole analysis; the revision of the database is in the key.
_figures_json = TTLCache(max_entries=64, ttl_seconds=float('inf'), max_bytes=32 * 1024 * 1024)


@router.get("/across-scenarios/quality-strip")
def across_quality_strip(request: Request, analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    """Convergence and missing values over the study period, for the data quality light in the dashboard head."""
    key = (db.path, database_revision(db.db), 'quality strip', analysis)
    return _revalidate(request, Response(_figures_json.get_or_compute(
        key, lambda: JSONResponse(across.quality_timeline(db, analysis)).body), media_type="application/json"))


# Bound retained JSON independently of the number of assets and requested threshold combinations.
_decode_cells = partial(from_json, cache_strings='keys')
# Every key holds the revision of the database, so an entry never outlives its data and needs no expiry.
_cells_json = TTLCache(max_entries=64, ttl_seconds=float('inf'), max_bytes=64 * 1024 * 1024)
_full_cells = TTLCache(max_entries=4, ttl_seconds=float('inf'), max_bytes=128*1024*1024,
                      size_of=lambda cells: 2048+2048*(len(cells['lines'])+len(cells['buses'])) if cells else 0)


class Relevance(BaseModel):
    """The thresholds of the dashboard's evaluation; above FULL_LIST_LIMIT elements only what they make relevant is sent."""
    warning: float = 80.0
    band_lower: float = 0.9
    band_upper: float = 1.1
    margin: float = 0.01
    full: bool = False
    offset: int = Field(0, ge=0)
    limit: int = Field(500, ge=1, le=1000)

    def response(self, request, store, ids, limits, *, batch, span=None):
        band = (self.band_lower, self.band_upper)
        ids = tuple(dict.fromkeys(ids))
        if self.full and len(ids)>2:
            raise HTTPException(422, 'Full summary pages support at most two scenarios per request.')
        marks = ','.join('?' for _ in ids)
        owners = store.db.execute(f'SELECT DISTINCT analysis_id FROM scenarios WHERE id IN ({marks})', ids)
        for (owner,) in owners:
            require_valid(inspect_database(store.path, owner or across.UNASSIGNED))
        # Browsers advertise gzip as a plain token. Leave other encodings/quality
        # preferences to the application's normal compression middleware.
        compress = _accepts_gzip(request)
        limits = tuple(limits)
        key = (store.path, database_revision(store.db), ids, limits, self.warning, band, self.margin, batch, compress, span,
               self.full, self.offset if self.full else None, self.limit if self.full else None)

        tag = _revision_etag(("evaluation-v3", key))
        headers = {"ETag": tag, "Cache-Control": "private, no-cache", "Vary": "Accept-Encoding"}
        if _matches_etag(request, tag, exists=False):
            return Response(status_code=304, headers=headers)

        def render():
            nominal = {}
            result = {}
            def select(cells):
                if cells is None or not self.full:
                    return across.relevant_cells(cells, self.warning, band, self.margin)
                lines,buses=cells['lines'],cells['buses']
                stop=self.offset+self.limit
                # Stable source order is shared by every page of this immutable summary.
                return {**cells,'lines':lines[self.offset:stop],'buses':buses[self.offset:stop],
                        'page':{'offset':self.offset,'limit':self.limit,'lines':len(lines),'buses':len(buses),
                                'next':stop if stop<max(len(lines),len(buses)) else None}}
            for scenario in ids:
                if self.full:
                    def read_complete(scenario=scenario):
                        native=None if span else across._prepared_cells(store.db,scenario,limits,band=band,decode=_decode_cells)
                        native=native if native is not None else across._scenario_cells(store,scenario,limits,span=span,band=band)
                        return across._with_nominal_kv(store.db,scenario,native)
                    complete=_full_cells.get_or_compute((store.path,database_revision(store.db),scenario,limits,span,band),read_complete)
                    result[scenario]=select(complete)
                    continue
                prepared = None if span else across._prepared_cells(store.db, scenario, limits, band=band, decode=_decode_cells)
                if prepared is None:
                    cells = across.scenario_cells(store, scenario, limits, span, band)
                    result[scenario] = select(cells)
                else:
                    listed = select(prepared)
                    result[scenario] = across._with_nominal_kv(store.db, scenario, listed, nominal)
            payload = {"cells": result} if batch else result[ids[0]]
            if payload is None:
                raise HTTPException(404, "Scenario not found.")
            body = JSONResponse(payload).body
            return gzip.compress(body, compresslevel=3, mtime=0) if compress else body

        body = _cells_json.get_or_compute(key, render)
        if _matches_etag(request, tag):
            return Response(status_code=304, headers=headers)
        if compress:
            headers["Content-Encoding"] = "gzip"
        return Response(body, media_type="application/json", headers=headers)


@router.get("/across-scenarios/cells")
def across_cells_batch(
    request: Request,
    ids: list[str] = Query(..., min_length=1, max_length=50),
    over: list[float] = Query(list(across.DEFAULT_LIMITS), min_length=1, max_length=5),
    relevance: Relevance = Depends(),
    start: int | None = None,
    end: int | None = None,
    db=Depends(store),
):
    """Reduced values of several scenarios in one answer; null for a scenario that does not exist (any more). With
    start/end (epoch seconds) every figure covers only that time range (the time filter of the evaluation).

    The dashboard loads the scenarios in a few growing groups instead of one request each: fewer round trips, and each
    group arrives in one piece, so the summary is evaluated a few times instead of once per scenario.
    """
    if start is not None and end is not None and end < start:
        raise HTTPException(422, 'The range ends before it starts.')
    span = (start, end) if start is not None or end is not None else None
    return relevance.response(request, db, ids, over, batch=True, span=span)


@router.get("/across-scenarios/{scenario_id}/cells")
def across_cells(
    request: Request,
    scenario_id: str,
    over: list[float] = Query(list(across.DEFAULT_LIMITS), min_length=1, max_length=5),
    relevance: Relevance = Depends(),
    db=Depends(store),
):
    """Reduced values of one scenario, loaded on demand and cached."""
    return relevance.response(request, db, [scenario_id], over, batch=False)


@router.get("/across-scenarios")
def across_scenarios(
    over: list[float] = Query(list(across.DEFAULT_LIMITS), min_length=1, max_length=5),
    analysis: str | None = Query(None, max_length=200),
    db=Depends(store),
):
    return across.across_scenarios(db, tuple(over), analysis)


def _scope(xgrid, xkv):
    """The excluded grids / nominal voltages of an evaluation request (JSON lists), or 422."""
    try:
        return grids.parse_scope(xgrid, xkv)
    except ValueError as exc:
        raise HTTPException(422, f"xgrid/xkv must be JSON lists: {exc}") from None


@router.get("/across-scenarios/distribution")
def across_distribution(
    analysis: str | None = Query(None, max_length=200),
    metric: str = Query("loading", pattern="^(loading|voltage)$"),
    xgrid: str | None = Query(None, max_length=20000),
    xkv: str | None = Query(None, max_length=2000),
    start: int | None = None,
    end: int | None = None,
    scenarios: list[str] = Query([], max_length=200),
    limit: float = Query(100.0, gt=0, le=1000),
    lo: float = Query(0.0, ge=0, le=1000),
    hi: float = Query(150.0, gt=0, le=1000),
    width: float = Query(10.0, gt=0, le=1000),
    cum_from: float = Query(50.0, ge=0, le=1000),
    cum_to: float = Query(150.0, gt=0, le=1000),
    cum_step: float = Query(5.0, gt=0, le=1000),
    excess_to: float = Query(50.0, gt=0, le=1000),
    excess_width: float = Query(5.0, gt=0, le=1000),
    db=Depends(store),
):
    """Time-weighted histogram and exact cumulative duration curve of REF and the scenarios of one analysis, in the
    scope of the evaluation (grids, nominal voltages, time range), computed on the stored values."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, 'The range ends before it starts.')
    try:
        return JSONResponse(distribution.distribution(
            db, analysis, metric, _scope(xgrid, xkv), start, end, scenarios or None, limit, lo=lo, hi=hi, width=width,
            cum_from=cum_from, cum_to=cum_to, cum_step=cum_step, excess_to=excess_to, excess_width=excess_width))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/across-scenarios/distribution/elements")
def across_distribution_elements(
    analysis: str | None = Query(None, max_length=200),
    metric: str = Query("loading", pattern="^(loading|voltage)$"),
    view: str = Query("full", pattern="^(full|excess|low|high)$"),
    lower: float | None = None,
    upper: float | None = None,
    xgrid: str | None = Query(None, max_length=20000),
    xkv: str | None = Query(None, max_length=2000),
    start: int | None = None,
    end: int | None = None,
    scenarios: list[str] = Query([], max_length=200),
    limit: float = Query(100.0, gt=0, le=1000),
    db=Depends(store),
):
    """The elements behind one class or threshold of the distribution (drill-down): per element the hours in it and the
    highest value, for REF and every scenario."""
    try:
        return JSONResponse(distribution.element_breakdown(
            db, analysis, metric, view, lower, upper, _scope(xgrid, xkv), start, end, scenarios or None, limit))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/across-scenarios/change-distribution")
def across_change_distribution(
    analysis: str | None = Query(None, max_length=200),
    metric: str = Query("loading", pattern="^(loading|voltage)$"),
    xgrid: str | None = Query(None, max_length=20000),
    xkv: str | None = Query(None, max_length=2000),
    start: int | None = None,
    end: int | None = None,
    scenarios: list[str] = Query([], max_length=200),
    width: float = Query(5.0, gt=0, le=1000),
    to: float = Query(50.0, gt=0, le=1000),
    db=Depends(store),
):
    """Distribution of the coincident change against REF in the outage windows, per scenario: histogram and the
    durations of worsening and relief beyond each threshold."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, 'The range ends before it starts.')
    try:
        return JSONResponse(distribution.change_distribution(
            db, analysis, metric, _scope(xgrid, xkv), start, end, scenarios or None, width, to))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


class CriteriaChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    values: dict[str, float]
    name: str = Field('', max_length=200)


@router.get("/criteria")
def criteria_profile(db=Depends(store)):
    """The versioned criteria profile of the open results database: the active version and every earlier one."""
    return criteria.profile(db.path)


@router.post("/criteria")
def criteria_save(change: CriteriaChange, db=Depends(store)):
    """Save the criteria as a new version and make it active; earlier versions stay unchanged."""
    if not settings.ALLOW_DB_SWITCH:
        raise HTTPException(403, "The criteria cannot be changed on this server.")
    try:
        return criteria.save(db.path, change.values, change.name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except OSError as exc:
        raise HTTPException(409, f"The criteria could not be saved next to the database: {exc.strerror}") from None


@router.post("/criteria/{version}/activate")
def criteria_activate(version: int, db=Depends(store)):
    if not settings.ALLOW_DB_SWITCH:
        raise HTTPException(403, "The criteria cannot be changed on this server.")
    try:
        return criteria.activate(db.path, version)
    except KeyError:
        raise HTTPException(404, "No such criteria version.") from None


@router.get("/voltage-levels")
def voltage_levels(analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    """Nominal voltages of the elements of one analysis (default: the newest), with their element count."""
    chosen = across.resolve_analysis(db.db, analysis)
    return timepoint.voltage_levels(db.db, chosen) if chosen and chosen != across.UNASSIGNED else []


@router.get("/maps")
def network_maps():
    """The network maps (SVG exported from Figma) in the folder `maps` next to the results database."""
    return {"folder": str(maps.folder()), "maps": maps.available()}


CGMES_BYTES = 4 * 1024 ** 3


def cgmes_access():
    if not settings.ALLOW_DB_SWITCH:
        raise HTTPException(403, "Der lokale Datenimport ist deaktiviert.")


@router.post("/cgmes/network", dependencies=[Depends(cgmes_access)])
def cgmes_network(files: list[UploadFile] = File(...)):
    """The network of a dropped CGMES data set (XML or ZIP), for the browser to draw. Nothing is kept yet."""
    from app.simulation import cgmes_map
    if sum(file.size or 0 for file in files) > CGMES_BYTES:
        raise HTTPException(413, "Die CGMES-Dateien sind zusammen größer als 4 GiB.")
    try:
        return JSONResponse(cgmes_map.build([(Path(file.filename or "file").name, file.file) for file in files]))
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


class CgmesDrawings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=400)
    views: dict[str, str]
    ids: dict[str, list[str]]


@router.post("/cgmes/maps", dependencies=[Depends(cgmes_access)])
def save_cgmes_maps(body: CgmesDrawings):
    """Keep the drawings as maps of the map folder, linked to the results by mRID."""
    from app.simulation import cgmes_map
    try:
        return {"maps": cgmes_map.save(body.name, body.views, body.ids)}
    except FileExistsError as error:
        raise HTTPException(409, str(error)) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except OSError as error:
        raise HTTPException(409, f"Der Kartenordner ist nicht beschreibbar ({error.strerror or error}).") from None


_map_bytes = TTLCache(max_entries=24, ttl_seconds=600, max_bytes=32 * 1024 * 1024)


def _map_resource(request, revision, render, media_type, headers=None):
    if revision is None:
        raise HTTPException(404, "Map not found.")
    return _encoded_resource(request, revision, render, media_type, _map_bytes, headers)


_course_bytes = TTLCache(max_entries=48, ttl_seconds=600, max_bytes=24 * 1024 * 1024)


def _encoded_resource(request, revision, render, media_type, cache, headers=None):
    tag = _revision_etag(("resource-v3", media_type, revision))
    headers = {**(headers or {}), "ETag": tag, "Cache-Control": "no-cache", "Vary": "Accept-Encoding"}
    if _matches_etag(request, tag, exists=False):
        return Response(status_code=304, headers=headers)
    compress = _accepts_gzip(request)

    def encode():
        body = render()
        return gzip.compress(body, compresslevel=3, mtime=0) if compress else body

    body = cache.get_or_compute((revision, compress), encode)
    if _matches_etag(request, tag):
        return Response(status_code=304, headers=headers)
    if compress:
        headers["Content-Encoding"] = "gzip"
    return Response(body, media_type=media_type, headers=headers)


@router.get("/maps/{name}.svg")
def network_map(request: Request, name: str):
    """One map as stored, with script execution disabled when opened directly."""
    def svg_bytes():
        svg = maps.read(name)
        if svg is None:
            raise FileNotFoundError(name)
        return svg.encode()

    try:
        return _map_resource(request, maps.file_revision(name), svg_bytes, "image/svg+xml", {
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:",
            "X-Content-Type-Options": "nosniff"})
    except FileNotFoundError:
        raise HTTPException(404, "Map not found.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.get("/maps/{name}/match")
def network_map_match(request: Request, name: str, analysis: str | None = Query(None, max_length=200),
                      db=Depends(optional_store)):
    """Which map layer shows which element of the analysis (default: the newest), and what is left over. Works without
    a results database: the drawing's objects are then listed, none assigned."""
    connection = db.db if db is not None else None
    try:
        revision = maps.match_revision(connection, name, analysis)
        return _map_resource(request, revision, lambda: JSONResponse(maps.match(connection, name, revision=revision)).body,
                             "application/json")
    except FileNotFoundError:
        raise HTTPException(404, "Map not found.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.get("/maps/{name}/variations")
def network_map_variations(request: Request, name: str, analysis: str | None = Query(None, max_length=200),
                           db=Depends(optional_store)):
    """The expansion stages of the analysis and which objects of the map they add, remove or switch off, and when."""
    connection = db.db if db is not None else None
    try:
        revision = maps.match_revision(connection, name, analysis)
        return _map_resource(request, revision and ("variations", revision),
                             lambda: JSONResponse(variations.for_map(connection, name, analysis)).body, "application/json")
    except FileNotFoundError:
        raise HTTPException(404, "Map not found.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None


@router.get("/maps/{name}/mapping.csv")
def network_map_mapping(name: str, catalogue: bool = False, analysis: str | None = Query(None, max_length=200),
                        db=Depends(store)):
    chosen = across.resolve_analysis(db.db, analysis)
    output = io.StringIO(newline="")
    try:
        csv.writer(output).writerows(
            [spreadsheet_cell(value) for value in row]
            for row in maps.mapping_rows(db.db, name, chosen, catalogue=catalogue))
    except FileNotFoundError:
        raise HTTPException(404, "Map not found.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return Response("\ufeff" + output.getvalue(), media_type="text/csv",
                    headers={"Cache-Control": "no-store", "Content-Disposition": "attachment"})


class MapMappingImport(BaseModel):
    content: str = Field(min_length=1, max_length=16_000_000)


@router.post("/maps/{name}/mapping")
def save_network_map_mapping(name: str, body: MapMappingImport, analysis: str | None = Query(None, max_length=200),
                             db=Depends(store)):
    if not settings.ALLOW_DB_SWITCH:
        raise HTTPException(403, "Der lokale Datenimport ist deaktiviert.")
    try:
        chosen = across.resolve_analysis(db.db, analysis)
        return {"assigned": maps.import_mapping(db.db, name, chosen, body.content)}
    except FileNotFoundError:
        raise HTTPException(404, "Map not found.") from None
    except (ValueError, csv.Error) as error:
        raise HTTPException(422, str(error)) from None


@router.get("/maps/{name}/values")
def network_map_values(name: str, scenario: str = Query(..., max_length=200), t: int = Query(...),
                       display: bool = False, known_layout: str | None = Query(None, max_length=64), db=Depends(store)):
    """The numbers of every map element at time t (compact columns in the order of the match's `elements`)."""
    try:
        result = maps.values(db, name, scenario, t, display=display, known_layout=known_layout)
    except maps.NoTimeSeries:
        raise HTTPException(409, "This scenario has no QDS time series (n-1 only); the map has no values for it.") from None
    except FileNotFoundError:
        raise HTTPException(404, "Map not found.") from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if result is None:
        raise HTTPException(404, "Map or scenario not found.")
    return JSONResponse(result)


@router.get('/maps/{name}/block')
def network_map_block(request: Request, name: str, scenario: str = Query(..., max_length=200),
                      t: int = Query(...), steps: int = Query(12, ge=1, le=24),
                      known_layout: str | None = Query(None, max_length=64), db=Depends(store)):
    """Optional native Float64 time blocks. The JSON single-time endpoint remains available."""
    started = perf_counter()
    try:
        with MAP_WORKERS:
            result = maps.block(db, name, scenario, t, steps=steps, known_layout=known_layout)
    except maps.NoTimeSeries:
        raise HTTPException(409, 'This scenario has no QDS time series (n-1 only).') from None
    except FileNotFoundError:
        raise HTTPException(404, 'Map not found.') from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if result is None:
        raise HTTPException(404, 'Map or scenario not found.')
    body, meta = result
    tag = _revision_etag(('map-block-v1', hashlib.sha256(body).hexdigest()))
    headers = {'ETag': tag, 'Cache-Control': 'private, no-cache', 'Vary': 'Accept-Encoding',
               'Server-Timing': ','.join(f'{stage};dur={ms:.3f}' for stage,ms in meta['timings'].items()) +
                                f',block;dur={(perf_counter()-started)*1000:.3f}', 'X-Raw-Bytes': str(len(body))}
    if _matches_etag(request, tag):
        return Response(status_code=304, headers=headers)
    if _accepts_gzip(request):
        began = perf_counter()
        body = gzip.compress(body, compresslevel=3, mtime=0)
        headers['Content-Encoding'] = 'gzip'
        headers['Server-Timing'] += f',gzip;dur={(perf_counter()-began)*1000:.3f}'
    return Response(body, media_type=columnar.MEDIA_TYPE, headers=headers)


@router.get("/compare/analyses")
def compare_analyses(a: str = Query(..., max_length=200), b: str = Query(..., max_length=200), db=Depends(store)):
    """Analysis A against B: what makes them comparable (project, study case, engine, period, settings, elements)
    and their scenarios paired by switched-off equipment with the peak values of both."""
    result = compare.compare_analyses(db, a, b)
    if result is None:
        raise HTTPException(404, "Analysis not found.")
    return JSONResponse(result)


@router.get("/compare/scenarios")
def compare_scenarios(
    a: str = Query(..., max_length=200),
    b: str = Query(..., max_length=200),
    metric: str = Query("loading", pattern="^(loading|voltage)$"),
    limit: int = Query(200, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    grid: str | None = Query(None, max_length=200),
    q: str | None = Query(None, max_length=200),
    kv: float | None = None,
    xgrid: str | None = Query(None, max_length=20000),
    xkv: str | None = Query(None, max_length=2000),
    db=Depends(store),
):
    """Scenario A against B (also from different analyses): every element with its value in both and the change
    B - A, largest change first, paged; with the checks that tell how comparable the two are."""
    result = compare.compare_scenarios(db, a, b, metric, limit, offset, grid, q, kv, _scope(xgrid, xkv))
    if result is None:
        raise HTTPException(404, "Scenario not found.")
    return JSONResponse(result)


@router.get("/scenarios/{scenario_id}/times")
def scenario_times(request: Request, scenario_id: str, top: int = Query(10, ge=1, le=100), points: int = Query(2000, ge=10, le=50000),
                   start: int | None = Query(None, description="Range start, epoch seconds (inclusive)"),
                   end: int | None = Query(None, description="Range end, epoch seconds (inclusive)"),
                   grid: str | None = Query(None, max_length=500), kv: float | None = None,
                   xgrid: str | None = Query(None, max_length=20000), xkv: str | None = Query(None, max_length=2000),
                   db=Depends(store)):
    """Per time the extremes and violation counts of REF and the scenario (reduced to `points` worst-per-interval
    values when longer), and its most critical times at full resolution; `start`/`end` cut it to a time range."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, "The range ends before it starts.")
    def render():
        result = timepoint.scenario_times(db, scenario_id, top, points, start, end, grid, kv, _scope(xgrid, xkv))
        if result is None:
            raise HTTPException(404, "Scenario not found.")
        return JSONResponse(result).body

    key = ("course", database_revision(db.db), scenario_id, top, points, start, end, grid, kv, xgrid, xkv)
    return _encoded_resource(request, key, render, "application/json", _course_bytes)



@router.get("/scenarios/{scenario_id}/areas")
def scenario_areas(scenario_id: str,
                   start: int | None = Query(None, description="Range start, epoch seconds (inclusive)"),
                   end: int | None = Query(None, description="Range end, epoch seconds (inclusive)"),
                   points: int = Query(1500, ge=10, le=20000), db=Depends(store)):
    """Load, generation, net, flows between areas and transit per area of the scenario and its REF; with
    `capability` saying what the recorded variables allow and which are missing."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, "The range ends before it starts.")
    result = areas.area_view(db, scenario_id, start, end, points)
    if result is None:
        raise HTTPException(404, "Scenario not found.")
    return JSONResponse(result)


@router.get("/scenarios/{scenario_id}/n1-pairs")
def scenario_n1_pairs(scenario_id: str,
                      kind: str = Query("(n-1)'", pattern="^(n-1|\\(n-1\\)')$"),
                      start: int | None = Query(None, description="Range start, epoch seconds (inclusive)"),
                      end: int | None = Query(None, description="Range end, epoch seconds (inclusive)"),
                      limit: int = Query(100, ge=1, le=100_000),
                      grid: str | None = Query(None, max_length=200), kv: float | None = None,
                      equipment: str = Query('all', pattern='^(all|line|transformer)$'),
                      element_ids: str | None = Query(None, max_length=20_000), db=Depends(store)):
    """Which contingency overloads which branch: per pair the loading before and after the contingency and the
    hours above the limit, worst first. kind "(n-1)'" with the scenario's planned outages, "n-1" without; grid and
    kv keep the pairs whose overloaded branch lies there."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, "The range ends before it starts.")
    chosen = [item for item in (element_ids or '').split(',') if item]
    result = gridlens_store.n1_pairs(db.db, scenario_id, kind, start, end, limit, grid, kv, equipment, chosen)
    if result is None:
        raise HTTPException(404, "The scenario has no such n-1 sweep.")
    return JSONResponse(result)


@router.get("/scenarios/{scenario_id}/n1-course")
def scenario_n1_course(scenario_id: str,
                       kind: str = Query("(n-1)'", pattern="^(n-1|\\(n-1\\)')$"),
                       metric: str = Query("loading", pattern="^(loading|voltage)$"),
                       start: int | None = Query(None, description="Range start, epoch seconds (inclusive)"),
                       end: int | None = Query(None, description="Range end, epoch seconds (inclusive)"),
                       grid: str | None = Query(None, max_length=200), kv: float | None = None,
                       equipment: str = Query('all', pattern='^(all|line|transformer)$'),
                       element_ids: str | None = Query(None, max_length=20_000), db=Depends(store)):
    """The n-1 sweep over its study times: per time the worst value with its element and contingency and how many cells,
    elements and contingencies are beyond a limit; the contingencies that did not converge; method and coverage."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, "The range ends before it starts.")
    chosen = [item for item in (element_ids or '').split(',') if item]
    result = gridlens_store.n1_course(db.db, scenario_id, kind, metric, start, end, grid, kv, equipment, chosen)
    if result is None:
        raise HTTPException(404, "The scenario has no such n-1 sweep.")
    return JSONResponse(result)


@router.get("/scenarios/{scenario_id}/n1-states")
def scenario_n1_states(scenario_id: str, xgrid: str | None = Query(None, max_length=20000),
                       xkv: str | None = Query(None, max_length=2000), start: int | None = None,
                       end: int | None = None,
                       tolerance: float = Query(sweeps.CHANGE_TOLERANCE, ge=0, le=100), db=Depends(store)):
    """The overloaded branches of the n-1 and (n-1)' sweep of one scenario in the evaluation scope: the two lower
    states of the network state matrix, and what (n-1)' changes against n-1 per contingency and study time. An overload
    counts as worsened or improved when it changes by more than `tolerance` percentage points."""
    if start is not None and end is not None and end < start:
        raise HTTPException(422, "The range ends before it starts.")
    scope = _scope(xgrid, xkv)
    key = (db.path, database_revision(db.db), 'n-1 states', scenario_id, scope, start, end, tolerance)
    return Response(_figures_json.get_or_compute(key, lambda: JSONResponse(
        gridlens_store.n1_states(db.db, scenario_id, scope, start, end, tolerance)).body), media_type="application/json")


@router.get("/scenarios/{scenario_id}/snapshot")
def scenario_snapshot(
    scenario_id: str,
    t: int,
    metric: str = Query("loading", pattern="^(loading|voltage)$"),
    limit: int = Query(50, ge=1, le=100_000),  # a network map asks for every element at once
    offset: int = Query(0, ge=0),
    grid: str | None = Query(None, max_length=200),
    kv: float | None = None,
    xgrid: str | None = Query(None, max_length=20000),
    xkv: str | None = Query(None, max_length=2000),
    db=Depends(store),
):
    """Every element of the scenario at one time against REF, most critical first, in pages."""
    result = timepoint.snapshot(db, scenario_id, t, metric, limit, offset, grid, kv, _scope(xgrid, xkv))
    if result is None:
        raise HTTPException(404, "Scenario not found.")
    return JSONResponse(result)


@router.get("/scenarios/{scenario_id}/restore-package")
def restore_package(scenario_id: str, t: int | None = None, db=Depends(store)):
    """What PowerFactory needs to rebuild the scenario (optionally one time of it), with its limitations."""
    result = timepoint.restore_package(db, scenario_id, t)
    if result is None:
        raise HTTPException(404, "Scenario not found.")
    return result


@router.get("/assets/{element_id}")
def asset(element_id: str, analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    """One element across the scenarios of an analysis: master data, key figures, n-1 per case."""
    result = timepoint.asset(db, element_id, analysis)
    if result is None:
        raise HTTPException(404, "Element not found in this analysis.")
    return JSONResponse(result)


@router.get("/grids")
def grid_list(db=Depends(store)):
    """Grids (ElmNet) of the stored elements, for the grid filter; "" collects elements without a grid."""
    return grids.grids(db.db, db.path)


@router.get("/facilities")
def scenarios(analysis: str | None = Query(None, max_length=200), repo=Depends(get_repository)):
    offered = across.current_run_ids(repo.db, analysis)
    return [
        {"id": r["id"], "name": r["name"] + ("" if r["status"] == "completed" else " (" + r["status"].replace("_", " ") + ")"),
         "project": r["project"]}
        for r in repo.runs()
        if offered is None or r["id"] in offered
    ]


@router.get("/facilities/{run_id}/components")
def elements(
    run_id: str,
    q: str | None = Query(None, max_length=200),
    grid: str | None = Query(None, max_length=200),
    kv: float | None = None,
    limit: int | None = Query(None, ge=1, le=5000),
    repo=Depends(get_repository),
):
    """The elements of one run, optionally filtered by name or class (`q`), grid and nominal voltage, at most `limit`.

    X-Total-Count gives the number of matches, so a client can tell a complete list from one page of a large one.
    """
    repo.run(run_id)  # an unknown run is a 404, as before
    owner = repo.tuples("SELECT assessment_id FROM assessment_results WHERE analysis_run_id = ? LIMIT 1", (run_id,))
    conditions, params = ["e.run_id = ?"], [run_id]
    if q:
        conditions.append("(e.name LIKE ? ESCAPE '\\' OR e.className LIKE ? ESCAPE '\\')")
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [pattern, pattern]
    if grid is not None:
        conditions.append(
            "instr(e.path, '\\' || ? || '.ElmNet\\') > 0" if grid else "instr(e.path, '.ElmNet') = 0")
        if grid:
            params.append(grid)
    if kv is not None:
        conditions.append("g.nominal_kv = ?")
        params.append(kv)
    source = (
        # The analysis is looked up once (a reused case repeats the assessment_results row of its run).
        "FROM analysis_elements e LEFT JOIN elements g ON g.assessment_id = ? AND g.element_id = e.id WHERE "
        + " AND ".join(conditions)
    )
    params = [owner[0][0] if owner else None] + params
    total = repo.tuples("SELECT COUNT(*) " + source, params)[0][0]
    rows = repo.tuples("SELECT e.id, e.name, e.className, e.path, g.nominal_kv " + source + " ORDER BY e.name, e.id"
                       + (" LIMIT ?" if limit else ""), params + ([limit] if limit else []))
    return JSONResponse([
        {
            "id": data.component_id(run_id, element_id),
            "facility_id": run_id,
            "name": name,
            "class_name": class_name,
            "grid": grids.grid_name(path),
            "nominal_kv": nominal_kv,
        }
        for element_id, name, class_name, path, nominal_kv in rows
    ], headers={"X-Total-Count": str(total)})


@router.get("/components/{identifier}/measurement-types")
def measurements(identifier: str, repo=Depends(get_repository)):
    run_id, element = data.resolve(repo, identifier)
    rows = repo._all(
        "SELECT m.id,m.unit FROM analysis_metrics m JOIN analysis_series se ON se.run_id=m.run_id AND se.metric_id=m.id WHERE m.run_id=? AND se.element_id=?",
        (run_id, element["id"]),
    )
    return [
        {"type": data.METRIC_CODES.get(r["id"], r["id"]), "unit": r["unit"]}
        for r in rows
    ] + redispatch_signals.available(repo.db, run_id, element["id"])


@router.get("/timeseries/aggregate/resolutions")
def resolutions():
    return [
        {"seconds": s, "label": label}
        for s, label in [
            (0, "Original resolution"),
            (900, "15 minutes"),
            (3600, "Hourly"),
            (86400, "Daily"),
        ]
    ]


@router.get("/timeseries/raw/{identifier}/{code}")
def raw(
    request: Request,
    identifier: str,
    code: str,
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(50000, ge=1, le=50000),
    cursor: str | None = None,
    compact: bool = False,
    repo=Depends(get_repository),
):
    def render():
        return JSONResponse(data.timeseries(repo, identifier, code, start, end,
                                            limit=limit, cursor=cursor, compact=compact)).body

    key = ("raw", database_revision(repo.db), identifier, code, start, end, limit, cursor, compact)
    return _encoded_resource(request, key, render, "application/json", _course_bytes)



@router.get("/timeseries/aggregate/{identifier}/{code}")
def aggregate(
    identifier: str,
    code: str,
    start: str | None = None,
    end: str | None = None,
    bucket: int = Query(..., ge=1),
    aggregation_method: str = "MINMAX",
    repo=Depends(get_repository),
):
    return JSONResponse(data.timeseries(
        repo, identifier, code, start, end, bucket, aggregation_method
    ))


@router.get("/analytics/{identifier}/{code}/{kind}")
def metric_analysis(
    identifier: str,
    code: str,
    kind: str,
    start: str | None = None,
    end: str | None = None,
    group_by: str = "hour",
    threshold: float = Query(100, allow_inf_nan=False),
    repo=Depends(get_repository),
):
    # Large answers (a year of 15-minute values): sent as they are, FastAPI would first walk every point once more.
    return JSONResponse(data.metric_analytics(
        repo, identifier, code, kind, start, end, group_by, threshold
    ))


@router.get("/analytics/{identifier}/{kind}")
def component_analysis(
    identifier: str,
    kind: str,
    start: str | None = None,
    end: str | None = None,
    types: str | None = None,
    repo=Depends(get_repository),
):
    # Large answers (a year of 15-minute values): sent as they are, FastAPI would first walk every point once more.
    return JSONResponse(data.component_analytics(
        repo, identifier, kind, start, end, types
    ))


@router.get('/network/equipment-availability')
def network_equipment_availability(element: str = Query(..., min_length=1, max_length=200),
                                   analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    return equipment_availability.availability(db, analysis, element)


@router.get('/network/equipment-clock')
def network_equipment_clock(element: str = Query(..., min_length=1, max_length=200),
                            scenario: str = Query(..., min_length=1, max_length=200),
                            metric: str = Query(..., pattern='^(loading|voltage|active_power|reactive_power|cost|energy)$'),
                            analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    try:
        return equipment_availability.clocks(db, analysis, element, scenario, metric)
    except equipment_availability.ClockTooLargeError as error:
        raise HTTPException(413, str(error)) from error
    except ValueError as error:
        raise HTTPException(404, str(error)) from error


@router.get('/network/equipment-totals')
def network_equipment_totals(element: str = Query(..., min_length=1, max_length=200),
                             scenario: str = Query(..., min_length=1, max_length=200),
                             start: int | None = Query(None), end: int | None = Query(None),
                             analysis: str | None = Query(None, max_length=200), db=Depends(store)):
    try:
        return equipment_totals.totals(db, analysis, element, scenario, start, end)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error


@router.get('/network/equipment-connections')
def network_equipment_connections(element: str = Query(..., min_length=1, max_length=200),
                                  analysis: str | None = Query(None, max_length=200),
                                  offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200), db=Depends(store)):
    result = equipment_topology.connections(db, analysis, element, offset, limit)
    if result is None:
        raise HTTPException(404, 'Betriebsmittel in dieser Berechnung nicht gefunden.')
    return result
