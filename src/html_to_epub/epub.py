"""Convert and html document to epub.

:author: Shay Hill
:created: 2025-10-10
"""

import re
import shutil
import uuid
import zipfile
from html_to_epub.convert_images import pt_to_em
from collections.abc import Iterator
from pathlib import Path
from typing import TypeAlias
from html_to_epub.paths import HTML, COVER_IMAGE, CSS, IMAGES, FONTS, PROJECT_ROOT

from lxml import etree
from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

from html_to_epub.epub_namespace import NSMAP, clark
from html_to_epub.metadata import load_metadata
from html_to_epub.parse_chapters import parse_chapters
import dataclasses

from html_to_epub.type_epub_book import EpubBook 


def _write_elem(elem: EtreeElement, path: Path) -> None:
    """Write an XML element to a file.

    :param elem: the XML element to write
    :param path: the path to write the XML element to
    """
    path.parent.mkdir(exist_ok=True, parents=True)
    as_str = etree.tostring(
        elem, encoding="utf-8", xml_declaration=True, pretty_print=True
    )
    _ = path.write_bytes(as_str)


Metadatum: TypeAlias = tuple[str | None, dict[str, str] | None]
Metadata: TypeAlias = dict[str, list[Metadatum]]


class EpubWriter:
    """Write an EpubBook object to disk."""

    def __init__(self, book: EpubBook, path: Path, cover_image: str) -> None:
        """Write an epub file from an EpubBook object."""
        self.book = book
        self.path = path
        self.cover_image = cover_image

    def _write_mimetype(self) -> None:
        path = self.path / "mimetype"
        path.parent.mkdir(exist_ok=True, parents=True)
        _ = path.write_text("application/epub+zip", encoding="utf-8")

    def _get_opf_metadata(self) -> EtreeElement:
        """Get the metadata element for package.opf."""
        metadata = etree.Element(
            "metadata", nsmap={"dc": NSMAP["dc"], "opf": NSMAP["opf"]}
        )
        for qname, metas in self.book.metadata.items():
            tag = clark(qname)
            for text, attrib in metas:
                elem = etree.SubElement(metadata, tag, attrib=attrib or {})
                elem.text = text
        return metadata

    def _get_opf_manifest(self) -> EtreeElement:
        """Get the manifest element for package.opf."""
        manifest = etree.Element("manifest")
        for item, _ in self.book.manifest:
            _ = etree.SubElement(manifest, "item", attrib=item)
        return manifest

    def _get_opf_spine(self) -> EtreeElement:
        """Get the spine element for package.opf."""
        spine = etree.Element("spine")
        _ = etree.SubElement(
            spine, "itemref", attrib={"idref": "cover", "linear": "no"}
        )
        _ = etree.SubElement(spine, "itemref", attrib={"idref": "titlepage"})
        _ = etree.SubElement(spine, "itemref", attrib={"idref": "copyright"})
        _ = etree.SubElement(spine, "itemref", attrib={"idref": "dedication"})
        _ = etree.SubElement(spine, "itemref", attrib={"idref": "nav", "linear": "no"})
        for chapter, _ in self.book.iter_numbered_chapters():
            _ = etree.SubElement(spine, "itemref", attrib={"idref": chapter["id"]})
        return spine

    @property
    def _converted_svgs_cache(self) -> Path:
        cache = self.path.parent / f".{self.path.stem}_converted_svgs_cache"
        cache.mkdir(exist_ok=True, parents=True)
        return cache

    def convert_svg_to_png(self, attrib: dict[str, str], path: Path) -> Path:
        """Convert SVG images to PNG format for epub sanity."""
        if path.suffix != ".svg":
            return path
        attrib['href'] = Path(attrib['href']).with_suffix('.png').as_posix()
        attrib['media-type'] = 'image/png'
        cached = (self._converted_svgs_cache / path.name).with_suffix(".png")
        if cached.exists():
            return cached
        return pt_to_em(self.book, path.with_suffix(".svg"), cached)

    def _load_manifest_items(self) -> None:
        """Write or copy all manifest items to disk."""
        for attrib, content in self.book.manifest:
            if isinstance(content, Path) and self.path in content.parents:
                # will be written into the epub by EpubWriter
                continue
            path = self.path / "OEBPS" / attrib["href"]
            match content:
                case bytes():
                    _ = path.write_bytes(content)
                case EtreeElement():
                    _write_elem(content, path)
                case Path():
                    path.parent.mkdir(exist_ok=True, parents=True)
                    content = self.convert_svg_to_png(attrib, content)
                    path = self.path / "OEBPS" / attrib["href"]
                    _ = shutil.copy2(content, path)
                case _:
                    msg = f"Unsupported content type: {type(content)}"
                    raise ValueError(msg)

    def _write_package_opf(self) -> None:
        path = self.path / "OEBPS" / "package.opf"
        root = etree.Element(
            "package",
            attrib={
                "xmlns": NSMAP["opf"],
                "unique-identifier": "id",
                "version": "3.0",
                "prefix": "rendition: http://www.idpf.org/vocab/rendition/#",
            },
        )
        metadata = self._get_opf_metadata()
        root.append(metadata)
        manifest = self._get_opf_manifest()
        root.append(manifest)
        spine = self._get_opf_spine()
        root.append(spine)
        _write_elem(root, path)

    def _write_container_xml(self) -> None:
        path = self.path / "META-INF" / "container.xml"
        attrib = {"version": "1.0", "xmlns": NSMAP["container"]}
        root = etree.Element("container", attrib)
        attrib = {
            "full-path": "OEBPS/package.opf",
            "media-type": "application/oebps-package+xml",
        }
        rootfiles = etree.SubElement(root, "rootfiles")
        _ = etree.SubElement(rootfiles, "rootfile", attrib)
        _write_elem(root, path)

    def _write_cover_xhtml(self, cover_image: str) -> None:
        """Write the cover xhtml file."""
        root = etree.Element(
            "html", nsmap={None: NSMAP["xhtml"], "epub": NSMAP["epub"]}
        )
        head = etree.SubElement(root, "head")
        title = etree.SubElement(head, "title")
        title.text = "Cover"
        body = etree.SubElement(root, "body")
        div = etree.SubElement(body, "div", attrib={clark("epub:type"): "cover"})
        _ = etree.SubElement(
            div,
            "img",
            attrib={
                "src": f"images/{cover_image}",
                "alt": f"Cover image for {self.book.get_metadata('dc:title')[0][0]}",
                # 'id': 'cover-image'
            },
        )
        _write_elem(root, self.path / "OEBPS" / "cover.xhtml")

    def new_nav_xhtml(self) -> EtreeElement:
        """Write the navigation xhtml file."""
        root = etree.Element(
            "html", nsmap={None: NSMAP["xhtml"], "epub": NSMAP["epub"]}
        )
        head = etree.SubElement(root, "head")
        title = etree.SubElement(head, "title")
        title.text = "Table of Contents"
        body = etree.SubElement(root, "body")
        nav = etree.SubElement(
            body, "nav", attrib={clark("epub:type"): "toc", "id": "toc"}
        )
        h1 = etree.SubElement(nav, "h1")
        h1.text = "Table of Contents"
        ol = etree.SubElement(nav, "ol")

        for chapter, elem in self.book.iter_numbered_chapters():
            assert isinstance(elem, EtreeElement), "expected EtreeElement"
            li = etree.SubElement(ol, "li", attrib={"class": "toc-level-1"})
            a = etree.SubElement(li, "a", attrib={"href": chapter["href"]})
            a.text = elem[0][0].text  # head . title . text

            h2s = elem.findall(".//h2")
            if not h2s:
                continue
            sub_ol = etree.SubElement(li, "ol")
            for h2 in h2s:
                li = etree.SubElement(sub_ol, "li", attrib={"class": "toc-level-2"})
                href = f'{chapter["href"]}#{h2.get("id", "")}'
                a = etree.SubElement(li, "a", attrib={"href": href})
                a.text = h2.text
        return root

    def write(self) -> None:
        """Write the epub file."""
        if self.path.exists():
            shutil.rmtree(self.path)
        self.path.mkdir(parents=True)
        self._write_cover_xhtml(self.cover_image)
        self._load_manifest_items()
        self._write_mimetype()
        self._write_package_opf()
        self._write_container_xml()

        archive = self.path.with_suffix(".epub")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipf:
            # mimetype must be the first file and must not be compressed
            mimetype = self.path / "mimetype"
            zipf.write(mimetype, arcname="mimetype", compress_type=zipfile.ZIP_STORED)
            for item in self.path.rglob("*"):
                if item == mimetype or item.is_dir():
                    continue
                archive_name = item.relative_to(self.path)
                zipf.write(item, arcname=archive_name)


