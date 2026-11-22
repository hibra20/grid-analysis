"""Serializable diagnostics shared by imports, database readers and the API."""

from datetime import datetime, timezone
import json
import math
from pathlib import Path

from app.core.errors import DashboardError


def reject_nonfinite_json(value):
    raise ValueError(f'Ungültige JSON-Zahl: {value}. NaN und Unendlich sind keine gültigen Messwerte oder Metadaten.')


def describe(value):
    """Keep types and representative values, without embedding entire input datasets."""
    if isinstance(value, dict):
        preview = {str(key): _json_safe(item[:200] if isinstance(item, str) else item)
                   for key, item in list(value.items())[:10] if isinstance(item, (str, int, float, bool, type(None)))}
        return {"type": "object", "fields": list(value), "values": preview}
    if isinstance(value, (list, tuple)):
        return {"type": "array", "length": len(value)}
    kind = type(value).__name__
    if isinstance(value, float) and not math.isfinite(value):
        value = str(value)
    elif not isinstance(value, (str, int, float, bool, type(None))):
        value = str(value)
    return {"type": kind, "value": value[:500] if isinstance(value, str) else value}


def _json_safe(value):
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value if isinstance(value, (str, int, float, bool, type(None))) else str(value)


def report(source, analysis=None):
    return {
        "version": 1, "checked_at": datetime.now(timezone.utc).isoformat(),
        "source": str(source), "file": Path(source).name,
        "analysis": analysis if isinstance(analysis, str) else None, "issues": [], "status": "valid",
        "errors": 0, "warnings": 0,
    }


def issue(result, field, expected, actual, solution, *, code="invalid_data", severity="error", scenario=None, model=None):
    item = {"severity": severity, "code": code, "field": field, "expected": _json_safe(expected),
            "actual": _json_safe(actual), "solution": solution, "scenario": scenario if isinstance(scenario, str) else None,
            "model": model if isinstance(model, str) else None}
    result["issues"].append(item)
    result["errors" if severity == "error" else "warnings"] += 1
    result["status"] = "invalid" if result["errors"] else "partial"


class DataValidationError(DashboardError, ValueError):
    error_code = "DATA_VALIDATION_FAILED"
    http_status = 422

    def __init__(self, result):
        self.report = result
        version = next((i for i in result['issues'] if i['field'] == 'schema_migrations.version'
                        and isinstance(i['actual'], int) and isinstance(i['expected'], int)), None)
        version_hint = (' This database was written by an earlier version.' if version['actual'] < version['expected']
                        else ' This database was written by a newer version.') if version else ''
        super().__init__(
            f"Die Analyse {result['file']} kann nicht geladen werden: "
            f"{result['errors']} Datenfehler und {result['warnings']} Warnungen." + version_hint,
            details={"validation": result},
            suggested_action="Fehlende Pflichtfelder ergänzen und ungültige Werte gemäß Validierungsbericht korrigieren.",
        )


def require_valid(result):
    if result["errors"]:
        raise DataValidationError(result)
    return result


def schema_errors(result, errors, schema, *, prefix="", scenario=None, model=None):
    """Explain every Pydantic error using the JSON schema of the actual request model."""
    for error in errors:
        node = schema
        for part in error["loc"]:
            if "$ref" in node:
                node = schema.get("$defs", {}).get(node["$ref"].rsplit("/", 1)[-1], {})
            node = node.get("items", {}) if isinstance(part, int) else node.get("properties", {}).get(part, {})
        expected = {key: value for key, value in node.items() if key not in ("title", "description")}
        location = ".".join(str(part) for part in error["loc"])
        missing = error["type"] == "missing"
        solution = "Pflichtfeld ergänzen." if missing else "Datentyp und Wert an die erwartete Struktur anpassen."
        if "loading_percent" in location or ("samples" in location and "value" in location):
            solution = ("loading_percent als endliche Zahl übergeben, z. B. 87.5 statt '87.5 %'. "
                        "Im Backend-Vertrag: samples[].value mit metric_id='loading' und metrics[].unit='%'.")
        if "timestamp" in location:
            solution = "ISO-8601-Zeitstempel mit Zeitzone angeben, z. B. 2026-01-01T00:00:00Z."
        issue(result, prefix + location, {"schema": expected, "constraint": error["msg"]},
              {"type": "missing"} if missing else describe(error.get("input")), solution,
              code="missing_field" if missing else error["type"], scenario=scenario, model=model)


def archive_error(source, problems):
    result = report(source)
    for problem in problems:
        issue(result, "archive", "Vollständiges Archiv mit kompatiblem Schema, gültigem Manifest und unveränderten Dateien",
              str(problem), "Das gesamte Archiv erneut exportieren oder fehlende Dateien unverändert ergänzen.")
    return DataValidationError(result)


def report_json(result):
    return json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
