"""Store parameters and gather metadata for an EPUB book.

The EpubBook class holds most of the information that will end up in the
`package.opf` file. This is the file the EPUB reader uses to find all the resources
in the book. The rest of the code in this project uses an EpubBook instance in the
same way: to find and handle the resources in the book.

:author: Shay Hill
:created: 2025-10-17
"""

import dataclasses
import re
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import TypeAlias

from lxml.etree import _Element as EtreeElement  # pyright: ignore[reportPrivateUsage]

from html_to_epub.metadata import load_metadata

Metadatum: TypeAlias = tuple[str | None, dict[str, str] | None]
Metadata: TypeAlias = dict[str, list[Metadatum]]

# The manifest is a list of tuples of <item> properties and 'content'.
# [({"href": "...", "id": "...", "media-type": "...", **attrib}, content), ...]
ManifestContent: TypeAlias = bytes | EtreeElement | Path
Manifest: TypeAlias = list[tuple[dict[str, str], ManifestContent]]


def _snake_to_kebab(name: str) -> str:
    """Convert snake_case to kebab-case. Drop trailing underscores."""
    return name.rstrip("_").replace("_", "-")


def _snake_to_kebab_keys(attrib: dict[str, str]) -> dict[str, str]:
    """Convert all keys in attrib from snake_case to kebab-case."""
    return {_snake_to_kebab(k): v for k, v in attrib.items()}


# Map content path suffixes to opf-file media-type and subdirectory for project
# files. For instance, a jpg image will end up in `project/OEBPS/images/`.
_SUFFIX_2_MEDIA_TYPE_AND_SUBDIR = {
    # images
    ".jpg": ("image/jpeg", "images"),
    ".jpeg": ("image/jpeg", "images"),
    ".png": ("image/png", "images"),
    ".gif": ("image/gif", "images"),
    ".svg": ("image/svg+xml", "images"),
    # fonts
    ".otf": ("application/vnd.ms-opentype", "fonts"),
    ".ttf": ("application/font-sfnt", "fonts"),
    ".woff": ("application/font-woff", "fonts"),
    ".woff2": ("application/font-woff2", "fonts"),
    # stylesheets
    ".css": ("text/css", "styles"),
}


def _get_media_type_and_subdir(path: Path) -> tuple[str, str]:
    try:
        return _SUFFIX_2_MEDIA_TYPE_AND_SUBDIR[path.suffix.lower()]
    except KeyError as e:
        msg = f"Unsupported image type: '{path.suffix}'"
        raise NotImplementedError(msg) from e


def add_metadata(
    metadata: Metadata, qname: str, value: str | None, **attrib: str
) -> None:
    """Append a value to metadata[namespace][name].

    :param metadata: the metadata dictionary
    :param qname: the qualified name of the metadata element
    :param value: the value of the metadata element
    :param attrib: attributes for the metadata element
    """
    attrib = {k.rstrip("_"): v for k, v in attrib.items()}
    metadata.setdefault(qname, []).append((value, attrib))


def set_metadata(
    metadata: Metadata, qname: str, value: str | None, **attrib: str
) -> None:
    """Set the value of metadata[namespace][name][:].

    :param metadata: the metadata dictionary
    :param qname: the qualified name of the metadata element
    :param value: the value of the metadata element
    """
    attrib = {k.rstrip("_"): v for k, v in attrib.items()}
    metadata.setdefault(qname, [])[:] = [(value, attrib)]


