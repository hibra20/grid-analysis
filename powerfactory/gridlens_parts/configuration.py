from __future__ import annotations

import bisect
import getpass
import hashlib
import heapq
import json
import math
import os
import re
import tempfile
import textwrap
import time
from array import array
from datetime import datetime


# ---------------------------------------------------------------------------
# Runtime configuration and report data contract
# ---------------------------------------------------------------------------

HOST_TABLE_PREFIX = 'Scripted'
TOP_N = 10
MAX_PLOT_POINTS = 200
MAX_VOLTAGE_ROWS = 30
# Defaults of the Settings tab (SETTINGS); a run uses the active settings
# through loading_limit(), voltage_band(), setting_value() and the other
# helpers, never these names directly (a constant is the default of its setting).
LOADING_MAX = 100.0
# Loading classes and the appendix start here.
LOADING_WARNING = 80.0
# Smaller changes count as unchanged: %-points for loading, p.u. for voltage.
LOADING_DELTA_TOLERANCE = 0.1
VOLTAGE_DELTA_TOLERANCE = 0.001
# The appendix also lists elements that change at least this much.
LOADING_APPENDIX_DELTA = 1.0
VOLTAGE_APPENDIX_DELTA = 0.005
# Permitted voltage band in p.u. of the nominal voltage, the same for every voltage level.
VOLTAGE_MIN = 0.95
VOLTAGE_MAX = 1.05
# Below this a node counts as de-energised at that time step, not as a value.
ENERGIZED_MIN_PU = 0.1
# Upper bound of study times in one native contingency sweep. A case can span many sweeps.
MAX_N1_TIMES = 2000
# Time step of the n-1 study times when no quasi-dynamic simulation runs (n-1 only): the windows of the planned
# outages are sampled every N1_STEP_MINUTES; with n-0 the n-1 study times are the QDS steps instead.
N1_STEP_MINUTES = 60
TIME_UNIT_FALLBACK = 'h'
TEMPLATE_NAME = 'MASTER_OUTAGE_ASSESSMENT'
TEMPLATE_VERSION = '7.2.0'
DATA_CONTRACT_VERSION = '7.2'
RUN_REFERENCE_CASE = True
# Where the planning cases come from:
#   'gui'        open the case manager; without PyQt use the saved
#                configuration, without one fall back to 'per_outage'
#   'saved'      the configuration saved for this project, no dialog
#   'per_outage' one case per planned outage in the simulated period
CASE_SOURCE = 'gui'
# Folder of the saved case configurations; '' is ~/OutageAssessment/cases.
CASE_CONFIG_DIR = ''
# How much the output window shows; chosen per project in the case manager (Calculation -> Log), this is the
# default. 'compact', 'standard', 'detailed' or 'diagnostic'. Warnings and errors are always shown.
LOG_LEVEL = 'standard'
# The folder of the saved cases below the home folder; the one of the former name is read until a save here.
CONFIG_FOLDER, PREVIOUS_CONFIG_FOLDER = 'OutageAssessment', 'GridLens'
# Default planning-case limit, adjustable in Settings -> Report and run.
# Cases receive IDs C1, C2, ...; the engineer supplies their names.
MAX_CASES = 5
CASE_CONFIG_SCHEMA = 'outage_assessment.cases'
CASE_CONFIG_SCHEMA_VERSION = 2
# Available assessments; (n-1)' requires the n-1 reference.
N1_REFERENCE, N1_PRIME = 'n-1', "(n-1)'"
ASSESSMENTS = ('n-0', N1_REFERENCE, N1_PRIME)
AVAILABLE_ASSESSMENTS = ASSESSMENTS
# The time base is the active ComStatsim: every run covers its complete period
# with its own time step. GridLens shortens no window, adds no time step and
# never changes the time step (there is no time optimisation).
# A case may give a planned outage a date of its own. Applying it means
# writing IntPlannedout.starttime / endtime for the run; this is off until it
# is verified in PowerFactory, and such a case is reported NOT EVALUATED.
ALLOW_OUTAGE_TIME_OVERRIDE = False
# Optional. An empty string (the default) assesses every element. With a text,
# only elements whose grid (PowerFactory attribute "Grid", cpGrid) has a name
# containing it are assessed and every other element is ignored as foreign
# network, e.g. 'D7' for the Europe model. Grids chosen in the case manager
# (Settings -> Network scope) take precedence over this text.
GRID_NAME_FILTER = ''
VARIABLES = {
    'line': ('c:loading', 'm:loading'),
    'transformer': ('c:loading', 'm:loading'),
    'voltage': ('m:u', 'm:u1'),
}
CLASS_CATEGORIES = {
    'ElmLne': ('line',),
    'ElmTr2': ('transformer',),
    'ElmTr3': ('transformer',),
    'ElmTerm': ('voltage',),
}
# No limit on result rows or cells (local change, see SOURCE.md): every calculated value is read and kept.
MAX_TABLE_ROWS = 5000
PUBLICATION_LOG_INTERVAL_SECONDS = 5.0
SNAPSHOT_PREFIX = 'OA_'

