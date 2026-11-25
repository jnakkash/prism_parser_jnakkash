#!/usr/bin/env python3
"""Check table objects in data sheets for X-axis info"""

import zipfile
import json

with zipfile.ZipFile("xGVHD Hooke in vivo POC CD45 10 and 30.prism") as z:
    # Find data sheet.json files
    data_sheet_files = [f for f in z.namelist() if "/sheets/" in f and f.endswith(".json")]

    print("=== TABLE OBJECTS IN DATA SHEETS ===")
    for i, sheet_file in enumerate(data_sheet_files[:2]):
        print(f'\nData Sheet {i+1}: {sheet_file.split("/")[-2][:8]}...')
        with z.open(sheet_file) as f:
            sheet_data = json.load(f)

        if "table" in sheet_data:
            table = sheet_data["table"]
            print(f"  Table keys: {list(table.keys())}")

            # Look for X-axis related fields in table
            x_fields = ["xDataSet", "xColumn", "dataSets"]
            for field in x_fields:
                if field in table:
                    print(f"  ✓ {field}: {table[field]}")

            # Check if there's a reference to table UID
            if "tableUID" in table or "$id" in table:
                table_uid = table.get("tableUID") or table.get("$id")
                print(f"  Table UID: {table_uid}")
