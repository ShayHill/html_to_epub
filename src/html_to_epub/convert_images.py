"""Convert svg images to png for epub output.

My narrow sample of epub readers is only two readers, and their output did not match
with svgs. Svgs also have the important downside of choking the e-reader if they have
too many paths. Conovert to png to be safe.

This module also hides per-project image cleats for the Make Rules book.

:author: Shay Hill
:created: 2025-10-16
"""

import copy
from pathlib import Path

import svg_ultralight as su

from html_to_epub.paths import INKSCAPE


def _replace_color(blem: su.BoundElement, old: str, new: str) -> None:
    """Replace a color everywhere it occurs in an svg element."""
    for elem in blem.elem.xpath(f"//*[@fill='{old}']"):
        elem.set("fill", new)
    for elem in blem.elem.xpath(f"//*[@stroke='{old}']"):
        elem.set("stroke", new)


def svg_to_png(svg_path: Path, png_path: Path, width: float) -> Path:
    """Convert pt to em.

    :param svg_path: Path to the svg file to convert.
    :param png_path: Path to save the converted png file.
    :param width: Width in em units.
    :return: Path to the converted png file.
    """
    blem = su.parse(svg_path)
    blem.width = width

    # ===============================================================================
    #   per-image kludges
    # ===============================================================================

    if svg_path.stem == "city_die":
        ns = {'svg': 'http://www.w3.org/2000/svg'}
        for g in blem.elem.xpath('.//svg:g', namespaces=ns):
            if g.get('fill') is None:
                g.set('fill', '#999999')
            else:
                g.set('fill', '#000000')
    if "fish" in svg_path.stem:
        # for elem in blem.elem.xpath(f"//*[@style='fill: #ffc740; stroke: #ffc740']"):
        #     elem.set("style", "fill: #eeeeee; stroke: #eeeeee")
        # make red bars dark
        for elem in blem.elem.xpath(f"//*[@style='fill: #cf3805']"):
            elem.set("style", "fill: #444444; stroke: #eeeeee; opacity: 0.9")
        for elem in blem.elem.xpath(f"//*[@style='fill: #aec049; opacity: 0.8']"):
            elem.set("style", "fill: #eeeeee; stroke: #444444; opacity: 0.9")
    if "trend" in svg_path.stem:
        _replace_color(blem, "#ff6666", "#444444")
        _replace_color(blem, "#01b8aa", "#bbbbbb")
    if svg_path.stem in ("coin_flips_abs", "coin_flips_raw"):
        # find the red line
        tline = blem.elem.xpath("//*[@stroke='red']")[0]
        dashed = copy.deepcopy(tline)
        tline.getparent().append(dashed)
        tline.set("stroke", "#333333")
        tline.set("stroke-width", "4")
        dashed.set("stroke", "#ffffff")
        dashed.set("stroke-dasharray", "10,3")
        dashed.set("stroke-width", "2")
    if svg_path.stem == "tiles_lose_less":
        _replace_color(blem, "#008181", "#bbbbbb")
        _replace_color(blem, "red", "#444444")

    root = su.new_svg_root_around_bounds(blem)
    root.append(blem.elem)
    as_svg = su.write_svg(png_path.with_suffix(".svg"), root)
    as_png = Path(su.write_png_from_svg(INKSCAPE, as_svg))
    Path(as_svg).unlink()
    return as_png
