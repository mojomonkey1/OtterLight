"""HIPAA rulemaking in progress, from the Federal Register API.

eCFR shows the rule in force today. Proposed rules, final rules not yet effective, and
schedule changes show up here first. This source is a log: documents only get added, so
the snapshot is marked append_only and older documents dropping out of the search window
are never reported as "withdrawn".
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

from ..models import Item, NormalizedDoc
from .base import Getter, Raw, squash

API = "https://www.federalregister.gov/api/v1/documents.json"
FIELDS = ["document_number", "title", "type", "publication_date", "html_url", "abstract",
          "effective_on", "comments_close_on"]


class FederalRegisterWatcher:
    def __init__(self, framework: str, term: str, agency: str, **_: object):
        self.framework = framework
        self.term = term
        self.agency = agency

    def url(self) -> str:
        query = [
            ("conditions[term]", self.term),
            ("conditions[agencies][]", self.agency),
            ("conditions[type][]", "PRORULE"),
            ("conditions[type][]", "RULE"),
            ("order", "newest"),
            ("per_page", "50"),
        ] + [("fields[]", f) for f in FIELDS]
        return f"{API}?{urlencode(query)}"

    def collect(self, get: Getter) -> list[Raw]:
        return [get("documents.json", self.url())]

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc:
        data = json.loads(raws[0].body)
        items: dict[str, Item] = {}
        newest = ""
        for doc in data.get("results", []):
            number = str(doc.get("document_number", "")).strip()
            if not number:
                continue
            published = str(doc.get("publication_date", ""))
            newest = max(newest, published)
            params = {"type": str(doc.get("type", ""))}
            for key in ("effective_on", "comments_close_on"):
                if doc.get(key):
                    params[key] = str(doc[key])
            items[number] = Item(
                id=number,
                title=squash(str(doc.get("title", ""))),
                text=squash(str(doc.get("abstract") or "")),
                params=params,
                meta={"published": published, "url": str(doc.get("html_url", ""))},
            )
        return NormalizedDoc(
            framework=self.framework, version=f"newest {newest or 'none'}",
            retrieved_at=retrieved_at, sources=[raws[0].ref()], append_only=True, items=items,
        )