FIELD_TYPES = {'string': 0, 'integer': 1, 'number': 2}
MAX_LABEL_LENGTH = 80
MAX_TEXT_LENGTH = 500
MAX_DIAGNOSTIC_LENGTH = 4000
ABSOLUTE_TIME_THRESHOLD_HOURS = 87600.0
_LABEL_SUFFIXES = ('_id', '_name', '_label', '_type', '_level', '_time')
_LABEL_FIELDS = (
    'unit', 'variable', 'status', 'reason', 'action', 'timestamp', 'metric_name',
    'check_name', 'ranking_type', 'simulation_status', 'simulation_start',
    'simulation_end', 'simulation_time_step', 'generation_date', 'assessment_status',
)

# Lists of names that must stay readable in full.
_LONG_LABEL_FIELDS = ('equipment_name',)


def text_limit(field):
    if field in _LONG_LABEL_FIELDS:
        return MAX_TEXT_LENGTH
    if field in _LABEL_FIELDS or field.endswith(_LABEL_SUFFIXES):
        return MAX_LABEL_LENGTH
    return MAX_TEXT_LENGTH


CASE_SLOTS = 6
# The detail report shows three scenarios per block (repeated element and n-1 columns).
DETAIL_SLOTS = 3
SERIES_SLOTS = CASE_SLOTS + 1


# Slot names use letters to keep the tables visible in the PowerFactory report
# database. Numeric slot names are incompatible with that interface. Slot 0 is REF.
SLOT_KEYS = ('ref', 'a', 'b', 'c', 'd', 'e', 'f')


def case_text_field(slot):
    return 'case_{}_text'.format(SLOT_KEYS[slot])


def case_name_field(slot):
    return 'case_{}_name'.format(SLOT_KEYS[slot])


def series_name_field(slot):
    return 'series_{}_name'.format(SLOT_KEYS[slot])


def series_value_field(slot):
    return 'value_{}'.format(SLOT_KEYS[slot])


def _slot_fields(field, kind, first=1, last=CASE_SLOTS):
    return tuple((field(index), kind) for index in range(first, last + 1))


# Tables that compare REF with up to CASE_SLOTS cases side by side. Further cases
# continue in the next block; the headers travel with every row so that no data
# relation is needed.
MATRIX_FIELDS = (
    (("block", "integer"), ("row_order", "integer"), ("element_name", "string"), ("ref_text", "string"))
    + _slot_fields(case_text_field, "string") + _slot_fields(case_name_field, "string")
    + (("col_count", "integer"), ("violation", "integer")))
# The appendix matrices of contract 7.2 name where each element is, so that equal names are told apart.
APPENDIX_FIELDS = MATRIX_FIELDS + (("location_text", "string"),)
# Charts that draw REF and up to CASE_SLOTS cases: one fixed series per slot.
SERIES_NAME_FIELDS = _slot_fields(series_name_field, "string", 0)
SERIES_VALUE_FIELDS = _slot_fields(series_value_field, "number", 0)
# The time course of H09 draws two series: the n-1 reference (slot ref) and (n-1)' over every scenario (slot a).
TIME_COURSE_FIELDS = (
    (("time_label", "string"), ("timestamp", "number"), ("chart_title", "string"), ("unit", "string"))
    + SERIES_NAME_FIELDS[:2] + SERIES_VALUE_FIELDS[:2])

