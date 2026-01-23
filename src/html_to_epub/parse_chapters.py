"""Parse chapters from an html file and create an xhtml file for each chapter.

Any H1 will be the start of a new chapter.

Most likely due to the css at the beginning of my input html file, I have to open
this with BeautifulSoup then convert to lxml.

to install an ePub reader:
winget install 9PFSPMJKKQHT

:author: Shay Hill
:created: 2025-10-11
"""

import itertools as it


import copy
import re
from collections.abc import Iterator
from pathlib import Path

from typing import Callable, cast
import bs4
from lxml import etree
from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

from html_to_epub.epub_namespace import NSMAP, clark


def _new_unique_name_function() -> Callable[[str], str]:
    """Create a function that alters a name until it is unique."""
    seen: set[str] = set()

    def make_unique(anchor: str) -> str:
        if anchor not in seen:
            seen.add(anchor)
            return anchor
        new_anchor = anchor + "_1"
        while new_anchor in seen:
            parts = new_anchor.rsplit("_")
            parts[-1] = str(int(parts[-1]) + 1)
            new_anchor = "_".join(parts)
        seen.add(new_anchor)
        return new_anchor

    return make_unique


def _get_elem_parents(
    elem: EtreeElement, limit: int | None = None
) -> list[EtreeElement]:
    """Get a list of parent elements for an element."""
    parents: list[EtreeElement] = []
    parent = elem.getparent()
    while parent is not None and (limit is None or len(parents) < limit):
        parents.append(parent)
        parent = parent.getparent()
    return parents


def new_chapter(html_title: EtreeElement) -> EtreeElement:
    """Create a new chapter element, inferring id from heading if present.

    :param html_title: A title (h1) element from the HTML file. Each of these will start
        a new chapter.
    :return: The root XHTML element for the chapter.
    """
    root = etree.Element(
        "html", nsmap={None: "http://www.w3.org/1999/xhtml", "epub": NSMAP["epub"]}
    )
    head = etree.SubElement(root, "head")
    title = etree.SubElement(head, "title")

    if html_title.tag == "div":
        title.text = html_title.get("class", "").split()[0]
    else:
        title.text = html_title.text
    _ = etree.SubElement(
        head, "link", rel="stylesheet", href="styles/main.css", type="text/css"
    )
    return root


def _is_tag_with_class(elem: EtreeElement, tag: str, class_: str) -> bool:
    """Check if an element is a tag with a specific class."""
    if elem.tag != tag:
        return False
    return class_ in elem.get("class", "").split()


def _split_chapters(root: EtreeElement) -> Iterator[EtreeElement]:
    """Parse chapters from an html etree.Element and create an xhtml file for each chapter.

    :param root: The root element of the parsed HTML tree.

    Any H1 will be the start of a new chapter. Content before the first H1 will be
    ignored.
    """

    chapter: EtreeElement | None = None
    chapter_num = 0

    body = root.find("body")
    if body is None:
        msg = "Failed to parse root: no <body> element found."
        raise ValueError(msg)

    for elem in body:
        # yield any endnotes sections as divs
        if elem.tag == "div" and elem.get("role") == "doc-endnotes":
            yield elem
            continue

        do_new_chapter = False
        if elem.tag == "h1":
            chapter_num += 1
            do_new_chapter = True
        do_new_chapter = do_new_chapter or (
            chapter_num == 0
            and (
                _is_tag_with_class(elem, "p", "book-title")
                or _is_tag_with_class(elem, "div", "copyright")
                or _is_tag_with_class(elem, "div", "dedication")
            )
        )
        if do_new_chapter:
            chapter = new_chapter(elem)
            yield chapter
            chapter = etree.SubElement(chapter, "body")
            # if elem.tag == "h1":
            #     chapter.set(clark("epub:type"), "chapter")
        if chapter is not None:
            chapter.append(elem)


