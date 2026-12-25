"""Build a clean ZIP of the isolated preview package; never includes local .env secrets."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
PACKAGE = DIST / "yosin_ar_radar"
REQUIRED_FILES = [
    "config/map_layers_48.json", "app/__init__.py", "app/main.py", "app/models.py",
    "app/maps/__init__.py", "app/maps/layer_guard.py", "app/maps/router.py",
    "static/css/yosin-dashboard.css", "static/js/layers-manager.js",
    "templates/dashboard.html", ".env.example", "requirements.txt", "tests/test_smoke.py", "README.md",
]
def build():
    missing = [name for name in REQUIRED_FILES if not (ROOT / name).is_file()]
    if missing:
        raise SystemExit("Missing required files: " + ", ".join(missing))
    PACKAGE.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_FILES:
        target = PACKAGE / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    archive = DIST / "yosin_ar_radar_preview.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as zf:
        for path in PACKAGE.rglob("*"):
            if path.is_file():
                zf.write(path, path.relative_to(DIST))
    print(f"Built {archive} ({len(REQUIRED_FILES)} files)")
    return archive
if __name__ == "__main__":
    build()
