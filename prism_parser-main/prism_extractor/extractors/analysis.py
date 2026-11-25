"""
Analysis extraction
"""

import json
import logging
from dataclasses import replace
from pathlib import Path

from ..models import AnalysisModel, AnalysisParameters, PrismDoc
from ..models.results import NonlinearRegressionResults, parse_results
from .base import PrismExtractor, safe_component
from .data import DataExtractor

logger = logging.getLogger(__name__)


class AnalysisExtractor(PrismExtractor):
    """Extract analysis information from Prism file"""

    def extract(self) -> PrismDoc:
        """Extract with analyses populated"""
        document = super().extract()
        self._extract_analyses(document)
        return document

    def _extract_analyses(self, document: PrismDoc):
        """Extract all analyses"""
        if not self.temp_dir:
            return

        temp_path = Path(self.temp_dir)
        analyses_dir = temp_path / "analyses"

        if not analyses_dir.exists():
            return

        sheets = DataExtractor(self.prism_file)
        sheets.temp_dir = self.temp_dir
        sheets.records = self.records
        for analysis_dir in analyses_dir.iterdir():
            if analysis_dir.is_dir():
                self._process_analysis(analysis_dir, document, sheets)

    def _process_analysis(self, analysis_dir: Path, document: PrismDoc, sheets: DataExtractor):
        """Process individual analysis"""
        params_file = analysis_dir / "parameters.json"
        sheet_file = analysis_dir / "sheet.json"
        results_file = analysis_dir / "results.json"

        if not params_file.exists():
            return

        with open(params_file) as f:
            params_data = json.load(f)
        params = AnalysisParameters.model_validate(params_data)

        title = analysis_dir.name
        input_datasets = []
        if sheet_file.exists():
            with open(sheet_file) as f:
                sheet_data = json.load(f)
            title = sheet_data.get("title", title)
            input_datasets = [ds["uid"] for ds in sheet_data.get("inputDataSets", [])]

        # Parse results into typed model; store raw + error regardless
        typed_results = None
        raw_results = None
        parse_error = None
        if results_file.exists():
            with open(results_file) as f:
                raw_results = json.load(f)
            analysis_class = params.analysisClass or ""
            typed_results, parse_error = parse_results(analysis_class, raw_results)
            if parse_error:
                self._note("info", "analysis_unsupported", parse_error, sheet_id=analysis_dir.name)
            if isinstance(typed_results, NonlinearRegressionResults):
                self._attach_equation_metadata(typed_results, params_data)

        analysis = AnalysisModel(
            analysis_id=analysis_dir.name,
            analysis_type=params.analysisClass or "unknown",
            input_tables=input_datasets.copy(),
            input_dataset_ids=input_datasets,
            metadata={"title": title},
            results=typed_results,
            raw_results=raw_results,
            parse_error=parse_error,
        )

        calc = (params_data.get("content") or {}).get("calc") or {}
        if params.analysisClass == "TRANSFORM_X_CONCENTRATION" and calc.get("transformToLog") == {
                "enabled": True, "logBase": "log10"} and not any(
                (calc.get(key) or {}).get("enabled") for key in ("changeUnits", "zeroXHandling")):
            # Only a plain X=log10(X) keeps each output column's raw data recoverable.
            analysis.metadata["x_transform"] = "log10"
        self._extract_result_sheets(analysis_dir, analysis, document, sheets)
        key = title
        if key in document.analyses:
            key = f"{title} ({analysis.analysis_id})"
            suffix = 2
            while key in document.analyses:
                key = f"{title} ({analysis.analysis_id}) [{suffix}]"
                suffix += 1
        document.analyses[key] = analysis

    @staticmethod
    def _attach_equation_metadata(results: NonlinearRegressionResults, params_data: dict) -> None:
        """Keep the symbolic model alongside the rendered per-fit equation."""
        content = params_data.get("content")
        if not isinstance(content, dict):
            return
        model = content.get("model")
        equation = model.get("equation") if isinstance(model, dict) else None
        comparison = content.get("modelComparison")
        for fit in results.fits.values():
            if isinstance(equation, dict):
                for field, attribute in (("name", "model_name"), ("definition", "model_definition")):
                    value = equation.get(field)
                    if isinstance(value, str):
                        setattr(fit, attribute, value.strip())
            if isinstance(comparison, dict):
                fit.model_comparison = comparison.get("type") not in (None, "NO_COMPARISON")

    def _extract_result_sheets(
        self, analysis_dir: Path, analysis: AnalysisModel, document: PrismDoc,
        sheets: DataExtractor,
    ) -> None:
        """Resolve each result sheet's dataSheet reference to its own CSV."""
        result_sheets_dir = analysis_dir / "result_sheets"

        if not result_sheets_dir.exists():
            return

        for sheet_file in sorted(result_sheets_dir.glob("*.json")):
            result_id = sheet_file.stem
            try:
                result_sheet = json.loads(sheet_file.read_text(encoding="utf-8-sig"))
                data_sheet_id = result_sheet.get("dataSheet")
                if data_sheet_id is None:
                    # Older archives can identify a data sheet by the result filename.
                    table = document.tables.get(result_id)
                    if table is None:
                        # A miss is expected here, so it is not an intake error.
                        mark = len(self.records)
                        table = sheets.read_data_sheet(result_id)
                        if table is None:
                            del self.records[mark:]
                    name = result_id
                elif safe_component(data_sheet_id):
                    mark = len(self.records)
                    table = sheets.read_data_sheet(data_sheet_id)
                    # A broken result view must not fail strict mode like a data table.
                    self.records[mark:] = [
                        replace(
                            r, level="warning", code="result_sheet_unreadable",
                            message=f"Result sheet {result_id}: {r.code}: {r.message}",
                        )
                        for r in self.records[mark:]
                    ]
                    title = result_sheet.get("name")
                    name = title if isinstance(title, str) and title.strip() else result_id
                else:
                    logger.warning("Invalid dataSheet reference in result sheet %s", result_id)
                    self._note("warning", "result_sheet_unreadable",
                               f"Result sheet {result_id}: invalid dataSheet reference", sheet_id=result_id)
                    continue
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                logger.warning("Could not read result sheet %s (%s)", result_id, type(exc).__name__)
                self._note("warning", "result_sheet_unreadable",
                           f"Result sheet {result_id}: unreadable ({type(exc).__name__})", sheet_id=result_id)
                continue

            if table is None:
                logger.warning("No table data found for result sheet %s", result_id)
                self._note("warning", "result_sheet_unreadable",
                           f"Result sheet {result_id}: no table data found", sheet_id=result_id)
                continue
            key = name
            if key in analysis.result_tables:
                key = f"{name} ({result_id})"
                suffix = 2
                while key in analysis.result_tables:
                    key = f"{name} ({result_id}) [{suffix}]"
                    suffix += 1
            analysis.result_tables[key] = replace(
                table,
                metadata={**table.metadata, "result_view_id": result_id, "result_view_name": name},
                prism_source=self.prism_file.name,
            )
