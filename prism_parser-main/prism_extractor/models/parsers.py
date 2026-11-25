"""
Pydantic models for JSON parsing
"""

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class DocumentMeta(BaseModel):
    """Parse document.json metadata"""

    model_config = {"extra": "allow", "populate_by_name": True}

    creator: Optional[str] = None
    created: Optional[str] = None
    format_version: Optional[str] = None
    sheet_attributes_map: Dict[str, Any] = Field(default_factory=dict, alias="sheetAttributesMap")


class AnalysisParameters(BaseModel):
    """Flexible parsing of analysis parameters.json"""

    model_config = {"extra": "allow"}

    analysisClass: Optional[str] = None
    parameters: Dict[str, Any] = {}
    constants: Dict[str, Any] = {}