# ===================================================================================
#   Put together the Make Rules book
# ===================================================================================


book = EpubBook(
    "Make Rules Without Making Enemies",
    "Shay Hill",
    COVER_IMAGE.stem,
    [IMAGES, CSS, FONTS],
    1400,
    1200,
)

def add_images(book: EpubBook) -> None:
    """Add images to the book."""
    for img in IMAGES.iterdir():
        path = img.with_suffix(".png") if img.suffix == ".svg" else img
        if img.stem == book.cover:
            book.add_path(img, properties="cover-image")
        else:
            book.add_path(img)


add_images(book)

# HTML

for i, chapter in enumerate(parse_chapters(HTML)):
    if i == 0:
        # An extra title page that appears in printed books, but not ebooks.
        continue
    if i == 1:
        book.add_chapter(chapter, "titlepage")
    elif i == 2:
        book.add_chapter(chapter, "copyright")
    elif i == 3:
        book.add_chapter(chapter, "dedication")
    else:
        book.add_chapter(chapter)

# CSS

book.add_item(CSS, "styles/main.css", "style", "text/css")

# Fonts

for font in FONTS.glob("*"):
    book.add_path(font)


writer = EpubWriter(book, Path("./make_rules"), COVER_IMAGE.name)
nav = writer.new_nav_xhtml()
book.add_item(nav, "nav.xhtml", "nav", "application/xhtml+xml", properties="nav")
book.add_item(
    Path("./make_rules/OEBPS/cover.xhtml"),
    "cover.xhtml",
    "cover",
    "application/xhtml+xml",
)

writer.write()
