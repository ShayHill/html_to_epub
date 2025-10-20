"""EPUB Namespace.

:author: Shay Hill
:created: 2025-10-12
"""

NSMAP: dict[str | None, str] = {
    "xml": "http://www.w3.org/XML/1998/namespace",
    "epub": "http://www.idpf.org/2007/ops",
    "daisy": "http://www.daisy.org/z3986/2005/ncx/",
    "opf": "http://www.idpf.org/2007/opf",
    "container": "urn:oasis:names:tc:opendocument:xmlns:container",
    "dc": "http://purl.org/dc/elements/1.1/",
    "xhtml": "http://www.w3.org/1999/xhtml",
}
NSMAP[None] = NSMAP["xhtml"]  # Default namespace


def clark(qname: str) -> str:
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
