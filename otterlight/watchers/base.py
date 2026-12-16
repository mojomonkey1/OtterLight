"""What every watcher looks like.

A watcher has two jobs:
  1. collect(): ask for the raw documents it needs, by name and URL.
  2. parse():   turn those raw bytes into a NormalizedDoc.

`collect` gets a `get(name, url)` function instead of a fetcher. In a live run that
function downloads through the allowlisted Fetcher. In a replay (tests, demos, offline
runs) it reads a saved file with the same name. The watcher can't tell the difference,
which is what makes the fixtures trustworthy.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from collections.abc import Callable
from typing import Protocol

from lxml import etree  # nosec B410 - only used through safe_xml() below

from ..models import NormalizedDoc, SourceRef


@dataclass
class Raw:
    name: str
    url: str
    body: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    def ref(self) -> SourceRef:
        return SourceRef(name=self.name, url=self.url, sha256=self.sha256)


Getter = Callable[[str, str], Raw]


class MissingDocument(Exception):
    """A replay folder doesn't have this document. Watchers decide if that's OK."""


class Watcher(Protocol):
    framework: str

    def collect(self, get: Getter) -> list[Raw]: ...

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc: ...


def safe_xml(body: bytes) -> etree._Element:
    """Parse XML without entities, DTDs or network access (no XXE, no billion laughs)."""
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False,
        remove_comments=True,
    )
    return etree.fromstring(body, parser=parser)  # nosec B320 - hardened parser above


def squash(text: str) -> str:
    """Collapse whitespace so reflowed text doesn't look like a change."""
    return " ".join(text.split())
