"""Build the Teams app sideload package (manifest.json + icons at zip root)."""
import zipfile, json, os

MANIFEST_PATH = "appManifest/manifest.json"
OUT = "devTools/build/PrismParser.zip"

with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
    manifest = json.load(f)

# Re-serialize with consistent formatting
manifest_json = json.dumps(manifest, indent=2)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("manifest.json", manifest_json)
    zf.write("appManifest/color.png", "color.png")
    zf.write("appManifest/outline.png", "outline.png")

with zipfile.ZipFile(OUT, "r") as zf:
    for n in zf.namelist():
        print(f"  {n}")

print(f"Created: {OUT} ({os.path.getsize(OUT)} bytes)")