def reformat_endnotes(*endnotes: EtreeElement) -> EtreeElement:
    """Reformat footnotes in an element to be more suitable for ePub.

    Input html has endnotes as a div containing an ordered list of footnotes. We
    select from this list for the footnotes in each chapter. But first, some
    reformatting is required.

    ```
    <div role="doc-endnotes">
      <ol>
        <li id="fn:1">
          <p>
            note <a href="#fnref:1" role="doc-backlink">&#8617;</a>
          </p>
        </li>
        <li id="fn:2">
          <p>
            note <a href="#fnref:1" role="doc-backlink">&#8617;</a>
          </p>
        </li>
      </ol>
    </div>
    ```

    - change the div-ol-li-p-a to a div-div-p-a structure. The `endnotes` arguments
      can each be any container containing sometag-p-a structures.
    - add endnote numbers to the the endnote text. Not every chapter will have
      every endnote, so we need some indicator of which endnote is which.
    - add `epub:type="endnote"` to each endnote div.
    - change the backlink text to "↩ back". Many fonts do not have `&#8617;`, and
      tiny links are hard to click on a touchscreen even when the character is
      present.

    ```
    <div role="doc-endnotes" epub:type="footnotes">
      <div id="fn:1" epub:type="footnote">
        <p>
          <em>note 1</em>: note <a href="#fnref:1" role="doc-backlink">&#8617; back</a>
        </p>
      </div>
      <div id="fn:2" epub:type="footnote">
        <p>
          <em>note 2</em>: note <a href="#fnref:2" role="doc-backlink">&#8617; back</a>
        </p>
      </div>
    </dij>
    ```
    """
    nested_backlinks = cast(
        "list[list[EtreeElement]]",
        [x.xpath(".//*[@role='doc-backlink']") for x in endnotes],
    )
    backlinks = list(it.chain(*nested_backlinks))

    # combine all endnotes into a single div
    div = copy.deepcopy(endnotes[0])  # use a copy to preserve attributes
    for x in div:
        div.remove(x)
    div.tag = "div"

    for link in backlinks:
        _, grandp = _get_elem_parents(link, limit=2)
        # convert li (or whatever the grandparent may be) to div
        grandp.tag = "div"
        # grandp.set("role", "doc-footnote")
        div.append(grandp)
    return div


def _replace_svg_references_with_png(root: EtreeElement) -> None:
    """Replace any .svg image src attributes with a .png with the same stem."""
    for img in root.findall(".//img"):
        img_src = img.get("src")
        if isinstance(img_src, str) and img_src.endswith(".svg"):
            img.set("src", img_src[:-4] + ".png")


def _ensure_unique_anchor_names_for_headings(root: EtreeElement) -> None:
    """Ensure that all heading anchor names are unique within the element tree.

    This project only uses anchors for h2, but doing them all is simpler and may help
    in the future.
    """
    alter_if_necessary_to_make_unique = _new_unique_name_function()
    for tag in ["h1", "h2", "h3", "h4", "h5", "h6"]:
        for elem in root.findall(f".//{tag}"):
            anchor = alter_if_necessary_to_make_unique(str(elem.get("id")))
            elem.set("id", anchor)


def _add_required_endnote_attributes(root: EtreeElement) -> None:
    """Add required attributes to endnote elements in the element tree.

    And add some appearance / QOL improvements for ePub readers.
    """
    for nr in root.findall(".//*[@role='doc-noteref']"):
        nr.set(clark("epub:type"), "noteref")
        # Consolidate all link attributes (the sup id will be something like
        # `fnref1`) into the `a` element.
        sup = _get_elem_parents(nr, limit=1)[0]
        nr.set("id", sup.get("id", ""))
        del sup.attrib["id"]
        del nr.attrib["rel"]
        if nr.text:
            nr.text = f"[{nr.text}]"  # easier to click on touchscreens

    for bl in root.findall(".//*[@role='doc-backlink']"):
        bl.text = "↩ back"  # easier to click on touchscreens
        parent, grandp = _get_elem_parents(bl, limit=2)

        grandp.set(clark("epub:type"), "footnote")
        grandp_id = grandp.get("id", "")
        if bl_number := re.match(r"fn(\d+)", grandp_id):
            parent.text = f"{bl_number.group(1)}. {parent.text or ''}"
        else:
            msg = r"Failed to infer endnote number: 'id' does not match r'fn:(\d+)'."
            raise ValueError(msg)


