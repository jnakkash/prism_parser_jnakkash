import zipfile
import json

with zipfile.ZipFile("xGVHD Hooke in vivo POC CD45 10 and 30.prism", "r") as zf:
    with zf.open("document.json") as f:
        doc = json.load(f)

    # Check the sheetAttributesMap for table names
    sheet_attrs = doc.get("sheetAttributesMap", {})
    data_sheets = doc.get("sheets", {}).get("data", [])

    print("Data sheet IDs and their titles:")
    for sheet_id in data_sheets:
        title = sheet_attrs.get(sheet_id, {}).get("title", "No title")
        print(f'  {sheet_id[:8]}... -> "{title}"')
