#!/usr/bin/env python3
"""Check individual sheet.json files for X-axis info"""

import zipfile
import json

with zipfile.ZipFile("xGVHD Hooke in vivo POC CD45 10 and 30.prism") as z:
    # Find sheet.json files
    sheet_files = [f for f in z.namelist() if f.endswith("/sheet.json")]

    print("=== SHEET.JSON FILES ===")
    for i, sheet_file in enumerate(sheet_files[:2]):
        print(f"\nSheet {i+1}: {sheet_file}")
        with z.open(sheet_file) as f:
            sheet_data = json.load(f)

        # Look for X-axis related fields
        x_fields = ["xDataSet", "xColumn", "dataSets", "tableUID"]
        found_x_info = False
        for field in x_fields:
            if field in sheet_data:
                print(f"  ✓ {field}: {sheet_data[field]}")
                found_x_info = True

        if not found_x_info:
            print("  ⚠️  No X-axis fields found")

        print(f"  All keys: {list(sheet_data.keys())}")
