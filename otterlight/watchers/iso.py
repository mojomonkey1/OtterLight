"""ISO/IEC standards: status only, never content.

ISO standards are copyrighted, so OtterLight never stores or quotes their text. From each
public catalog page we keep just the reference (e.g. "ISO/IEC 27001:2022"), the life-cycle
status and stage code (e.g. "Published", "60.60"), and the edition. A new edition, an
amendment, or a move to "under review" or "withdrawn" is what we alert on. Customers link
clauses to cloud checks with their own uploaded mapping.
"""

from __future__ import annotations

import re

from lxml import html  # nosec B410 - HTML only; no entities or DTDs are processed

from ..models import Item, NormalizedDoc
from .base import Getter, Raw, squash

REFERENCE = re.compile(r"ISO(?:/IEC)?\s+\d{4,5}(?:-\d+)?:\d{4}(?:/Amd\s*\d+:\d{4})?")
STAGE = re.compile(r"\[(\d{2}\.\d{2})\]")
EDITION = re.compile(r"Edition\s+(\d+)")
STATUSES = ("Withdrawn", "Under development", "Published")
# What ISO's stage codes mean, from the ISO harmonized stage code system.
STAGE_MEANING = {"60.60": "published", "90.92": "to be revised", "90.93": "confirmed",
                 "90.20": "under periodic review", "95.99": "withdrawn"}


class IsoWatcher:
    def __init__(self, framework: str, pages: list[str], **_: object):
        self.framework = framework
        self.pages = list(pages)

    def collect(self, get: Getter) -> list[Raw]:
        return [get(f"page-{i}.html", url) for i, url in enumerate(self.pages)]

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc:
        items: dict[str, Item] = {}
        for raw in raws:
            item = parse_page(raw)
            if item:
                items[item.id] = item
        return NormalizedDoc(
            framework=self.framework, version="", retrieved_at=retrieved_at,
            sources=[r.ref() for r in raws], items=items,
        )


def parse_page(raw: Raw) -> Item | None:
    tree = html.fromstring(raw.body)  # nosec B320 - HTML parser, no XML entity expansion
    for bad in tree.xpath("//script|//style"):
        bad.drop_tree()
    text = squash(tree.text_content())
    # The page heading names the standard; related standards appear lower on the page.
    heading = " ".join(squash(h.text_content()) for h in tree.xpath("//h1"))
    ref = REFERENCE.search(heading) or REFERENCE.search(text)
    if not ref:
        return None
    stage = STAGE.search(text)
    edition = EDITION.search(text)
    status = next((s for s in STATUSES if s in text), "unknown")
    params = {"status": status}
    if stage:
        params["stage"] = stage.group(1)
        params["stage_meaning"] = STAGE_MEANING.get(stage.group(1), "see ISO stage codes")
    if edition:
        params["edition"] = edition.group(1)
    return Item(
        id=squash(ref.group(0)),
        title="",   # titles are fine to show, but we keep the item minimal on purpose
        text="",    # never store ISO text
        params=params,
        status="withdrawn" if status == "Withdrawn" else "active",
        meta={"url": raw.url},
    )
