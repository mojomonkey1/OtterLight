"""HIPAA as it stands today, from the eCFR API (45 CFR Parts 160 and 164).

The eCFR "titles" endpoint tells us the latest issue date for Title 45. We then pull the
section-level XML for each HIPAA part on that date. In eCFR XML each section is a
<DIV8 TYPE="SECTION" N="164.308"> element with a <HEAD> and paragraphs.
"""

from __future__ import annotations

import json

from ..models import Item, NormalizedDoc
from .base import Getter, Raw, safe_xml, squash

API = "https://www.ecfr.gov/api/versioner/v1"


class EcfrWatcher:
    def __init__(self, framework: str, title: int = 45, parts: list[int] | None = None, **_: object):
        self.framework = framework
        self.title = int(title)
        self.parts = [int(p) for p in (parts or [160, 164])]

    def collect(self, get: Getter) -> list[Raw]:
        titles = get("titles.json", f"{API}/titles.json")
        date = self._issue_date(titles)
        raws = [titles]
        for part in self.parts:
            url = f"{API}/full/{date}/title-{self.title}.xml?part={part}"
            raws.append(get(f"part-{part}.xml", url))
        return raws

    def _issue_date(self, titles: Raw) -> str:
        for t in json.loads(titles.body).get("titles", []):
            if int(t.get("number", -1)) == self.title:
                date = str(t.get("latest_issue_date") or t.get("up_to_date_as_of") or "")
                # The date goes into a URL path, so accept only YYYY-MM-DD.
                if len(date) == 10 and date[4] == "-" and date[7] == "-" and \
                        date.replace("-", "").isdigit():
                    return date
        raise ValueError(f"eCFR titles endpoint has no usable date for title {self.title}")

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc:
        titles = next(r for r in raws if r.name == "titles.json")
        version = f"title {self.title} issue {self._issue_date(titles)}"
        items: dict[str, Item] = {}
        for raw in raws:
            if not raw.name.endswith(".xml"):
                continue
            root = safe_xml(raw.body)
            for section in root.iter("DIV8"):
                if section.get("TYPE") != "SECTION" or not section.get("N"):
                    continue
                head = section.find("HEAD")
                title = squash("".join(head.itertext())) if head is not None else ""
                body = " ".join(
                    "".join(child.itertext()) for child in section if child.tag != "HEAD"
                )
                sid = section.get("N")
                items[sid] = Item(
                    id=sid, title=title, text=squash(body),
                    status="withdrawn" if "[Reserved]" in title else "active",
                    meta={"part": raw.name.removeprefix("part-").removesuffix(".xml")},
                )
        return NormalizedDoc(
            framework=self.framework, version=version, retrieved_at=retrieved_at,
            sources=[r.ref() for r in raws], items=items,
        )
