"""Parse chapters from an html file and create an xhtml file for each chapter.

Any H1 will be the start of a new chapter. Content before the first H1 will be ignored.

to install an ePub reader:
winget install 9PFSPMJKKQHT

:author: Shay Hill
:created: 2025-10-11
"""

import re
import uuid
from collections.abc import Iterator
from pathlib import Path

import bs4
from bs4.element import Tag
from lxml import etree
from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

_CSS_CLASS = re.compile(r"\.(?P<class_name>\w[\w\-]*)\b")

_KEEP_ATTRIBS = {"class", "id", "href", "role"}
_DUMP_ATTRIBS: set[str] = set()


def extract_css_class_names(css: Path) -> set[str]:
    """Extract unique class names from a CSS file.

    :param file_path: The path to the CSS file to be parsed.
    :type file_path: str
    :return: A list of unique class names found in the CSS file.
    :rtype: List[str]
    """
    if not css.exists():
        return set()
    with css.open(encoding="utf-8") as f:
        css_content = f.read()
    return {match.group("class_name") for match in _CSS_CLASS.finditer(css_content)}


def transfer_attributes(html_elem: Tag, xml_elem: EtreeElement) -> None:
    """Transfer attributes from a BeautifulSoup Tag to an lxml Element.

    Only attributes in the _KEEP_ATTRIBS set will be transferred.

    :param html_elem: The BeautifulSoup Tag to transfer attributes from.
    :param xml_elem: The lxml Element to transfer attributes to.
    """
    unknown_attrs = set(html_elem.attrs) - _KEEP_ATTRIBS - _DUMP_ATTRIBS
    if unknown_attrs:
        msg = f"Unknown attributes found: {unknown_attrs}"
        raise NotImplementedError(msg)

    for attr in set(html_elem.attrs) & _KEEP_ATTRIBS:
        value = html_elem.attrs[attr]
        if isinstance(value, str):
            xml_elem.set(attr, value)
        else:
            xml_elem.set(attr, " ".join(value))


def new_chapter(html_title: Tag) -> EtreeElement:
    """Create a new chapter element, inferring id from heading if present.

    :param html_title: A title (h1) tag from the HTML file. Each of these will start
        a new chapter.
    :return: A tuple of the chapter ID and the root XHTML element for the chapter.
    """
    root = etree.Element("html", nsmap={None: "http://www.w3.org/1999/xhtml"})
    head = etree.SubElement(root, "head")
    title = etree.SubElement(head, "title")
    title.text = html_title.text
    _ = etree.SubElement(
        head, "link", rel="stylesheet", href="../styles/main.css", type="text/css"
    )
    return root


def _parse_chapters(input_html: Path) -> Iterator[EtreeElement]:
    """Parse chapters from an html file and create an xhtml file for each chapter.

    :param input_html: The input html file.
    :param output_dir: The output directory to write the xhtml files to.

    Any H1 will be the start of a new chapter. Content before the first H1 will be
    ignored.
    """
    if not input_html.exists():
        msg = "The input HTML file does not exist: '{input_html}'"
        raise FileNotFoundError(msg)

    with input_html.open(encoding="utf-8") as f:
        soup = bs4.BeautifulSoup(f, "html.parser")

    chapter: EtreeElement | None = None

    for elem in (x for x in soup if isinstance(x, Tag)):
        if elem.name == "h1":
            chapter = new_chapter(elem)
            yield chapter
            chapter = etree.SubElement(chapter, "body")
            chapter.append(etree.fromstring(str(elem)))
        elif chapter is not None:
            chapter.append(etree.fromstring(str(elem)))


def parse_chapters(input_html: Path) -> list[EtreeElement]:
    """Parse chapters from an html file and create an xhtml file for each chapter.

    :param input_html: The input html file.
    :param output_dir: The output directory to write the xhtml files to.

    Any H1 will be the start of a new chapter. Content before the first H1 will be
    ignored.
    """
    return list(_parse_chapters(input_html))
