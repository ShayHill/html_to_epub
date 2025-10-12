"""Convert and html document to epub.

:author: Shay Hill
:created: 2025-10-10
"""

import random
import shutil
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
    "XML": "http://www.w3.org/XML/1998/namespace",
    "EPUB": "http://www.idpf.org/2007/ops",
    "DAISY": "http://www.daisy.org/z3986/2005/ncx/",
    "OPF": "http://www.idpf.org/2007/opf",
    "CONTAINER": "urn:oasis:names:tc:opendocument:xmlns:container",
    "DC": "http://purl.org/dc/elements/1.1/",
    "XHTML": "http://www.w3.org/1999/xhtml",
}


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


class EpubBook:
    """An in-memory representation of an epub book."""

    def __init__(self, seed: int, path: Path) -> None:
        """Itialize an EpubBook object."""
        self.metadata: dict[
            str | None, dict[str, list[tuple[str | None, dict[str, str] | None]]]
        ] = {}
        uuid_gen = seeded_uuid_generator(seed)
        self.path = path
        self.identifier = next(uuid_gen)
        self.uuids = {
            "opf": next(uuid_gen),
            "ncx": next(uuid_gen),
        }
        md = load_metadata()
        self.add_metadata(None, "meta", md.created, {"property": "dcterms:created"})
        self.add_metadata(None, "meta", md.modified, {"property": "dcterms:modified"})
        generator = f"{md.project} {md.version}"
        self.add_metadata(
            None, "meta", None, {"name": "generator", "content": generator}
        )
        self.manifest: list[dict[str, str]] = []
        self.toc: list[str] = []  # list of (title, href)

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
        self.manifest.append(item)
        path = self.path / "OEBPS" / item["href"]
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

    def iter_chapters(self) -> Iterator[dict[str, str]]:
        """Iterate over the chapters in this book."""
        for item in self.manifest:
            if item["id"].startswith("chapter"):
                yield item

    def count_chapters(self) -> int:
        """Count the number of chapters in this book."""
        return sum(1 for _ in self.iter_chapters())

    def add_chapter(self, content: EtreeElement) -> None:
        """Add a chapter to this book."""
        num = self.count_chapters() + 1
        id_ = f"chapter{num:02d}"
        href = f"{id_}.xhtml"
        self.toc.append(href)
        self.add_item(href, id_, "application/xhtml+xml", content)

    def add_image(self, content: Path) -> None:
        """Add an image to this book."""
        if not content.exists():
            msg = f"The image file does not exist: '{content}'"
            raise FileNotFoundError(msg)
        # gc<item id="img1" href="images/image1.svg" media-type="image/svg+xml"/>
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
        self, namespace: str | None, name: str
    ) -> list[tuple[str | None, dict[str, str] | None]]:
        """Lookup self.metadata[namespace][name], creating any missing vals."""
        if isinstance(namespace, str):
            namespace = NSMAP.get(namespace, namespace)
        metadata_namespace = self.metadata.setdefault(namespace, {})
        return metadata_namespace.setdefault(name, [])

    def add_metadata(
        self,
        namespace: str | None,
        name: str,
        value: str | None,
        attrib: dict[str, str] | None = None,
    ) -> None:
        """Append a value to self.metadata[namespace][name]."""
        self._lookup_metadata(namespace, name).append((value, attrib))

    def set_metadata(
        self,
        namespace: str | None,
        name: str,
        value: str | None,
        attrib: dict[str, str] | None = None,
    ) -> None:
        """Set the value of self.metadata[namespace][name][:]."""
        self._lookup_metadata(namespace, name)[:] = [(value, attrib)]

    def get_metadata(
        self, namespace: str | None, name: str
    ) -> list[tuple[str | None, dict[str, str] | None]]:
        """Get the value of self.metadata[namespace][name]."""
        if isinstance(namespace, str):
            namespace = NSMAP.get(namespace, namespace)
        return self.metadata.get(namespace, {}).get(name, [])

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
        self.add_metadata("DC", "creator", author, {"id": uid})
        if file_as:
            attrib = {
                "refines": "#" + uid,
                "property": "file-as",
                "scheme": "marc:relators",
            }
            self.add_metadata(None, "meta", file_as, attrib)
        if role:
            attrib = {
                "refines": "#" + uid,
                "property": "role",
                "scheme": "marc:relators",
            }
            self.add_metadata(None, "meta", role, attrib)

    @property
    def identifier(self) -> str | None:
        """Get unique id for this epub."""
        ids = self.get_metadata("DC", "identifier")
        if ids:
            return ids[0][0]
        return None

    @identifier.setter
    def identifier(self, uid: str) -> None:
        """Set unique id for this epub.

        :param uid: a unique identifier for this book
        """
        self.set_metadata("DC", "identifier", uid, {"id": "id"})

    @property
    def title(self) -> str | None:
        """Get title."""
        titles = self.get_metadata("DC", "title")
        if titles:
            return titles[0][0]
        return None

    @title.setter
    def title(self, title: str) -> None:
        """Set title."""
        self.add_metadata("DC", "title", title)

    @property
    def language(self) -> str | None:
        """Get language."""
        langs = self.get_metadata("DC", "language")
        if langs:
            return langs[0][0]
        return None

    @language.setter
    def language(self, lang: str) -> None:
        """Set language."""
        self.set_metadata("DC", "language", lang)