TABLES = (
    ("ScriptedReportMeta", (
        ("run_id", "string"), ("study_name", "string"), ("study_description", "string"),
        ("model_name", "string"), ("model_version", "string"), ("simulation_start", "string"),
        ("simulation_end", "string"), ("simulation_time_step", "string"), ("generation_date", "string"),
        ("generated_by", "string"), ("run_mode", "string"), ("template_name", "string"),
        ("template_version", "string"), ("data_contract_version", "string"), ("result_name", "string"),
        ("assessment_scope", "string"), ("assessment_status", "string"), ("voltage_limits", "string"),
        ("has_cases", "string"), ("case_source_text", "string"), ("reference_text", "string"), ("qds_mode_text", "string"),
        ("coverage_statement", "string"), ("has_contingency", "string"), ("contingency_text", "string"),
        ("overall_text", "string"), ("critical_note", "string"), ("events_note", "string"), ("empty_tables", "string"))),
    ("ScriptedModelQuality", (
        ("check_id", "string"), ("check_name", "string"), ("status", "string"), ("message", "string"),
        ("affected_element", "string"))),
    ("ScriptedCases", (
        ("case_order", "integer"), ("case_id", "string"), ("case_name", "string"), ("is_reference", "integer"),
        ("simulation_status", "string"), ("period_text", "string"), ("priority", "integer"),
        ("equipment_name", "string"), ("assessment", "string"), ("assessment_detail", "string"),
        ("violation", "integer"), ("case_description", "string"), ("outage_names", "string"),
        ("reference_text", "string"), ("states_text", "string"), ("windows_text", "string"),
        ("coverage_text", "string"), ("provenance_text", "string"))),
    ("ScriptedCaseMetrics", (
        ("case_order", "integer"), ("case_name", "string"), ("max_line_text", "string"),
        ("max_line_element", "string"), ("coincident_delta_text", "string"), ("maxima_difference_text", "string"),
        ("violation_hours_text", "string"), ("voltage_range_text", "string"), ("coverage_text", "string"))),
    ("ScriptedKpis", (
        ("highest_text", "string"), ("highest_caption", "string"), ("highest_violation", "integer"),
        ("delta_text", "string"), ("delta_caption", "string"))),
    ("ScriptedPieLines", (("sort_order", "integer"), ("class_label", "string"), ("element_count", "integer"))),
    ("ScriptedPieTransformers", (
        ("sort_order", "integer"), ("class_label", "string"), ("element_count", "integer"))),
    ("ScriptedCaseCounts", (
        ("case_order", "integer"), ("case_name", "string"), ("line_count", "integer"),
        ("transformer_count", "integer"), ("node_count", "integer"))),
    ("ScriptedLineLoadingBars", (
        ("rank", "integer"), ("element_name", "string"), ("max_value", "number"), ("case_name", "string"),
        ("value_ok", "number"), ("value_warning", "number"), ("value_over", "number"))),
    ("ScriptedCaseComparison", MATRIX_FIELDS),
    ("ScriptedCalculationRuns", (
        ("run_order", "integer"), ("run_id", "string"), ("run_kind", "string"), ("case_name", "string"),
        ("reference_text", "string"), ("period_text", "string"), ("time_steps", "integer"),
        ("elapsed_text", "string"), ("status", "string"), ("provenance_text", "string"), ("result_object", "string"),
        ("result_path", "string"), ("note", "string"))),
    ("ScriptedTopLinesByCase", MATRIX_FIELDS),
    ("ScriptedAppendixLine", APPENDIX_FIELDS),
    ("ScriptedAppendixTransformer", APPENDIX_FIELDS),
    ("ScriptedAppendixVoltage", APPENDIX_FIELDS),
    # --- contract 7.0: statistics of the reporting core (main report H02-H10, detail report D01-D12)
    ("ScriptedCaseStatistics", (
        ("case_order", "integer"), ("case_name", "string"), ("level", "string"), ("assessment", "string"),
        ("critical_lines", "integer"), ("critical_transformers", "integer"), ("critical_nodes", "integer"),
        ("new_elements", "integer"), ("worsened_elements", "integer"), ("new_events", "integer"), ("worsened_events", "integer"),
        ("preexisting_events", "integer"), ("improved_events", "integer"), ("resolved_events", "integer"),
        ("quality_events", "integer"), ("critical_contingencies", "integer"), ("critical_times", "integer"),
        ("episodes", "integer"), ("events_text", "string"), ("contingencies_text", "string"), ("times_text", "string"),
        ("completeness_text", "string"), ("violation", "integer"))),
    ("ScriptedCaseStatusCounts", (
        ("case_order", "integer"), ("case_name", "string"), ("new_count", "integer"), ("worsened_count", "integer"),
        ("improved_count", "integer"), ("resolved_count", "integer"))),
    ("ScriptedCoverage", (
        ("case_order", "integer"), ("case_name", "string"), ("level", "string"), ("times_requested", "integer"),
        ("times_calculated", "integer"), ("contingencies_defined", "integer"), ("contingencies_applicable", "integer"),
        ("pairs_examined", "integer"), ("pairs_not_applicable", "integer"), ("pairs_failed", "integer"),
        ("pairs_missing", "integer"), ("cells_required", "integer"), ("cells_evaluated", "integer"),
        ("failed_cells", "integer"), ("not_evaluated_cells", "integer"), ("not_applicable_cells", "integer"),
        ("not_comparable_cells", "integer"), ("coverage_text", "string"), ("violation", "integer"))),
    ("ScriptedScope", (
        ("case_order", "integer"), ("case_name", "string"), ("level", "string"), ("grid_name", "string"),
        ("voltage_level", "string"), ("element_class", "string"), ("monitored", "integer"), ("critical", "integer"),
        ("incomplete", "integer"))),
    ("ScriptedOutageWindows", (
        ("row_order", "integer"), ("case_order", "integer"), ("case_name", "string"), ("outage_name", "string"),
        ("outage_path", "string"), ("equipment_name", "string"), ("start_text", "string"), ("end_text", "string"),
        ("start_hours", "number"), ("end_hours", "number"), ("gantt_label", "string"), ("duration_hours", "number"),
        ("duration_text", "string"))),
    ("ScriptedReferenceFindings", (
        ("row_order", "integer"), ("level", "string"), ("criterion_order", "integer"), ("main_rank", "integer"),
        ("element_name", "string"), ("element_type", "string"), ("grid_name", "string"), ("criterion", "string"),
        ("value_text", "string"), ("limit_text", "string"), ("violation_text", "string"), ("time_label", "string"),
        ("contingency_name", "string"), ("status", "string"), ("source_text", "string"), ("violation", "integer"))),
    ("ScriptedCriticalLines", MATRIX_FIELDS),
    ("ScriptedCriticalTransformers", MATRIX_FIELDS),
    ("ScriptedCriticalNodes", MATRIX_FIELDS),
    ("ScriptedDetailLines", MATRIX_FIELDS),
    ("ScriptedDetailTransformers", MATRIX_FIELDS),
    ("ScriptedDetailVoltageLow", MATRIX_FIELDS),
    ("ScriptedDetailVoltageHigh", MATRIX_FIELDS),
    ("ScriptedClassificationMatrix", MATRIX_FIELDS),
    ("ScriptedContingencyRegister", (
        ("case_order", "integer"), ("case_name", "string"), ("row_order", "integer"), ("level", "string"),
        ("contingency_name", "string"), ("equipment_name", "string"), ("examined_times", "integer"),
        ("not_applicable_times", "integer"), ("failed_times", "integer"), ("missing_times", "integer"),
        ("affected_elements", "integer"), ("critical_times", "integer"), ("new_events", "integer"),
        ("worsened_events", "integer"), ("violation_events", "integer"), ("worst_text", "string"), ("violation", "integer"))),
    ("ScriptedContingencyRanking", (("rank", "integer"), ("contingency_name", "string"), ("finding_count", "integer"))),
    ("ScriptedContingencyEvents", (
        ("case_order", "integer"), ("case_name", "string"), ("row_order", "integer"), ("level", "string"),
        ("main_rank", "integer"), ("criterion_order", "integer"), ("time_label", "string"), ("contingency_name", "string"),
        ("phase", "string"), ("element_name", "string"), ("element_type", "string"), ("criterion", "string"), ("unit", "string"),
        ("reference_text", "string"), ("scenario_text", "string"), ("limit_text", "string"), ("violation_text", "string"),
        ("change_text", "string"), ("status", "string"), ("source_text", "string"),
        ("violation", "integer"))),
    ("ScriptedContingencyEpisodes", (
        ("case_order", "integer"), ("case_name", "string"), ("row_order", "integer"), ("level", "string"),
        ("contingency_name", "string"), ("element_name", "string"), ("element_type", "string"), ("criterion", "string"),
        ("phase", "string"), ("status", "string"), ("first_text", "string"), ("last_text", "string"), ("points", "integer"),
        ("peak_text", "string"), ("peak_time", "string"), ("source_text", "string"), ("violation", "integer"))),
    ("ScriptedQualityRegister", (
        ("row_order", "integer"), ("case_order", "integer"), ("case_name", "string"), ("level", "string"),
        ("status", "string"), ("cause", "string"), ("contingency_name", "string"), ("time_text", "string"),
        ("cells", "integer"), ("violation", "integer"))),
    ("ScriptedTimeCriticality", TIME_COURSE_FIELDS),
    ("ScriptedTimeMatrix", MATRIX_FIELDS),
    ("ScriptedAssessmentSettings", (
        ("row_order", "integer"), ("section", "string"), ("setting_key", "string"), ("label", "string"),
        ("value_text", "string"), ("unit", "string"), ("origin", "string"), ("status", "string"))),
    ("ScriptedResultProvenance", (
        ("row_order", "integer"), ("level", "string"), ("case_name", "string"), ("object_name", "string"),
        ("object_path", "string"), ("content_text", "string"), ("status", "string"))),
    # Contract 7.2, tabular report: every fact about a case in one row, and the n-0 violation episodes.
    ("ScriptedCaseSummary", (
        ("case_order", "integer"), ("case_id", "string"), ("case_name", "string"), ("assessment", "string"),
        ("assessment_reason", "string"), ("max_loading_text", "string"), ("max_loading_element", "string"),
        ("max_loading_location", "string"), ("max_loading_time", "string"), ("coincident_delta_text", "string"),
        ("coincident_delta_element", "string"), ("coincident_delta_time", "string"),
        ("maxima_difference_text", "string"), ("lines_text", "string"), ("transformers_text", "string"),
        ("nodes_text", "string"), ("violation_hours_text", "string"), ("voltage_range_text", "string"),
        ("coverage_text", "string"), ("violation", "integer"))),
    ("ScriptedEpisodes", (
        ("case_order", "integer"), ("row_order", "integer"), ("row_kind", "string"), ("case_name", "string"),
        ("element_name", "string"), ("location_text", "string"), ("element_type", "string"), ("criterion", "string"),
        ("start_text", "string"), ("end_text", "string"), ("duration_text", "string"), ("peak_text", "string"),
        ("peak_time", "string"), ("reference_text", "string"), ("delta_text", "string"), ("status", "string"),
        ("violation", "integer"))),
)
REQUIRED_FIELDS = {
    "ScriptedReportMeta": (
        "run_id", "study_name", "model_name", "model_version", "generation_date", "generated_by", "run_mode",
        "template_name", "template_version", "data_contract_version", "result_name", "assessment_scope",
        "assessment_status", "voltage_limits", "has_cases", "case_source_text", "reference_text",
        "qds_mode_text", "coverage_statement", "has_contingency", "contingency_text"),
    "ScriptedModelQuality": ("check_id", "check_name", "status", "message"),
    "ScriptedCases": ("case_order", "case_id", "case_name", "is_reference", "simulation_status", "assessment",
                      "violation"),
    "ScriptedCaseMetrics": ("case_order", "case_name", "max_line_text", "coincident_delta_text",
                            "maxima_difference_text", "voltage_range_text"),
    "ScriptedKpis": ("highest_text", "highest_caption", "delta_text", "delta_caption"),
    "ScriptedPieLines": ("sort_order", "class_label", "element_count"),
    "ScriptedPieTransformers": ("sort_order", "class_label", "element_count"),
    "ScriptedCaseCounts": ("case_order", "case_name", "line_count", "transformer_count", "node_count"),
    "ScriptedLineLoadingBars": ("rank", "element_name", "max_value"),
    "ScriptedCaseComparison": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedCalculationRuns": ("run_order", "run_id", "run_kind", "case_name", "status"),
    "ScriptedTopLinesByCase": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedAppendixLine": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedAppendixTransformer": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedAppendixVoltage": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedCaseStatistics": ("case_order", "case_name", "level", "assessment", "violation"),
    "ScriptedCaseStatusCounts": ("case_order", "case_name"),
    "ScriptedCoverage": ("case_order", "case_name", "level", "coverage_text"),
    "ScriptedScope": ("case_order", "case_name", "level", "element_class"),
    "ScriptedOutageWindows": ("row_order", "case_name", "outage_name"),
    "ScriptedReferenceFindings": ("row_order", "level", "element_name", "criterion", "status"),
    "ScriptedCriticalLines": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedCriticalTransformers": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedCriticalNodes": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedDetailLines": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedDetailTransformers": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedDetailVoltageLow": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedDetailVoltageHigh": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedClassificationMatrix": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedTimeMatrix": ("block", "row_order", "element_name", "ref_text", "col_count", "violation"),
    "ScriptedContingencyRegister": ("case_order", "case_name", "row_order", "contingency_name"),
    "ScriptedContingencyRanking": ("rank", "contingency_name", "finding_count"),
    "ScriptedContingencyEvents": ("case_order", "case_name", "row_order", "element_name", "status"),
    "ScriptedContingencyEpisodes": ("case_order", "case_name", "row_order", "element_name", "status"),
    "ScriptedQualityRegister": ("row_order", "case_name", "status", "cause"),
    "ScriptedTimeCriticality": ("time_label", "timestamp", "series_ref_name"),
    "ScriptedAssessmentSettings": ("row_order", "setting_key", "label"),
    "ScriptedResultProvenance": ("row_order", "level", "case_name", "object_name"),
    "ScriptedCaseSummary": ("case_order", "case_id", "case_name", "assessment", "violation"),
    # A case row carries only its case name, an episode row no case name.
    "ScriptedEpisodes": ("case_order", "row_order", "row_kind", "violation"),
}

