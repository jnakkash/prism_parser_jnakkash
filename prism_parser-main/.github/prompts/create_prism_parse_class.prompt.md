---
mode: "agent"
model: Claude Sonnet 4
tools:
  ["codebase", "editFiles", "githubRepo", "runCommands", "runTasks", "search"]
---

Purpose:

We want to create a class to parse a prism object into a python object. We need to have access
to human readable pandas dataframes that comprise the data used in prism and also be able to
clearly understand what analyses were performed in the prism workspace. We will also need
to understand that certain variables are replicate datasets and how to properly classify them.

```
Original Human Request:


ConstantTypes:
SheetClasstypes: ["DataSheet", "FENGraphSheet"] ... others from prism?
TableClasstypes: ["XYDataTable"] ... others from prism?
DataFormats: ["y_replicates", "y_single"] ... others from prism?
format: ["xy", "survival"] ... others from prism?
xDataSetFormat: ["y_single"] ... others from prism?

Base Models:

SheetInfo: Pydantic model
Purpose: model sheet.json files into a structured pydantic form
Suggestions: - Map classes and other attributes to constanttype classes when applicable

GraphInfoSheet: Pydantic model
Purpose: model sheet.json within graphs. Use SheetInfo inheritance if necessary/better
InfoSheet: Pydantic model
Purpose: model sheet.json within info folders. should just be used for general info and metadata

AnalysisParameters: PydanticModel
Purpose: purpose track how data was analyzed.
The analysis details should be in analyses -> key -> parameters.json
Suggestions:
do not be too literal with this pydantic model or else we will
have numerouse validation errors. A lot of nested dicts can
probably just be dicts for now instead of children models.

TableModel:
Purpose: create a dataframe based on the information lined in sheet.json

    Suggestions:
        class attribute should be the name of the dataframe based on sheetAttributesMap in document.json
        Data can filled by the data in the csv. We need to use the
        sheet information to determine multiindexing options for columns and replicates.
        the get object of the class should return the dataframe
        Column names can be determined by the datasets array. The dataset id wills tell us the column type and name.
            prism -> data -> sets -> datasetid -> title

        Row names can be determined from xDataSet dataset
            prism -> data -> sets -> datasetid -> first row /last row

        Store additional raw dataframes as a key-value wher key is id for all tables found

AnalysisModel:
Purpose: Parse the analytics methods
Suggestions:
We should have an analysis name attribute
We should have an Analysis Class be a child of the Prism class
prism.analysis.[analysisattrname]
Each analysis will have an associated set of dataframes
that have defintiions within the result_sheets folder of the analysis
we can populate the result sheets. Result sheets are defined in teh result_sheets subfolder.
They will point to the real data under datasheet.
prism - > analysis -> results_sheet -> datasheet id
prism -> data -> sheets -> [datasheet id]
store this data within the analysis as results_tables.
```

# Prism Parser Refactoring Architecture

## Environment Setup

- Use mamba environment: `scrapy`
- Follow DRY principles and modular design
- Keep files small with sub-folder hierarchy

## Data Model Strategy

- **Pydantic**: JSON parsing only (minimal validation)
- **Dataclass**: Data containers and general classes
- **Config**: `extra="allow"` to prevent validation errors

## Constants (Enums)

```python
# models/constants.py
SheetTypes = ["DataSheet", "FENGraphSheet", "AnalysisSheet", "ResultsSheet"]
DataFormats = ["y_replicates", "y_single", "xy_paired", "survival"]
AnalysisTypes = ["nonlinear_regression", "t_test", "anova", "survival"]
```

## Core Models

### Pydantic (JSON Parsing)

```python
# models/parsers.py
class SheetInfo(BaseModel):
    model_config = {"extra": "allow"}
    sheet_type: Optional[str] = None
    datasets: List[Dict[str, Any]] = []

class DocumentMeta(BaseModel):
    model_config = {"extra": "allow"}
    creator: Optional[str] = None
    sheet_attributes_map: Dict[str, Any] = {}
```

### Dataclass (Containers)

```python
# models/containers.py
@dataclass
class TableModel:
    sheet_id: str
    data: pd.DataFrame
    metadata: Dict = field(default_factory=dict)

    def __getitem__(self, key): return self.data

@dataclass
class PrismDoc:
    metadata: DocumentMeta
    tables: Dict[str, TableModel] = field(default_factory=dict)
    analyses: Dict[str, Any] = field(default_factory=dict)
```

## Extractor Architecture

```python
# extractors/base.py - Simple interface
class PrismExtractor:
    def extract(self, file_path) -> PrismDoc: pass

# extractors/data.py - Table extraction
# extractors/analysis.py - Analysis extraction
```

## Implementation Requirements

1. **Small files**: Max 100 lines per file
2. **Simple testing**: One-line assertions, minimal prints
3. **Modular classes**: Single responsibility
4. **DRY inheritance**: Base classes for shared logic
5. **Flexible schemas**: Avoid validation errors with Dict[str, Any]

## File Structure

```
models/
├── constants.py    # 20 lines
├── parsers.py      # 50 lines
└── containers.py   # 60 lines

extractors/
├── base.py        # 30 lines
├── data.py        # 80 lines
└── analysis.py    # 70 lines
```

## Key Simplifications

- Use `Dict[str, Any]` for complex nested structures
- TableModel returns DataFrame via `__getitem__`
- Minimal validation in Pydantic models
- Short methods (< 10 lines each)
- Simple one-line tests: `assert len(tables) == 12`
