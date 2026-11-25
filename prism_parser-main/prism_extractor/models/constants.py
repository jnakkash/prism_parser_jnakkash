"""
Constants for Prism file parsing
"""

from enum import Enum


class SheetTypes(str, Enum):
    DATA_SHEET = "DataSheet"
    FEN_GRAPH_SHEET = "FENGraphSheet"
    ANALYSIS_SHEET = "AnalysisSheet"
    RESULTS_SHEET = "ResultsSheet"
    INFO_SHEET = "InfoSheet"


class DataFormats(str, Enum):
    Y_REPLICATES = "y_replicates"
    Y_SINGLE = "y_single"
    Y_MEAN_SEM = "y_mean_sem"
    XY_PAIRED = "xy_paired"
    SURVIVAL = "survival"


class AnalysisTypes(str, Enum):
    NONLINEAR_REGRESSION = "nonlinear_regression"
    T_TEST = "t_test"
    ANOVA = "anova"
    SURVIVAL_ANALYSIS = "survival_analysis"
    CORRELATION = "correlation"