@dataclasses.dataclass
class EpubBook:
    """Parameters for generating an EPUB book.

    :param title: title of the book
    :param author: author of the book
    :param cover_image_stem: stem of the cover image file
    :param sources: paths to files to include in the book
    :param cover_width: width of the cover image
    :param image_width: width of the images in the book
    """

    title: str
    author: str
    cover: str
    sources: list[Path]
    cover_width: int
    image_width: int
    identifier: str | None = None
    _metadata: Metadata | None = None
    _manifest: Manifest | None = None

    @property
    def metadata(self) -> Metadata:
        """Get the metadata for this book."""
        if self._metadata:
            return self._metadata
        md = load_metadata()
        metadata: Metadata = {}

        # user-provided metadata
        add_metadata(metadata, "dc:title", self.title)
        add_metadata(metadata, "dc:creator", self.author, id_="creator")
        identifier = (
            self.identifier
            if self.identifier
            else str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{self.title}-{md}"))
        )
        set_metadata(metadata, "dc:identifier", identifier, id_="id")

        # hardcoded metadata
        set_metadata(metadata, "dc:language", "en")

        # inferred metadata
        add_metadata(metadata, "meta", md.created, property="dcterms:created")
        add_metadata(metadata, "meta", md.modified, property="dcterms:modified")
        generator = f"{md.project} {md.version}"
        add_metadata(metadata, "meta", None, name_="generator", content=generator)

        # requires non-data metadata
        add_metadata(metadata, "meta", None, name_="cover", content="cover-image")

        self._metadata = metadata
        return self._metadata

    def add_metadata(self, qname: str, value: str | None, **attrib: str) -> None:
        """Append a value to self.metadata[namespace][name]."""
        add_metadata(self.metadata, qname, value, **attrib)

    def set_metadata(self, qname: str, value: str | None, **attrib: str) -> None:
        """Set the value of self.metadata[namespace][name][:]."""
        set_metadata(self.metadata, qname, value, **attrib)

    def get_metadata(self, qname: str) -> list[Metadatum]:
        """Get the value of self.metadata[namespace][name]."""
        return self.metadata.get(qname, [])

    @property
    def manifest(self) -> Manifest:
        """Store references to all project files (except mimetype and package.opf).

        Add a file to the project by creating a manifest item and providing content.

        Each manifest item is a tuple of a dictionary of item properties and content.
        Content can be:

        - a Path to a file (to be copied to project)
        - bytes (to be written to the project fs)
        - an EtreeElement (to be serialized and written to the project fs)
        """
        if self._manifest is None:
            self._manifest = []
        return self._manifest

    def add_item(
        self,
        content: ManifestContent,
        href: str,
        id_: str,
        media_type: str,
        **attrib: str,
    ) -> None:
        """Add an item to the manifest and write the content to disk.

        :param content: the content of the item
        :param href: the href of the item
        :param id_: the id of the item
        :param media_type: the media-type of the item
        :param attrib: additional attributes for the item, only 'properties' is used
            in this project. I don't know if there are others.
        """
        item = {"href": href, "id": id_, "media-type": media_type}
        item.update(_snake_to_kebab_keys(attrib))
        self.manifest.append((item, content))

    def iter_numbered_chapters(self) -> Iterator[tuple[dict[str, str], EtreeElement]]:
        """Iterate over the numbered chapters in this book.

        :raises TypeError: if a chapter's content is not an EtreeElement.
        """
        for attrib, content in self.manifest:
            if not attrib["id"].startswith("chapter"):
                continue
            if isinstance(content, EtreeElement):
                yield attrib, content
                continue
            msg = f"Manifest item '{attrib['id']}' is not an EtreeElement."
            raise TypeError(msg)

    def add_chapter(
        self, content: EtreeElement, chapter_name: str | None = None
    ) -> None:
        """Add a chapter to this book."""
        if chapter_name is None:
            num = sum(1 for _ in self.iter_numbered_chapters()) + 1
            id_ = f"chapter{num:02d}"
        else:
            id_ = chapter_name
        href = f"{id_}.xhtml"
        self.add_item(content, href, id_, "application/xhtml+xml")

    def add_path(self, path: Path, **attrib: str) -> None:
        """Copy any supported file type to this book."""
        media_type, subdir = _get_media_type_and_subdir(path)
        id_ = re.sub(r"\W+", "_", path.stem)
        href = f"{subdir}/{path.name}"
        self.add_item(path, href, id_, media_type, **attrib)
