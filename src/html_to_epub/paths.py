"""Configuration for file paths used in the project.

:author: Shay Hill
:created: 2025-10-14
"""

from pathlib import Path

INKSCAPE = str(Path(r"C:\Program Files\Inkscape\bin\inkscape"))

PROJECT_ROOT = Path(__file__).parents[2]

INPUT_DIR = PROJECT_ROOT / "input"
OUTPUT_DIR = PROJECT_ROOT / "output"

for dir in (INPUT_DIR, OUTPUT_DIR):
    dir.mkdir(exist_ok=True)

# ===================================================================================
#   Identify input files that must exist for the project to run
# ===================================================================================

MAKE_RULES = Path.home() / "GitHub/Python/make_rules"

HTML = MAKE_RULES / "output/generated_html/make_rules.html"
IMAGES = MAKE_RULES / "input/markdown/images_epub"
COVER_IMAGE = IMAGES / "horse_cover_epub.png"
CSS = INPUT_DIR / "main.css"
FONTS = INPUT_DIR / "fonts"

for source_file in (HTML, IMAGES, CSS, FONTS):
    assert source_file.exists(), f"Required file not found: {source_file}"
