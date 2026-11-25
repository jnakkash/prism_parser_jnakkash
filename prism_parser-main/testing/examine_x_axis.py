#!/usr/bin/env python3
"""Examine table metadata to understand X-axis structure"""

import zipfile
import json

# Look at the table metadata to find X-axis info
with zipfile.ZipFile("xGVHD Hooke in vivo POC CD45 10 and 30.prism") as z:
    # Find table JSON files
    table_files = [f for f in z.namelist() if f.startswith("data/tables/") and f.endswith(".json")]

    print("=== TABLE METADATA EXAMINATION ===")
    for i, table_file in enumerate(table_files[:4]):  # Check all tables
        print(f'\nTable {i+1}: {table_file.split("/")[-2]}')
        with z.open(table_file) as f:
            table_data = json.load(f)

        # Look for X-axis related fields
        x_fields = ["xDataSet", "xColumn", "xAxis", "independentVariable"]
        found_x_info = False
        for field in x_fields:
            if field in table_data:
                print(f"  ✓ {field}: {table_data[field]}")
                found_x_info = True

        if not found_x_info:
            print("  ⚠️  No explicit X-axis fields found")

        # Check dataset information
        if "dataSets" in table_data:
            datasets = table_data["dataSets"]
            print(f'  dataSets: {datasets[:3]}{"..." if len(datasets) > 3 else ""}')

        # Print all keys for reference
        print(f"  All keys: {list(table_data.keys())}")
