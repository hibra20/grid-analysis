"""Standard-library launcher shared by ComPython and local command-line tools."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parents[1]


def dashboard_python(root=ROOT):
    return (
        root
        / "backend/.venv"
        / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    )


def validate_installation(root=ROOT, python=None):
    interpreter = Path(python) if python else dashboard_python(root)
    if not interpreter.is_file():
        raise RuntimeError(
            f"Backend is missing: {interpreter} does not exist. Run scripts/setup.ps1 (Windows) or scripts/start-dashboard.command (macOS) first."
        )
    build = root / "frontend/dist/index.html"
    if not build.is_file():
        raise RuntimeError(
            f"Frontend build is missing: {build} does not exist (frontend/dist is not part of git). "
            "Run scripts/setup.ps1 -RebuildFrontend, or copy the frontend\\dist folder from a working copy of this project."
        )
    return interpreter


def lan_urls(port, host="127.0.0.1"):
    """The dashboard is available on this PC only."""
    return []


def _local(port):
    return f"http://127.0.0.1:{port}"


def read_state(database):
    path = Path(database).with_suffix(".dashboard.json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def serves_database(url, database, timeout=0.7):
    """True when a dashboard server at `url` is ready and serves exactly this database."""
    try:
        with urlopen(url + "/api/health/ready", timeout=timeout) as response:
            ready = json.load(response)
        return ready.get("status") == "ready" and Path(ready["database_path"]).resolve() == Path(database).resolve()
    except (OSError, ValueError, KeyError):
        return False


def open_browser_nonblocking(url):
    """Open the browser without ever stalling the calling script (webbrowser.open can block on macOS)."""
    try:
        if os.name == "nt":
            os.startfile(url)  # returns at once
        else:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    except Exception:
        pass


def _rotate(log_path, limit=5 * 1024 * 1024):
    try:
        if log_path.is_file() and log_path.stat().st_size > limit:
            log_path.replace(log_path.with_suffix(log_path.suffix + ".1"))
    except OSError:
        pass


def _detached_options():
    if os.name != "nt":
        return {"start_new_session": True}
    # Outlive the PowerFactory process: no console, own process group, out of its job object when allowed.
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    return {"creationflags": flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)}


def _choose_port(host, port, notes):
    """The fixed port when it is free, otherwise any free one (noted in `notes`)."""
    with socket.socket() as sock:
        if os.name != "nt":
            # A just stopped server leaves its port in TIME_WAIT; uvicorn binds it again (it sets SO_REUSEADDR), so
            # the check must too, or every quick restart lands on a random port. Not on Windows: there the option
            # would let two servers share a port.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return sock.getsockname()[1]
        except OSError:
            if not port:
                raise
    notes.append(f"Port {port} is in use; a free port is used instead.")
    with socket.socket() as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def _spawn_server(command, root, env, log, notes):
    options = dict(cwd=root / "backend", env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    try:
        return subprocess.Popen(command, **options, **_detached_options())
    except OSError:
        # Breaking away from the caller's job object can be forbidden; retry as a plain child.
        fallback = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        process = subprocess.Popen(command, **options, **fallback)
        notes.append("The server is tied to the calling process; set up autostart for permanent operation.")
        return process


def _wait_until_serving(process, url, database, log_path):
    """Block until the server answers for `database`; stop it and raise when it cannot."""
    try:
        for _ in range(150):
            if process.poll() is not None:
                raise RuntimeError("Dashboard stopped. Log: " + str(log_path))
            if serves_database(url, database, timeout=0.5):
                return
            time.sleep(0.1)
        raise RuntimeError("Dashboard did not start in time. Log: " + str(log_path))
    except BaseException:
        process.terminate()
        process.wait(timeout=5)
        raise


def start_dashboard(
    database_path,
    *,
    port=0,
    python=None,
    root=ROOT,
    host="127.0.0.1",
    reuse=False,
    production=False,
):
    """Start the dashboard server for one database, or find the one that already serves it, without waiting.

    The server starts while the caller goes on working (the PowerFactory script calculates meanwhile);
    wait_for_dashboard() then waits for it and opens the browser. With `reuse=True` a running server for
    the same database is kept (it follows new results by itself) instead of starting a second one. A busy
    fixed port for a different server falls back to a free one and says so in `notes`.
    """
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("The dashboard is local only; use a loopback host.")
    interpreter = validate_installation(root, python)
    database = Path(database_path).expanduser().resolve()
    if not database.is_file():
        raise RuntimeError("Results database does not exist: " + str(database))
    log_path = database.parent / (database.stem + ".dashboard.log")
    handle = {"database": database, "host": host, "log": str(log_path), "notes": [], "process": None, "reused": True}
    if reuse:
        state = read_state(database)
        if state and serves_database(state.get("url", ""), database):
            return dict(handle, port=int(state["port"]), pid=state.get("pid"))
        if port and serves_database(_local(port), database):
            return dict(handle, port=port, pid=None)

    chosen = _choose_port(host, port, handle["notes"])
    env = {**os.environ, "ANALYSIS_MODE": "sqlite", "ANALYSIS_DB_PATH": str(database)}
    if production:
        env["APP_ENV"] = "production"
    _rotate(log_path)
    command = [str(interpreter), "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(chosen)]
    with log_path.open("a", encoding="utf-8") as log:
        process = _spawn_server(command, root, env, log, handle["notes"])
    return dict(handle, port=chosen, pid=process.pid, process=process, reused=False, waiting=True)


def wait_for_dashboard(handle, open_browser=True):
    """Wait until the server of `handle` serves its database, record it and open the browser."""
    url = _local(handle["port"])
    if handle.get("waiting"):
        _wait_until_serving(handle["process"], url, handle["database"], Path(handle["log"]))
        handle["waiting"] = False
        state = {"pid": handle["pid"], "url": url, "port": handle["port"], "host": handle["host"],
                 "database": str(handle["database"]), "log": handle["log"]}
        (handle["database"].parent / (handle["database"].stem + ".dashboard.json")).write_text(
            json.dumps(state, indent=2), encoding="utf-8")
    if open_browser:
        open_browser_nonblocking(url)
    return {
        "pid": handle["pid"],
        "url": url,
        "lan_urls": lan_urls(handle["port"], handle["host"]),
        "log": handle["log"],
        "process": handle["process"],
        "reused": handle["reused"],
        "notes": handle["notes"],
    }


def stop_started_dashboard(handle):
    """Stop a server that start_dashboard() started and nobody was shown; a reused server keeps running."""
    process = handle.get("process") if handle else None
    if process is not None and handle.get("waiting") and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


def launch_dashboard(
    database_path,
    *,
    port=0,
    python=None,
    open_browser=True,
    root=ROOT,
    host="127.0.0.1",
    reuse=False,
    production=False,
):
    """Start the dashboard server for one database (or reuse it, see start_dashboard) and wait until it serves."""
    handle = start_dashboard(database_path, port=port, python=python, root=root, host=host, reuse=reuse,
                             production=production)
    return wait_for_dashboard(handle, open_browser)


def main(argv=None):
    """Show the results already in the database, without PowerFactory (scripts/start-dashboard.ps1)."""
    import argparse
    import appconfig  # beside this file

    parser = argparse.ArgumentParser(description="Open the dashboard for existing results. Nothing is calculated.")
    parser.add_argument("--db", help="results database (default: from the configuration)")
    parser.add_argument("--port", type=int)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    try:
        config = appconfig.load(ROOT)
        database = Path(args.db or config["database"]).expanduser().resolve()
        if not args.db and not database.is_file():
            import run_dashboard  # beside this file
            print("No results database at " + str(database) + ". Choose one in the dashboard.", flush=True)
            return run_dashboard.main(["--port", str(args.port or config["port"])]
                                      + (["--no-browser"] if args.no_browser else []))
        handle = start_dashboard(database, host=config["host"], port=args.port or config["port"], root=ROOT,
                                 reuse=True, production=config["production"])
        result = wait_for_dashboard(handle, open_browser=not args.no_browser)
    except (OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    for note in result["notes"]:
        print(note)
    print("Dashboard: " + result["url"] + (" (was already running)" if result["reused"] else ""))
    print("Database:  " + str(database))
    return 0


if __name__ == "__main__":
    sys.exit(main())