# Fields the builders compute for the script itself (summaries, log, checks) that no template shows: they are not
# declared to PowerFactory and never written, so the report database holds only what the two reports print.
DETAIL_MATRICES = ("ScriptedDetailLines", "ScriptedDetailTransformers", "ScriptedDetailVoltageLow", "ScriptedDetailVoltageHigh",
                   "ScriptedClassificationMatrix")
UNPUBLISHED_FIELDS = {
    "ScriptedReportMeta": ("study_description", "voltage_limits", "has_cases", "has_contingency"),
    "ScriptedModelQuality": ("check_id",),
    "ScriptedCases": ("case_id", "is_reference", "simulation_status", "case_description", "windows_text"),
    "ScriptedCaseMetrics": ("coverage_text",),
    # The bars draw the three class values; the maximum and the window end stay the script's own figures.
    "ScriptedLineLoadingBars": ("case_name", "max_value"),
    "ScriptedOutageWindows": ("end_hours",),
    "ScriptedCalculationRuns": ("reference_text", "period_text", "provenance_text"),
    "ScriptedTopLinesByCase": ("violation",),
    "ScriptedCaseStatistics": ("new_events", "worsened_events", "preexisting_events", "improved_events", "resolved_events",
                               "quality_events", "critical_contingencies", "critical_times", "episodes"),
    "ScriptedCoverage": ("pairs_examined", "pairs_not_applicable", "pairs_failed", "pairs_missing", "cells_required",
                         "cells_evaluated"),
    "ScriptedReferenceFindings": ("status", "source_text"),
    "ScriptedContingencyRegister": ("violation_events",),
    "ScriptedContingencyEvents": ("phase", "unit", "source_text", "element_type"),
    "ScriptedContingencyEpisodes": ("phase", "source_text", "element_type"),
    "ScriptedTimeCriticality": ("chart_title", "unit"),
    "ScriptedAssessmentSettings": ("setting_key",),
}
UNPUBLISHED_FIELDS.update({name: tuple(field(slot) for slot in range(DETAIL_SLOTS + 1, CASE_SLOTS + 1)
                                       for field in (case_text_field, case_name_field)) for name in DETAIL_MATRICES})
TABLES = tuple((name, tuple(item for item in fields if item[0] not in UNPUBLISHED_FIELDS.get(name, ()))) for name, fields in TABLES)
REQUIRED_FIELDS = {name: tuple(field for field in fields if field not in UNPUBLISHED_FIELDS.get(name, ()))
                   for name, fields in REQUIRED_FIELDS.items()}
