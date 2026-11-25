#!/usr/bin/env python3
"""Check sheet metadata and dataset files for X-axis info"""

import zipfile
import json

with zipfile.ZipFile("xGVHD Hooke in vivo POC CD45 10 and 30.prism") as z:
    # Check document.json for sheet info
    print("=== DOCUMENT.JSON SHEET INFO ===")
    with z.open("document.json") as f:
        doc_data = json.load(f)

    # Look at sheet structure
    if "sheets" in doc_data:
        for i, sheet in enumerate(list(doc_data["sheets"].values())[:2]):
            print(f"\nSheet {i+1}:")
            sheet_keys = list(sheet.keys())
            print(f"  Keys: {sheet_keys}")

            # Look for X-axis related fields
            x_fields = ["xDataSet", "xColumn", "xAxis", "independentVariable", "dataSets"]
            for field in x_fields:
                if field in sheet:
                    print(f"  ✓ {field}: {sheet[field]}")

    # Check dataset files
    print("\n=== DATASET FILES ===")
    dataset_files = [f for f in z.namelist() if f.startswith("data/dataSets/") and f.endswith(".json")]
    for i, dataset_file in enumerate(dataset_files[:3]):
        print(f'\nDataset {i+1}: {dataset_file.split("/")[-1]}')
        with z.open(dataset_file) as f:
            dataset_data = json.load(f)

        # Look for X-axis indicators
        x_indicators = ["isXData", "isIndependent", "xAxis", "type"]
        for field in x_indicators:
            if field in dataset_data:
                print(f"  {field}: {dataset_data[field]}")

        print(f"  All keys: {list(dataset_data.keys())}")
