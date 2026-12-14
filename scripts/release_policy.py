"""File selection shared by release packaging and repository hygiene checks."""

from pathlib import PurePosixPath
import re

# Only these trees admit recursively discovered files, and only the extensions below.
PRODUCT_TREES = {
    "backend/app": frozenset({".py", ".sql"}),
    "frontend/dist": frozenset(
        {
            ".html",
            ".js",
            ".css",
            ".svg",
            ".png",
            ".ico",
            ".woff",
            ".woff2",
            ".ttf",
            ".webp",
            ".jpg",
            ".jpeg",
            ".json",
            ".txt",
        }
    ),
}
PRODUCT_FILES = (
    "backend/pyproject.toml",
    "backend/constraints.txt",
    "powerfactory/start_assessment.py",
    "powerfactory/gridlens_runtime.py",
    "powerfactory/gridlens_parts/configuration.py",
    "powerfactory/gridlens_parts/powerfactory_access.py",
    "powerfactory/gridlens_parts/settings.py",
    "powerfactory/gridlens_parts/n1_native.py",
    "powerfactory/gridlens_parts/reporting.py",
    "powerfactory/gridlens_parts/evaluation.py",
    "powerfactory/gridlens_parts/report_tables.py",
    "powerfactory/gridlens_parts/diagnostics.py",
    "powerfactory/gridlens_parts/planning.py",
    "powerfactory/gridlens_parts/case_editor.py",
    "powerfactory/gridlens_parts/qt_toolkit.py",
    "powerfactory/gridlens_parts/case_window.py",
    "powerfactory/gridlens_parts/qds.py",
    "powerfactory/gridlens_parts/contingency.py",
    "powerfactory/gridlens_parts/request.py",
    "powerfactory/gridlens_parts/orchestration.py",
    "powerfactory/gridlens_dashboard.py",
    "powerfactory/first_run.py",
    "scripts/appconfig.py",
    "scripts/dashboard_launcher.py",
    "scripts/serve.py",
    "scripts/first_run.ps1",
    "scripts/setup.ps1",
    "scripts/setup.cmd",
    "scripts/stop-dashboard.ps1",
    "scripts/stop-dashboard.cmd",
    "scripts/uninstall.ps1",
    "scripts/start-dashboard.ps1",
    "scripts/start-dashboard.cmd",
    "scripts/start-dashboard.command",
    "scripts/setup.command",
)
OPTIONAL_FILES = frozenset({"LICENSE", "LICENSE.txt", "NOTICE"})
GENERATED_FILES = frozenset({"THIRD_PARTY_NOTICES.txt", "release-info.json"})
FORBIDDEN_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".tools",
        ".aws",
        ".vscode",
        "tests",
        "docs",
        "documentation",
        "testdata",
        "benchmarks",
        "prompts",
        "skills",
        ".agents",
        ".codex",
        ".claude",
        ".21st",
        ".cursor",
        "superpowers",
    }
)
LOCAL_NOTES = frozenset(
    {
        "release.md",
        "custom-charts.md",
        "todos.md",
        "errors.md",
        "issues.md",
        "release_open_items.md",
        "security_best_practices_report.md",
    }
)
INSTRUCTION_NAMES = frozenset(
    {"skill.md", "agents.md", "claude.md", "gemini.md", "copilot-instructions.md"}
)


def instruction_path(name):
    path = PurePosixPath(name.replace("\\", "/"))
    parts = {part.lower() for part in path.parts}
    base = path.name.lower()
    return (
        bool(
            parts
            & {
                "prompts",
                "skills",
                ".agents",
                ".codex",
                ".claude",
                ".21st",
                ".cursor",
                "superpowers",
            }
        )
        or base in INSTRUCTION_NAMES
        or bool(re.search(r"(^|[-_.])(prompt|prompts|skill|skills)([-_.]|$)", base))
        or name.lower()
        in {
            "release.md",
            "custom-charts.md",
            "errors.md",
            "issues.md",
            "todos.md",
            "release_open_items.md",
        }
    )


def prohibited(name):
    path = PurePosixPath(name)
    lower = path.name.lower()
    return (
        path.is_absolute()
        or ".." in path.parts
        or "\\" in name
        or ":" in name
        or bool({p.lower() for p in path.parts} & FORBIDDEN_PARTS)
        or path.suffix.lower() in {".md", ".rst", ".adoc", ".pdf"}
        or lower.startswith(("readme.", "changelog.", "release_notes."))
        or instruction_path(name)
        or name.lower() in LOCAL_NOTES
        or lower.startswith(".env")
        and lower != ".env.example"
        or lower
        in {"assessment.config.json", "outage-assessment.config.json", ".ds_store"}
        or any(
            lower.endswith(suffix)
            for suffix in (
                ".pyc",
                ".pyo",
                ".db",
                ".sqlite3",
                ".sqlite3-wal",
                ".sqlite3-shm",
                ".log",
                ".map",
                ".zip",
                ".pem",
                ".key",
            )
        )
    )


def admitted(name, *, offline=False):
    if prohibited(name):
        return False
    if name in PRODUCT_FILES or name in OPTIONAL_FILES or name in GENERATED_FILES:
        return True
    if (
        offline
        and PurePosixPath(name).parent == PurePosixPath("wheelhouse")
        and name.endswith(".whl")
    ):
        return True
    return any(
        name.startswith(tree + "/") and PurePosixPath(name).suffix.lower() in extensions
        for tree, extensions in PRODUCT_TREES.items()
    )
