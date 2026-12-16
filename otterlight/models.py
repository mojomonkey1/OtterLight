"""The shapes every part of OtterLight agrees on.

A watcher turns a framework source into a NormalizedDoc. The differ compares two
NormalizedDocs and produces ChangeRecords. Nothing downstream ever sees raw source text
that hasn't gone through one of these models.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class Item(BaseModel):
    """One trackable thing in a framework: a control, a rule, a regulation section, a standard."""

    model_config = ConfigDict(frozen=True)

    id: str                                   # stable ID, e.g. "SI-2(7)", "FRC-CSO-FCP", "164.308"
    title: str = ""
    text: str = ""                            # normative text we may store (never ISO text)
    params: dict[str, str] = Field(default_factory=dict)  # parameters, classes, audience
    status: str = "active"                    # "active" or "withdrawn"
    meta: dict[str, str] = Field(default_factory=dict)    # anything else worth showing


class SourceRef(BaseModel):
    """Where a snapshot came from, so every alert can point at the exact bytes."""

    name: str
    url: str
    sha256: str


class NormalizedDoc(BaseModel):
    """A framework at one point in time."""

    framework: str                            # e.g. "nist-800-53-r5"
    version: str = ""                         # the publisher's version string, if any
    retrieved_at: str                         # ISO 8601 UTC
    sources: list[SourceRef] = Field(default_factory=list)
    # A log-style source (like the Federal Register) only ever adds entries. Items that
    # fall out of its search window are not "withdrawn", so the differ ignores removals.
    append_only: bool = False
    items: dict[str, Item] = Field(default_factory=dict)


class ChangeType(str, Enum):
    ADDED = "added"
    MODIFIED = "modified"
    PARAMETER_CHANGED = "parameter_changed"
    WITHDRAWN = "withdrawn"
    RENAMED = "renamed"
    STATUS_CHANGED = "status_changed"
    VERSION_CHANGED = "version_changed"


class ChangeRecord(BaseModel):
    """One deterministic fact about what changed. Claude explains these later; it never makes them."""

    framework: str
    item_id: str
    change_type: ChangeType
    summary: str
    before: Item | None = None
    after: Item | None = None
    old_version: str = ""
    new_version: str = ""
    sources: list[SourceRef] = Field(default_factory=list)