class EpubWriter:
    """Write an EpubBook object to disk."""

    def __init__(self, book: EpubBook) -> None:
        """Write an epub file from an EpubBook object."""
        self.book = book

    def _write_mimetype(self) -> None:
        path = self.book.path / "mimetype"
        path.parent.mkdir(exist_ok=True, parents=True)
        _ = path.write_text("application/epub+zip", encoding="utf-8")

    def _get_opf_metadata(self) -> EtreeElement:
        """Get the metadata element for package.opf."""
        metadata = etree.Element(
            "metadata", nsmap={"dc": NSMAP["DC"], "opf": NSMAP["OPF"]}
        )

        for ns, names in self.book.metadata.items():
            for name, text_attrib in names.items():
                tag = f"{{{ns}}}{name}" if ns else name
                for text, attrib in text_attrib:
                    elem = etree.SubElement(metadata, tag, attrib=attrib or {})
                    elem.text = text
        return metadata

    def _get_opf_manifest(self) -> EtreeElement:
        """Get the manifest element for package.opf."""
        manifest = etree.Element("manifest")
        for item in self.book.manifest:
            _ = etree.SubElement(manifest, "item", attrib=item)
        return manifest

    def _get_opf_spine(self) -> EtreeElement:
        """Get the spine element for package.opf."""
        spine = etree.Element("spine")
        for chapter in self.book.iter_chapters():
            _ = etree.SubElement(spine, "itemref", attrib={"idref": chapter["id"]})

        return spine

    def _write_package_opf(self) -> None:
        path = self.book.path / "OEBPS" / "package.opf"
        root = etree.Element(
            "package",
            attrib={
                "xmlns": NSMAP["OPF"],
                "unique-identifier": self.book.uuids["opf"],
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
        path = self.book.path / "META-INF" / "container.xml"
        attrib = {"version": "1.0", "xmlns": NSMAP["CONTAINER"]}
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
            "html", nsmap={None: NSMAP["XHTML"], "epub": NSMAP["EPUB"]}
        )
        head = etree.SubElement(root, "head")
        title = etree.SubElement(head, "title")
        title.text = "Table of Contents"
        body = etree.SubElement(root, "body")
        nav = etree.SubElement(
            body, "nav", attrib={f"{{{NSMAP['EPUB']}}}type": "toc", "id": "toc"}
        )
        h1 = etree.SubElement(nav, "h1")
        h1.text = "Table of Contents"
        ol = etree.SubElement(nav, "ol")
        for chapter in self.book.iter_chapters():
            li = etree.SubElement(ol, "li")
            a = etree.SubElement(li, "a", attrib={"href": chapter["href"]})
            a.text = chapter["id"]
        return root

    def write(self) -> None:
        """Write the epub file."""
        self._write_mimetype()
        self._write_package_opf()
        self._write_container_xml()

    # def write(self) -> bytes:
    #     """Write the epub file."""


book = EpubBook(seed=42, path=Path("./temp_mybook"))
book.title = "Make Rules Without Making Enemies"
book.language = "en"
book.add_author("Shay Hill", role="author", uid="creator")
# book.add_author("bob", file_as="Robert", role="helper", uid="coauthor")

html = Path.home() / "GitHub/Python/make_rules/output/generated_html/make_rules.html"
for chapter in parse_chapters(html):
    book.add_chapter(chapter)

svgs = Path.home() / "GitHub/Python/make_rules/input/markdown/images"
for svg in svgs.glob("*.svg"):
    book.add_image(svg)

writer = EpubWriter(book)
nav = writer.new_nav_xhtml()
book.add_item("nav.xhtml", "nav", "application/xhtml+xml", nav, properties="nav")

writer.write()
