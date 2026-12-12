"""Local PowerFactory scenario dashboard; original DashB presentation."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
import threading
import uuid
import sqlite3
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.middleware.gzip import GZipMiddleware
from app.analysis.bootstrap import initialize_analysis, get_repository, close_repositories
from app.simulation.routes import router as simulation_router
from app.simulation.gridlens_routes import router as gridlens_router
from app.simulation.store import ScenarioStore
from app.simulation import across, grids, network, settings, timepoint
from app.core.errors import DashboardError
from app import database_problems
from app.core.validation import report, schema_errors
from app.analysis.validation import inspect_database
from fastapi.exceptions import RequestValidationError
from pydantic import TypeAdapter
from app.core.security import LocalOnlyMiddleware


def _warm_caches(path):
    """Fill the caches of the filter bar (grids, voltage levels of the newest analysis) in the background, so the first
    visit after a start does not wait for them (0.9 s with 30,000 elements). Results are immutable after the import,
    and the keys are those of the routes; a failure only means the first request computes them itself."""
    try:
        store = ScenarioStore(path)
        try:
            grids.grids(store.db, store.path)
            analysis = across.resolve_analysis(store.db, None)
            if analysis and analysis != across.UNASSIGNED:
                timepoint.voltage_levels(store.db, analysis)
            # The data validation every route checks first (a raw scan of every run file): started here, the first
            # request waits only for the rest of it, and requests arriving meanwhile share this one check.
            inspect_database(path)
            if analysis and analysis != across.UNASSIGNED:
                inspect_database(path, analysis)
                # Per grid/voltage-level figures of every run: one raw scan each, then any grid scope of the time
                # courses, the map timeline and the hour view is combined from them without scanning again.
                for run_id in dict.fromkeys(r for _row, runs in network._scenarios(store, analysis) for r in runs.values()):
                    timepoint.warm_groups(store, run_id)
        finally:
            store.close()
    except Exception:  # never let warming affect the server
        pass


@asynccontextmanager
async def lifespan(app):
    existing = Path(settings.ANALYSIS_DB_PATH).is_file()
    usable = not existing or not inspect_database(settings.ANALYSIS_DB_PATH, upgrade=True)['errors']
    try:
        if usable:
            initialize_analysis()
        if usable and settings.ANALYSIS_MODE == "sqlite":
            store = ScenarioStore(settings.ANALYSIS_DB_PATH)
            store.close()
            threading.Thread(target=_warm_caches, args=(settings.ANALYSIS_DB_PATH,), name="warm-caches", daemon=True).start()
    except (OSError, sqlite3.Error) as error:
        # An unreachable results database must not stop the server: the network map is drawn from its SVG alone,
        # and every view that needs the database reports the problem itself.
        logging.getLogger("outage-assessment").warning(
            "Results database %s is not available (%s); the network map still works from its SVG.",
            settings.ANALYSIS_DB_PATH, error)
    try:
        yield
    finally:
        close_repositories()


app = FastAPI(title="Multi-Source Intelligence Dashboard", lifespan=lifespan)
# Level 6 instead of the default 9: a third of the CPU time for 4 % more bytes; the dashboard asks for every scenario
# on each visit, usually on this PC.
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
if settings.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
app.include_router(simulation_router)
app.include_router(gridlens_router)


@app.middleware("http")
async def request_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Request-ID"] = uuid.uuid4().hex
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers.setdefault("Content-Security-Policy", (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-src 'none'; frame-ancestors 'none'; form-action 'self'"
    ))
    return response


app.add_middleware(LocalOnlyMiddleware)


@app.exception_handler(DashboardError)
async def domain_error(request: Request, exc: DashboardError):
    return JSONResponse(
        status_code=exc.http_status,
        content={
            "detail": exc.message,
            "message": exc.message,
            "error_code": exc.error_code,
            "details": exc.details,
            "suggested_action": exc.suggested_action,
        },
    )


@app.exception_handler(RequestValidationError)
async def request_validation_error(request: Request, exc: RequestValidationError):
    result = report(request.url.path)
    field = getattr(request.scope.get('route'), 'body_field', None)
    schema = TypeAdapter(field.field_info.annotation).json_schema() if field else {}
    schema_errors(result, exc.errors(), {'properties': {'body': schema}, '$defs': schema.get('$defs', {})})
    return JSONResponse(status_code=422, content={
        'detail': 'Die API-Anfrage entspricht nicht dem Backend-Schema.', 'error_code': 'REQUEST_VALIDATION_FAILED',
        'details': {'validation': result},
    })


# A results file of another schema version (OutdatedDatabaseError) answers 409 with code database_outdated/_invalid.
database_problems.register(app)


@app.exception_handler(sqlite3.DatabaseError)
async def database_failure(request: Request, exc: sqlite3.DatabaseError):
    unreadable = database_problems.from_sqlite(exc, settings.ANALYSIS_DB_PATH)
    if unreadable:  # SQLite says the file is no database: invalid, not a temporary outage
        return JSONResponse(status_code=database_problems.HTTP_STATUS, content=unreadable)
    return JSONResponse(status_code=503, content={
        'detail': 'Die Datenbank ist derzeit nicht verfügbar. Zugriff, Dateiberechtigungen und laufende Schreibvorgänge prüfen.',
        'error_code': 'DATABASE_UNAVAILABLE',
    })


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/health/ready")
def ready():
    structural = inspect_database(settings.ANALYSIS_DB_PATH, upgrade=True)
    if structural['errors']:
        # The server is available to explain invalid data; it must not prevent the launcher opening that explanation.
        return {'status': 'ready', 'analysis': 'invalid', 'validation': structural,
                'database_problem': database_problems.inspect(settings.ANALYSIS_DB_PATH),
                'mode': settings.ANALYSIS_MODE, 'database_path': settings.ANALYSIS_DB_PATH}
    get_repository()._all("SELECT 1")
    return {"status": "ready", "analysis": "ready", "mode": settings.ANALYSIS_MODE, "database_path": settings.ANALYSIS_DB_PATH}


DIST = Path(__file__).resolve().parents[2] / "frontend/dist"


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path == "favicon.ico":
        return Response(status_code=204)
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "API route not found.")
    candidate = (DIST / path).resolve()
    if candidate.is_relative_to(DIST.resolve()) and candidate.is_file():
        # Vite names every file under assets/ by its content hash: a new build gets new names, so the browser may
        # keep them for good instead of asking again on every visit. index.html stays no-cache and links the new names.
        if path.startswith("assets/"):
            return FileResponse(candidate, headers={"Cache-Control": "public, max-age=31536000, immutable"})
        return FileResponse(candidate)
    if not path.rsplit("/", 1)[-1].count(".") and (DIST / "index.html").is_file():
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
    raise HTTPException(
        404, "Build frontend with npm run build, or use the development launcher."
    )
