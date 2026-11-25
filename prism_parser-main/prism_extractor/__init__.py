"""
Prism Extractor Package

A modular class-based extractor for GraphPad Prism files.
"""

from .curves import (
    CurvePrediction,
    curve_lookup,
    predict_from_ecx,
    predict_from_x,
    predict_from_y,
    sample_saved_curve,
)
from .errors import (
    ExportError,
    InvalidArchiveError,
    MalformedDocumentError,
    PrismError,
    UnsupportedOperationError,
)
from .models import AnalysisModel, PrismDoc, TableModel
from .models.report import IntakeRecord
from .parser import PrismParser
from .plotting import (
    AggregationReport,
    FitFilter,
    GroupResolver,
    PrismPlotter,
    summarize_aggregated_fits,
)
from .tables import (
    features_by_molecule,
    style_summary_table,
    summarize_files,
    summary_by_molecule,
)

__version__ = "4.0.0"

__all__ = [
    "PrismParser",
    "PrismDoc",
    "TableModel",
    "AnalysisModel",
    "PrismPlotter",
    "summarize_files",
    "summary_by_molecule",
    "features_by_molecule",
    "style_summary_table",
    "CurvePrediction",
    "curve_lookup",
    "predict_from_ecx",
    "predict_from_x",
    "predict_from_y",
    "sample_saved_curve",
    "GroupResolver",
    "FitFilter",
    "AggregationReport",
    "summarize_aggregated_fits",
    "PrismError",
    "InvalidArchiveError",
    "MalformedDocumentError",
    "UnsupportedOperationError",
    "ExportError",
    "IntakeRecord",
]
