#!/usr/bin/env python3
"""Check sheet metadata and dataset files for X-axis info"""

import zipfile
import json

with zipfile.ZipFile("xGVHD Hooke in vivo POC CD45 10 and 30.prism") as z:
    # Check document.json for sheet info
    print("=== DOCUMENT.JSON STRUCTURE ===")
    with z.open("document.json") as f:
        doc_data = json.load(f)

    # Show top-level structure
    print(f"Top-level keys: {list(doc_data.keys())}")

    if "sheets" in doc_data:
        print(f"Sheets type: {type(doc_data['sheets'])}")
        if isinstance(doc_data["sheets"], dict):
            sheet_ids = list(doc_data["sheets"].keys())[:2]
            for sheet_id in sheet_ids:
                sheet = doc_data["sheets"][sheet_id]
                print(f"\nSheet {sheet_id[:8]}:")
                print(f"  Type: {type(sheet)}")
                if isinstance(sheet, dict):
                    x_fields = ["xDataSet", "dataSets", "tableUID"]
                    for field in x_fields:
                        if field in sheet:
                            print(f"  ✓ {field}: {sheet[field]}")
                    print(f"  Keys: {list(sheet.keys())}")

    # Check a few dataset files
    print("\n=== DATASET FILES ===")
    dataset_files = [f for f in z.namelist() if f.startswith("data/dataSets/") and f.endswith(".json")]
    for i, dataset_file in enumerate(dataset_files[:2]):
        print(f'\nDataset {i+1}: {dataset_file.split("/")[-1][:8]}...')
        with z.open(dataset_file) as f:
            dataset_data = json.load(f)

        print(f"  Keys: {list(dataset_data.keys())}")
        if "title" in dataset_data:
            print(f"  Title: {dataset_data['title']}")
