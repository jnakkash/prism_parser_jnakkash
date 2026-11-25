"""
Comprehensive analysis of xGVHD Hooke in vivo POC CD45 10 and 30.prism file
"""
from prism_extractor.parser import PrismParser
import pandas as pd
import json
from pathlib import Path

def analyze_prism_file(prism_file):
    """Parse and analyze Prism file"""
    print(f"Analyzing: {prism_file}")
    print("=" * 80)

    # Parse the file
    parser = PrismParser(prism_file)
    doc = parser.parse()

    # Get summary
    summary = parser.get_summary()
    print("\n[SUMMARY]")
    print(f"  Tables: {summary['tables']}")
    print(f"  Analyses: {summary['analyses']}")
    print(f"  Raw Datasets: {summary['datasets']}")
    print(f"  Creator: {summary['creator']}")

    # Extract metadata
    print("\n[METADATA]")
    metadata = doc.metadata
    print(f"  Creator: {metadata.creator}")
    print(f"  Created: {metadata.created}")
    print(f"  Format Version: {metadata.format_version}")
    if hasattr(metadata, '__dict__'):
        extra_fields = {k: v for k, v in metadata.__dict__.items()
                       if k not in ['creator', 'created', 'format_version', 'sheet_attributes_map']}
        if extra_fields:
            print(f"  Additional Fields: {extra_fields}")

    # List all tables
    print("\n[TABLES]")
    print(f"Found {len(doc.tables)} tables:")
    for table_name, table in doc.tables.items():
        print(f"\n  Table: '{table_name}'")
        print(f"    Shape: {table.data.shape}")
        print(f"    Columns: {list(table.data.columns)}")
        print(f"    Index: {table.data.index.name if hasattr(table.data.index, 'name') else 'MultiIndex'}")

        # Show first few rows
        print("    First 5 rows:")
        print(table.data.head().to_string(max_rows=5).replace('\n', '\n    '))

    # List all analyses
    if doc.analyses:
        print("\n[ANALYSES]")
        print(f"Found {len(doc.analyses)} analyses:")
        for analysis_name, analysis in doc.analyses.items():
            print(f"\n  Analysis: '{analysis_name}'")
            print(f"    Input Tables: {analysis.input_tables}")
            print(f"    Analysis Type: {analysis.analysis_type}")

            if analysis.result_tables:
                print(f"    Result Tables: {len(analysis.result_tables)}")
                for result_name, result_table in analysis.result_tables.items():
                    print(f"      {result_name}:")
                    if hasattr(result_table, 'data'):
                        print(f"        Shape: {result_table.data.shape}")
                        print("        Preview:")
                        print(result_table.data.head().to_string(max_rows=5).replace('\n', '\n        '))
                    else:
                        print(f"        {result_table}")

    # Export data to CSV files
    output_dir = Path("analysis_output")
    output_dir.mkdir(exist_ok=True)

    print(f"\n[EXPORT]")
    print(f"Exporting data to: {output_dir.absolute()}")

    for table_name, table in doc.tables.items():
        safe_name = table_name.replace(" ", "_").replace("/", "_")
        csv_path = output_dir / f"{safe_name}.csv"
        table.data.to_csv(csv_path)
        print(f"  Exported: {csv_path.name}")

    # Create a summary JSON
    summary_data = {
        "file": str(prism_file),
        "metadata": {
            "creator": metadata.creator,
            "created": metadata.created,
            "format_version": metadata.format_version
        },
        "tables": {
            name: {
                "shape": list(table.data.shape),
                "columns": list(table.data.columns),
                "row_count": len(table.data)
            }
            for name, table in doc.tables.items()
        },
        "analyses": {
            name: {
                "source_table": analysis.input_tables[0] if analysis.input_tables else "Unknown",
                "analysis_type": analysis.analysis_type
            }
            for name, analysis in doc.analyses.items()
        } if doc.analyses else {}
    }

    summary_path = output_dir / "summary.json"
    with open(summary_path, 'w') as f:
        json.dump(summary_data, f, indent=2)
    print(f"  Exported: {summary_path.name}")

    print("\n" + "=" * 80)
    print("Analysis complete!")

    return doc

if __name__ == "__main__":
    prism_file = "xGVHD Hooke in vivo POC CD45 10 and 30.prism"
    doc = analyze_prism_file(prism_file)
