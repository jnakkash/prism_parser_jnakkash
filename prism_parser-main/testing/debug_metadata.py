from prism_extractor.parser import PrismParser
import json

# Test the document metadata structure
file_path = "xGVHD Hooke in vivo POC CD45 10 and 30.prism"
parser = PrismParser(file_path)
doc = parser.parse()

print("=== DOCUMENT METADATA INVESTIGATION ===")
print("Available metadata attributes:")
for attr in dir(doc.metadata):
    if not attr.startswith("_"):
        print(f"  {attr}")

print("\n=== CHECKING FOR SHEET ATTRIBUTES ===")
print(f'Has sheet_attributes_map: {hasattr(doc.metadata, "sheet_attributes_map")}')

# Check raw metadata dict
if hasattr(doc.metadata, "__dict__"):
    raw_dict = doc.metadata.__dict__
    print("\nRaw metadata keys:")
    for key in raw_dict.keys():
        print(f"  {key}")

    # Look for anything that might contain sheet info
    for key, value in raw_dict.items():
        if "sheet" in key.lower() or "table" in key.lower():
            print(f"\n{key}: {type(value)}")
            if isinstance(value, dict) and len(value) < 10:
                print(f"  Content: {value}")
            elif hasattr(value, "__dict__"):
                print(f"  Attributes: {list(value.__dict__.keys())}")
