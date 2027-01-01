"""The names of the calculation package that the dashboard uses, in one module.

outage_assessment/ is the unchanged copy of the package from GridLensAssessment (scripts/sync_calculation.py). It
decides how PowerFactory calculates; the dashboard only starts it and stores what it returns. When the export is
started from GridLensAssessment itself, its own package is already loaded and is used instead of the copy.
"""

import sys
from pathlib import Path

if 'outage_assessment' not in sys.modules and str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from outage_assessment import config as _config  # noqa: E402
from outage_assessment.app.request import _generated_by  # noqa: E402,F401
from outage_assessment.app.run import execute_outage_assessment  # noqa: E402,F401
from outage_assessment.core.classification import n1_limit  # noqa: E402,F401
from outage_assessment.config import (  # noqa: E402,F401
    N1_NONCONVERGED_VARIABLE, N1_PRIME, N1_REFERENCE, NONCONVERGED_VARIABLE, PLAN_READY, REFERENCE_CASE_ID)
from outage_assessment.gui.qt import load_qt  # noqa: E402,F401
from outage_assessment.n1.contingencies import n1_filter_text  # noqa: E402,F401
from outage_assessment.n1.describe import sweep_parts  # noqa: E402,F401
from outage_assessment.n1.load import load_sides  # noqa: E402,F401
from outage_assessment.n1.results import N1_RESULT_ATTRIBUTE, n1_wanted_variables  # noqa: E402,F401
from outage_assessment.pf import columns as _columns  # noqa: E402
from outage_assessment.pf.columns import (  # noqa: E402,F401
    _status_pair, close_column_buffer, open_column_buffer, read_column, time_column)
from outage_assessment.pf.objects import (  # noqa: E402,F401
    _contents, class_name, element_in_scope, is_dc_terminal, is_internal_node, nominal_voltage, object_description,
    object_key, object_name, return_code, safe_attr)
from outage_assessment.pf.outages import window_overlaps_period  # noqa: E402,F401
from outage_assessment.qds.period import qds_period, span_grid  # noqa: E402,F401
from outage_assessment.qds.store import result_fingerprint  # noqa: E402,F401
from outage_assessment.runtime.errors import OutageAssessmentCancelled, OutageAssessmentError  # noqa: E402,F401
from outage_assessment.runtime.logger import RunLogger, log_failure  # noqa: E402,F401
from outage_assessment.settings import (  # noqa: E402,F401
    current_setting, loading_limit, reset_settings, voltage_band)
from outage_assessment.values import (  # noqa: E402,F401
    finite_number, is_absolute_time_axis, normalize_time_unit, time_in_hours)
from outage_assessment.version import PUBLISHER_VERSION  # noqa: E402,F401


def __getattr__(name):
    """Values a run replaces are read where they live."""
    if name == 'COLUMN_BUFFER':
        return _columns.COLUMN_BUFFER
    if name == 'CASE_SOURCE':
        return _config.CASE_SOURCE
    raise AttributeError(name)
