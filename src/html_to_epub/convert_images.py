"""Convert svg images for the print version to ePub suitable.

This involves changing widths from pt to em.

:author: Shay Hill
:created: 2025-10-16
"""
import copy

import svg_ultralight as su
from html_to_epub.paths import IMAGES
from pathlib import Path
from lxml import etree
from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from html_to_epub.epub import EpubBook

IMAGES = Path.home() / r"GitHub/Python/svg_drawings/apps/make-rules-book/output"

INKSCAPE = str(Path(r"C:\Program Files\Inkscape\bin\inkscape"))

def replace_color(blem: su.BoundElement, old: str, new: str) -> None:
    """Replace a color everywhere it occurs in an svg element."""
    for elem in blem.elem.xpath(f"//*[@fill='{old}']"):
        elem.set("fill", new)
    for elem in blem.elem.xpath(f"//*[@stroke='{old}']"):
        elem.set("stroke", new)

def pt_to_em(book, path: Path, output: Path) -> Path:
    """Convert pt to em.

    The original images were (in some cases, cleverly) sized with width and height
    svg attributes in 'pt' to fit a full-ish or half-ish page widths for the printed
    book. Some special cases (the tiles_n images) were sized so that they would all
    be the same height, because they only differed by number of columns.

    Other images were not sized with width and height, but fit nicely instead due to
    jhe dimensions of their viewBoxes.

    One image (simple_fs_card2.svg) has been replaced and it naturally sized to 3.5
    (pt or em or px or whatever the display decides) wide.

    Fix all of these.
    """
    blem = su.parse(path)

    # forget it, let's just convert to png
    if path.stem == book.cover:
        blem.width = book.cover_width
    else:
        blem.width = book.image_width


    # ===============================================================================
    #   per-image kludges
    # ===============================================================================

    if 'fish' in path.stem:
        for elem in blem.elem.xpath(f"//*[@style='fill: #ffc740; stroke: #ffc740']"):
            elem.set('style', 'fill: #eeeeee; stroke: #eeeeee')
    if 'trend' in path.stem:
        replace_color(blem, "#ff6666", "#444444")
        replace_color(blem, "#01b8aa", "#bbbbbb")
    if path.stem in ('coin_flips_abs', 'coin_flips_raw'):
        # find the red line
        tline = blem.elem.xpath("//*[@stroke='red']")[0]
        dashed = copy.deepcopy(tline)
        tline.getparent().append(dashed)
        tline.set('stroke', '#333333')
        tline.set('stroke-width', '4')
        dashed.set('stroke', '#ffffff')
        dashed.set("stroke-dasharray", "10,3")
        dashed.set('stroke-width', '2')


    root = su.new_svg_root_around_bounds(blem)
    root.append(blem.elem)
    as_svg = su.write_svg(output.with_suffix('.svg'), root)
    as_png = Path(su.write_png_from_svg(INKSCAPE, as_svg))
    Path(as_svg).unlink()
    return as_png






