"""Convert and html document to epub.

:author: Shay Hill
:created: 2025-10-10
"""

import zipfile
import re
import uuid
import random
from typing import TypeAlias
import shutil
import string
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree
from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

import os, sys, inspect
from html_to_epub.parse_chapters import parse_chapters
from html_to_epub.metadata import load_metadata

NSMAP = {
    "xml": "http://www.w3.org/XML/1998/namespace",
    "epub": "http://www.idpf.org/2007/ops",
    "daisy": "http://www.daisy.org/z3986/2005/ncx/",
    "opf": "http://www.idpf.org/2007/opf",
    "container": "urn:oasis:names:tc:opendocument:xmlns:container",
    "dc": "http://purl.org/dc/elements/1.1/",
    "xhtml": "http://www.w3.org/1999/xhtml",
}


def _qname_to_clark(qname: str) -> str:
    """Convert a QName to Clark notation.

    :param qname: the QName to convert (e.g., "dc:title" or "title")
    :return: the Clark notation of the QName
        (e.g., "{http://purl.org/dc/elements/1.1/}title" or "title")
    """
    if ":" in qname:
        prefix, local = qname.split(":", 1)
        uri = NSMAP.get(prefix.lower())
        if uri is None:
            msg = f"Unknown namespace prefix: '{prefix}'"
            raise ValueError(msg)
        return f"{{{uri}}}{local}"
    return qname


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


