"""Convert svg images for the print version to ePub suitable.

This involves changing widths from pt to em.

:author: Shay Hill
:created: 2025-10-16
"""

import svg_ultralight as su
from html_to_epub.paths import IMAGES
from pathlib import Path
from lxml import etree
from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

IMAGES = Path.home() / r"GitHub/Python/svg_drawings/apps/make-rules-book/output"


# Assuming a 12pt font size for the print book, ems will be calculated as pt / 12.
_PT_TO_EM = 12.0


class RootDims:
    """Dimensions of an svg root element."""

    def __init__(self, root: EtreeElement) -> None:
        """Initialize with an svg root element."""
        self.root = root

    @property
    def bbox(self) -> su.BoundingBox:
        """Return the bounding box of the svg root element."""
        view_box = self.root.get("viewBox")
        if view_box is None:
            msg = "No viewBox attribute in svg root element."
            raise ValueError(msg)
        x, y, w, h = map(float, view_box.split())
        return su.BoundingBox(x, y, w, h)

    @property
    def input_w(self) -> tuple[float, str | None]:
        """Return the input width and its unit."""
        width = self.root.get("width")
        if width is None or width[-2:] != "pt":
            return (self.bbox.width, None)
        return (float(width[:-2]), width[-2:])

    @property
    def input_h(self) -> tuple[float, str | None]:
        """Return the input height and its unit."""
        height = self.root.get("height")
        if height is None or height[-2:] != "pt":
            return (self.bbox.height, None)
        return (float(height[:-2]), height[-2:])

    @property
    def em_w(self) -> str:
        """Return the width in em."""
        value, unit = self.input_w
        if unit is None:
            msg = "No provision for units other than 'pt'"
            raise NotImplementedError(msg)
        if unit == "pt":
            return f"{su.format_number(value)}em"
        msg = f'No provision for units other than "pt" in width: {unit}'
        raise NotImplementedError(msg)

    @property
    def em_h(self) -> str:
        """Return the height in em."""
        value, unit = self.input_h
        if unit is None:
            msg = "No provision for units other than 'pt'"
            raise NotImplementedError(msg)
        if unit == "pt":
            return f"{su.format_number(value)}em"
        msg = f'No provision for units other than "pt" in height: {unit}'
        raise NotImplementedError(msg)


wide_img = 270 * _PT_TO_EM
thin_img = 186 * _PT_TO_EM


def pt_to_em(path: Path, output: Path) -> Path:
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
    root = etree.parse(path).getroot()

    dims = RootDims(root)
    value_w, unit_w = dims.input_w
    _, unit_h = dims.input_h

    if not unit_w == unit_h == 'pt':
        msg = f"Units other than 'pt' not supported: {unit_w}, {unit_h}"
        raise NotImplementedError(msg)

    print_width=  f"{su.format_number(value_w * _PT_TO_EM)}em"

    blem = su.parse(path)
    blem.width = value_w
    root = su.new_svg_root_around_bounds(blem, print_width = print_width)
    root.append(blem.elem)
    return Path(su.write_svg (output, root))





