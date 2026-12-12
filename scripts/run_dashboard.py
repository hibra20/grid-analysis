"""Start the dashboard; choose the results database in its existing database dialog."""

import argparse
from contextlib import nullcontext
from pathlib import Path
import tempfile

from dashboard_launcher import launch_dashboard, open_browser_nonblocking


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="Optional existing results database; otherwise select one in the dashboard.")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    from app.analysis.bootstrap import close_repositories, select_database
    from app.analysis.schema import OutdatedDatabaseError
    from app.simulation.store import ScenarioStore

    # A blank session never opens or creates a results database in the user's data directory.
    with (tempfile.TemporaryDirectory(prefix="outage-assessment-session-") if args.db is None else nullcontext(None)) as session:
        if args.db is None:
            database = Path(session) / "empty.sqlite3"
            ScenarioStore(str(database)).close()
        else:
            path = args.db.expanduser().resolve()
            try:
                database = Path(select_database(str(path)))
            except (ValueError, OutdatedDatabaseError) as exc:
                parser.error(f"{exc} ({path})")
            finally:
                close_repositories()
        dashboard = launch_dashboard(database, port=args.port, open_browser=False)
        url = dashboard["url"] + ("/?openDatabase=1" if args.db is None else "")
        if not args.no_browser:
            open_browser_nonblocking(url)
        print("Multi-Source Intelligence Dashboard", flush=True)
        print("Dashboard: " + url, flush=True)
        if args.db is None:
            print("Choose the results database in the dashboard dialog (Datenbank).", flush=True)
        print("Ctrl+C stops this dashboard server.", flush=True)
        try:
            code = dashboard["process"].wait()
            if code:
                raise RuntimeError("Dashboard stopped. Log: " + dashboard["log"])
        except KeyboardInterrupt:
            pass
        finally:
            if dashboard["process"].poll() is None:
                dashboard["process"].terminate()
                dashboard["process"].wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