def get_timestamp() -> str:
    """Get the current date in ISO 8601 format in UTC timezone."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def seeded_uuid_generator(seed: float) -> Iterator[str]:
    """Generate a sequence of UUIDs based on a seed value."""
    local_seed = random.Random(seed)
    while True:
        rand_uuid = uuid.UUID(int=local_seed.getrandbits(128))
        yield str(rand_uuid)


Metadatum: TypeAlias = tuple[str | None, dict[str, str] | None]
Metadata: TypeAlias = dict[str, list[Metadatum]]


def stubize(text: str) -> str:
    """Sanitize a string (book title) to use as a directory name."""
    text = text.replace(" ", "_")
    text = re.sub(r"\W", "", text)
    text = text.lower()
    if text and text[0].isdigit():
        text = "_" + text
    return text


class EpubBook:
    """An in-memory representation of an epub book."""

    def __init__(
        self, title: str, author: str, lang: str = "en", identifier: str | None = None
    ) -> None:
        """Itialize an EpubBook object."""
        md = load_metadata()
        if identifier is None:
            identifier = str(uuid.uuid5(uuid.NAMESPACE_DNS, str(md)))

        self.metadata: Metadata = {}
        self.add_author(author, role="author", uid="creator")
        self.add_metadata("dc:title", title)
        self.set_metadata("dc:identifier", identifier, id_="id")
        # inferred metadata
        self.add_metadata("meta", md.created, property="dcterms:created")
        self.add_metadata("meta", md.modified, property="dcterms:modified")
        generator = f"{md.project} {md.version}"
        self.add_metadata("meta", None, name_="generator", content=generator)

        self.manifest: list[tuple[dict[str, str], bytes | EtreeElement | Path]] = []

    def add_item(
        self,
        href: str,
        id_: str,
        media_type: str,
        content: bytes | EtreeElement | Path,
        **attrib: str,
    ) -> None:
        """Add an item to the manifest and write the content to disk."""
        item = {"href": href, "id": id_, "media-type": media_type, **attrib}
        self.manifest.append((item, content))

    def iter_chapters(self) -> Iterator[tuple[dict[str, str], bytes | EtreeElement | Path]]:
        """Iterate over the chapters in this book."""
        for item in self.manifest:
            if item[0]["id"].startswith("chapter"):
                yield item

    def count_chapters(self) -> int:
        """Count the number of chapters in this book."""
        return sum(1 for _ in self.iter_chapters())

    def add_chapter(self, content: EtreeElement) -> None:
        """Add a chapter to this book."""
        num = self.count_chapters() + 1
        id_ = f"chapter{num:02d}"
        href = f"{id_}.xhtml"
        self.add_item(href, id_, "application/xhtml+xml", content)

    def add_image(self, content: Path) -> None:
        """Add an image to this book."""
        if not content.exists():
            msg = f"The image file does not exist: '{content}'"
            raise FileNotFoundError(msg)
        id_ = content.stem
        href = f"images/{content.name}"
        media_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".gif": "image/gif",
            ".svg": "image/svg+xml",
        }.get(content.suffix.lower(), None)
        if media_type is None:
            msg = f"Unsupported image type: '{content.suffix}'"
            raise NotImplementedError(msg)
        self.add_item(href, id_, media_type, content)

    def _lookup_metadata(
        self, qname: str
    ) -> list[tuple[str | None, dict[str, str] | None]]:
        """Lookup self.metadata[namespace][name], creating any missing vals."""
        return self.metadata.setdefault(qname, [])

    def add_metadata(self, qname: str, value: str | None, **attrib: str) -> None:
        """Append a value to self.metadata[namespace][name]."""
        attrib = {k.rstrip("_"): v for k, v in attrib.items()}
        self.metadata.setdefault(qname, []).append((value, attrib))

    def set_metadata(self, qname: str, value: str | None, **attrib: str) -> None:
        """Set the value of self.metadata[namespace][name][:]."""
        attrib = {k.rstrip("_"): v for k, v in attrib.items()}
        self.metadata.setdefault(qname, [])[:] = [(value, attrib)]

    def get_metadata(self, qname: str) -> list[Metadatum]:
        """Get the value of self.metadata[namespace][name]."""
        return self.metadata.get(qname, [])

    def add_author(
        self,
        author: str,
        file_as: str | None = None,
        role: str | None = None,
        uid: str = "creator",
    ) -> None:
        """Add author for this document.

        <dc:creator **attrib>author</dc:creator>
        <meta **attrib>value</meta>
        """
        self.add_metadata("dc:creator", author, id_=uid)
        if file_as:
            attrib = {
                "refines": "#" + uid,
                "property": "file-as",
                "scheme": "marc:relators",
            }
            self.add_metadata("meta", file_as, **attrib)
        if role:
            attrib = {
                "refines": "#" + uid,
                "property": "role",
                "scheme": "marc:relators",
            }
            self.add_metadata("meta", role, **attrib)

    @property
    def identifier(self) -> str | None:
        """Get unique id for this epub."""
        ids = self.get_metadata("dc:identifier")
        if ids:
            return ids[0][0]
        return None

    @identifier.setter
    def identifier(self, uid: str) -> None:
        """Set unique id for this epub.

        :param uid: a unique identifier for this book
        """
        self.set_metadata("dc:identifier", uid, id_="id")

    @property
    def title(self) -> str | None:
        """Get title."""
        titles = self.get_metadata("dc:title")
        if titles:
            return titles[0][0]
        return None

    @title.setter
    def title(self, title: str) -> None:
        """Set title."""
        self.add_metadata("dc:title", title)

    @property
    def language(self) -> str | None:
        """Get language."""
        langs = self.get_metadata("dc:language")
        if langs:
            return langs[0][0]
        return None

    @language.setter
    def language(self, lang: str) -> None:
        """Set language."""
        self.set_metadata("dc:language", lang)


class EpubWriter:
    """Write an EpubBook object to disk."""

    def __init__(self, book: EpubBook, path: Path) -> None:
        """Write an epub file from an EpubBook object."""
        self.book = book
        self.path = path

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
            tag = _qname_to_clark(qname)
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
        for chapter, _ in self.book.iter_chapters():
            _ = etree.SubElement(spine, "itemref", attrib={"idref": chapter["id"]})
        return spine

    def _pack_manifest(self) -> None:
        """Write or copy all manifest items to disk."""
        for attrib, content in self.book.manifest:
            path = self.path / "OEBPS" / attrib["href"]
            match content:
                case bytes():
                    _ = path.write_bytes(content)
                case EtreeElement():
                    _write_elem(content, path)
                case Path():
                    path.parent.mkdir(exist_ok=True, parents=True)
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
            body, "nav", attrib={f"{{{NSMAP['epub']}}}type": "toc", "id": "toc"}
        )
        h1 = etree.SubElement(nav, "h1")
        h1.text = "Table of Contents"
        ol = etree.SubElement(nav, "ol")
        for chapter, _ in self.book.iter_chapters():
            li = etree.SubElement(ol, "li")
            a = etree.SubElement(li, "a", attrib={"href": chapter["href"]})
            a.text = chapter["id"]
        return root

    def write(self) -> None:
        """Write the epub file."""
        if self.path.exists():
            shutil.rmtree(self.path)
        self.path.mkdir(parents=True)
        self._pack_manifest()
        self._write_mimetype()
        self._write_package_opf()
        self._write_container_xml()

        archive = self.path.with_suffix('.epub')
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for item in self.path.rglob('*'):
                archive_name = item.relative_to(self.path)
                zipf.write(item, arcname=archive_name)

    # def write(self) -> bytes:
    #     """Write the epub file."""


book = EpubBook("Make Rules Without Making Enemies", "Shay Hill")

html = Path.home() / "GitHub/Python/make_rules/output/generated_html/make_rules.html"
for chapter in parse_chapters(html):
    book.add_chapter(chapter)

svgs = Path.home() / "GitHub/Python/make_rules/input/markdown/images"
for svg in svgs.glob("*.svg"):
    book.add_image(svg)

writer = EpubWriter(book, Path("./temp_mybook"))
nav = writer.new_nav_xhtml()
book.add_item("nav.xhtml", "nav", "application/xhtml+xml", nav, properties="nav")

writer.write()