def _remove_colons_from_ids(root: EtreeElement) -> None:
    """Remove colons from all id attributes in the element tree."""
    for elem in root.iter():
        id_attr = elem.get("id", "")
        if ":" in id_attr:
            new_id = id_attr.replace(":", "")
            elem.set("id", new_id)
        href_attr = elem.get("href", "")
        if ":" in href_attr:
            new_href = href_attr.replace(":", "")
            elem.set("href", new_href)

# def _switch_del_to_strikethrough(root: EtreeElement) -> None:
#     """Switch all <del> elements to <span class="strikethrough"> elements."""
#     for del_elem in root.findall(".//del"):
#         del_elem.tag = "span"
#         del_elem.set("class", "strikethrough")


def _project_specific_kludges(root: EtreeElement) -> None:
    """Change fill colors to fill shades when discussing images."""

    # Remove the question-mark pie chart. It is in an img element inside a p element.
    for p in root.findall(".//img[@src='images/city_one_of_five.svg']"):
        parent, grandp = _get_elem_parents(p, limit=2)
        grandp.remove(parent)

    # remove reference to fill colors (use shaded or dark instead)
    seen: set[str] = set()
    replacements = [
        ("The red line is the average", "The dashed line is the average"),
        ("has a yellow area covering", "has a shaded area covering"),
        ("outside the yellow area", "outside the shaded area"),
        ("notice the red bars", "notice the dark bars"),
        ("Those red bars are", "Those dark bars are"),
        ("get a red outcome", "get a dark-bar outcome"),
        ("raises the (red) bar", "raises the bar"),
    ]
    for p in root.findall(".//p"):
        for old, new in replacements:
            p_text = p.text or ""
            if old in p_text:
                seen.add(old)
                p.text = p_text.replace(old, new)
    missed = seen - {old for old, _ in replacements}
    if missed:
        msg = f"Missed some replacements: {missed}"
        raise ValueError(msg)

    # add a heading above the dedication
    for div in root.findall(".//div[@class='dedication']"):
        dedication_h2 = etree.Element("h2", id="Dedication")
        dedication_h2.text = "Dedication"
        div.insert(0, dedication_h2)


def parse_chapters(input_html: Path) -> list[EtreeElement]:
    """Parse chapters from an html file and create an xhtml file for each chapter.

    :param input_html: The input html file.
    :param output_dir: The output directory to write the xhtml files to.

    Any H1 will be the start of a new chapter. Content before the first H1 will be
    ignored.
    """
    with open(input_html, encoding="utf-8") as f:
        soup = bs4.BeautifulSoup(f, "html.parser")
    root = etree.fromstring(str(soup), etree.HTMLParser())

    _remove_colons_from_ids(root)
    # _switch_del_to_strikethrough(root)
    _project_specific_kludges(root)
    _replace_svg_references_with_png(root)
    _ensure_unique_anchor_names_for_headings(root)
    _add_required_endnote_attributes(root)

    split = list(_split_chapters(root))
    chapters = [x for x in split if x.tag == "html"]
    endnotes = [x for x in split if x.tag == "div" and x.get("role") == "doc-endnotes"]
    if not endnotes or not chapters:
        return chapters

    endnotes_elem = reformat_endnotes(*endnotes)
    for chapter in chapters:
        refs = list(chapter.xpath(".//*[@role='doc-noteref']"))
        if not refs:
            continue
        chap_notes = copy.deepcopy(endnotes_elem)
        ref_ids = [x.get("href", "").lstrip("#") for x in refs if x.get("href")]
        print(ref_ids)
        ids = [x.get("id") for x in chap_notes]
        print(ids)
        for en in (x for x in chap_notes if x.get("id") not in ref_ids):
            chap_notes.remove(en)
        body = chapter.find("body")
        if body is None:
            msg = "Chapter has no body element"
            raise ValueError(msg)
        print(len(chap_notes))
        if len(chap_notes):
            fn_head = etree.SubElement(body, "h3", attrib={"class": "footnote_header"})
            fn_head.text = "notes"
            body.append(chap_notes)

    return chapters
