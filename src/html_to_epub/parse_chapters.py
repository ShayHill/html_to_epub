"""Parse chapters from an html file and create an xhtml file for each chapter.

Any H1 will be the start of a new chapter. Content before the first H1 will be ignored.

to install an ePub reader:
winget install 9PFSPMJKKQHT

:author: Shay Hill
:created: 2025-10-11
"""

import copy
import re
from collections.abc import Iterator
from pathlib import Path

import bs4
from bs4.element import Tag
from lxml import etree
from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

from html_to_epub.epub_namespace import NSMAP, clark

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


def new_chapter(html_title: Tag) -> EtreeElement:
    """Create a new chapter element, inferring id from heading if present.

    :param html_title: A title (h1) tag from the HTML file. Each of these will start
        a new chapter.
    :return: A tuple of the chapter ID and the root XHTML element for the chapter.
    """
    root = etree.Element(
        "html", nsmap={None: "http://www.w3.org/1999/xhtml", "epub": NSMAP["epub"]}
    )
    head = etree.SubElement(root, "head")
    title = etree.SubElement(head, "title")
    if html_title.name == "div":
        title.text = html_title.attrs.get("class")[0]
    else:
        title.text = html_title.text
    _ = etree.SubElement(
        head, "link", rel="stylesheet", href="styles/main.css", type="text/css"
    )
    return root


chapter_starting_classes = [["book-title"], ["copyright"], ["dedication"]]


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
    chapter_num = 0

    anchor_names: set[str] = set()

    for elem in (x for x in soup if isinstance(x, Tag)):
        if elem.name == "div" and elem.attrs.get("role") == "doc-endnotes":
            yield etree.fromstring(str(elem))
            continue
        imgs = elem.find_all("figure") or ()
        if img_elem := elem.find("img"):
            img_alt = img_elem.get("alt", "")
            if img_alt.startswith("coin_flip"):
                class_ = img_elem.get("class", [])
                class_.append("coin-flip")
                img_elem["class"] = class_
            elif img_alt.startswith("simple_fs"):
                class_ = img_elem.get("class", [])
                class_.append("simple-fs")
                img_elem["class"] = class_
            elif img_alt.startswith("chances") or img_alt.startswith("average-diefer"):
                class_ = img_elem.get("class", [])
                class_.append("formula")
                img_elem["class"] = class_
            else:
                print(img_alt)

        do_new_chapter = False
        if elem.name == "h1":
            chapter_num += 1
            do_new_chapter = True
        do_new_chapter = do_new_chapter or (
            chapter_num == 0
            and elem.name == "p"
            and elem.attrs.get("class") == ["book-title"]
        )
        do_new_chapter = do_new_chapter or (
            chapter_num == 0
            and elem.name == "div"
            and elem.attrs.get("class")[0] in {"copyright", "dedication"}
        )
        if do_new_chapter:
            chapter = new_chapter(elem)
            yield chapter
            chapter = etree.SubElement(chapter, "body")
            if elem.attrs.get("class") == ["dedication"]:
                heading = etree.SubElement(chapter, "h2")
                heading.text = "Dedication"
            chapter.append(etree.fromstring(str(elem)))
        elif chapter is not None:
            if chapter_num and elem.name == "h2":
                # ensure anchor name is unique
                anchor = elem.get("id") or "sec"
                while anchor in anchor_names:
                    anchor = f"ch{chapter_num}_{anchor}"
                anchor_names.add(anchor)
            chapter.append(etree.fromstring(str(elem)))


def reformat_endnotes(endnotes: EtreeElement) -> None:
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

    - change the ol to a sequence of asides
    - add footnote numbers to the the footnote text. Not every chapter will have
      every footnote, so we need some indicator of which footnote is which.
    - add `epub:type="footnote"` to each aside
    - change the backlink text to "↩ back". Many fonts do not have `&#8617;`, and
      tiny links are hard to click on a touchscreen even when the character is
      present.

    ```
    <div role="doc-endnotes">
      <aside id="fn:1" epub:type="footnote">
        <p>
          <em>note 1</em>: note <a href="#fnref:1" role="doc-backlink">&#8617; back</a>
        </p>
      </aside>
      <aside id="fn:2" epub:type="footnote">
        <p>
          <em>note 2</em>: note <a href="#fnref:2" role="doc-backlink">&#8617; back</a>
        </p>
      </aside>
    </div>
    ```
    """
    cache = etree.Element("div", nsmap=NSMAP)
    assert len(endnotes) == 1, "Expected a single child in endnotes"
    assert endnotes[0].tag == "ol", "Expected a single ol"
    ol = endnotes[0]
    cache.append(ol)
    for li in ol:
        assert li.tag == "li", "Expected li in ol"
        assert len(li) == 1, "Expected a single child in li"
        assert li[0].tag == "p", "Expected a single p in li"
        endnotes.append(li)
        li.tag = "div"
        li.set(clark("epub:type"), "footnote")
        li_id = li.get("id")
        assert li_id is not None, "Expected li to have an id"
        assert re.match(r"^fn:\d+$", li_id), f"Unexpected li id: {li_id}"
        par = li[0]
        note_num = li_id.split(":")[-1]
        par.text = f"{note_num}. {par.text or ''}"
        backlinks = list(par.xpath(".//a[@role='doc-backlink']"))
        assert len(backlinks) == 1, "Expected a single backlink in footnote"
        backlinks[0].text = "↩ back"


def parse_chapters(input_html: Path) -> list[EtreeElement]:
    """Parse chapters from an html file and create an xhtml file for each chapter.

    :param input_html: The input html file.
    :param output_dir: The output directory to write the xhtml files to.

    Any H1 will be the start of a new chapter. Content before the first H1 will be
    ignored.
    """
    chapters: list[EtreeElement] = []
    endnotes: EtreeElement | None = None
    for elem in _parse_chapters(input_html):
        if elem.tag == "html":
            chapters.append(elem)
        elif elem.tag == "div" and elem.get("role") == "doc-endnotes":
            if endnotes is not None:
                msg = "Multiple endnote sections found."
                raise NotImplementedError(msg)
            endnotes = elem
        else:
            msg = f"Unexpected element: {etree.tostring(elem, encoding='unicode')}"
            raise ValueError(msg)

    if endnotes is None or not chapters:
        return chapters

    reformat_endnotes(endnotes)

    for chapter in chapters:
        refs = list(chapter.xpath(".//*[@role='doc-noteref']"))
        if not refs:
            continue
        chap_endnotes = copy.deepcopy(endnotes)
        for ref in refs:
            ref.set(clark("epub:type"), "noteref")
            # make the reference larger and easier to click
            ref.text = f"[{ref.text}]"
        ref_ids = [x.get("href", "").lstrip("#") for x in refs if x.get("href")]
        for aside in chap_endnotes:
            if aside.get("id") not in ref_ids:
                chap_endnotes.remove(aside)
        body = chapter.find("body")
        assert body is not None, "Chapter has no body element"
        if len(chap_endnotes):
            fn_head = etree.SubElement(body, "h3", attrib={"class": "footnote_header"})
            fn_head.text = "footnotes"
            body.append(chap_endnotes)

    return chapters
