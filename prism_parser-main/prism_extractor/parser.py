"""
Complete Prism extractor combining all functionality
"""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict

from .extractors.analysis import AnalysisExtractor
from .extractors.data import DataExtractor
from .errors import MalformedDocumentError
from .models import PrismDoc


def _build_col_uid_map(temp_path: Path, sheet_attrs: Dict[str, Any]) -> Dict[str, str]:
    """Map each dataset-column UID to its parent data sheet title."""
    mapping: Dict[str, str] = {}
    sheets_dir = temp_path / "data" / "sheets"
    if not sheets_dir.exists():
        return mapping
    for sheet_file in sheets_dir.glob("*/sheet.json"):
        try:
            with open(sheet_file) as f:
                sheet_data = json.load(f)
            sheet_id = sheet_file.parent.name
            title = sheet_attrs.get(sheet_id, {}).get("title", sheet_id)
            for uid in sheet_data.get("table", {}).get("dataSets", []):
                mapping[uid] = title
        except Exception:
            continue
    return mapping


class PrismParser:
    """Main class for parsing Prism files"""

    def __init__(self, prism_file: str, *, strict: bool = False):
        self.prism_file = Path(prism_file)
        self.strict = strict

    def parse(self) -> PrismDoc:
        """Parse complete Prism file"""
        data_extractor = None
        try:
            # First extract data tables
            data_extractor = DataExtractor(self.prism_file)
            document = data_extractor.extract()

            # Then extract analyses (which reference the data tables)
            analysis_extractor = AnalysisExtractor(self.prism_file)
            analysis_extractor.temp_dir = data_extractor.temp_dir
            analysis_extractor.records = data_extractor.records
            analysis_extractor._extract_analyses(document)

            document.prism_source = self.prism_file.name
            document.report = [
                replace(r, source_file=self.prism_file.name)
                for r in data_extractor.records
            ]
            errors = [r for r in document.report if r.level == "error"]
            if self.strict and errors:
                codes = ", ".join(sorted({r.code for r in errors}))
                raise MalformedDocumentError(
                    f"Strict mode: input was skipped ({codes}).",
                    path=str(self.prism_file),
                )
            for table in document.tables.values():
                table.prism_source = self.prism_file.name

            # Build column_uid → table_title map from data/sheets before cleanup
            col_uid_to_table = _build_col_uid_map(Path(data_extractor.temp_dir), document.metadata.sheet_attributes_map) if data_extractor.temp_dir else {}
            for analysis in document.analyses.values():
                analysis.prism_source = self.prism_file.name
                resolved = list(dict.fromkeys(col_uid_to_table.get(uid, uid) for uid in analysis.input_tables))
                analysis.input_tables = resolved
            return document
        finally:
            # Cleanup temp directory only after ALL extraction is complete
            if data_extractor and data_extractor.temp_dir:
                data_extractor.cleanup()

    def get_summary(self) -> dict:
        """Quick summary of Prism file contents"""
        return self.summarize(self.parse())

    @staticmethod
    def summarize(doc: PrismDoc) -> dict:
        """Summarize an already parsed document."""
        return {
            "tables": len(doc.tables),
            "analyses": len(doc.analyses),
            "datasets": len(doc.raw_datasets),
            "creator": doc.metadata.creator,
        }
