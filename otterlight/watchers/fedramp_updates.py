"""FedRAMP's announcements and proposals: public notices, the changelog, and RFCs.

The Consolidated Rules file tells us what the rules ARE. These sources tell us what's
coming: Requests for Comment (proposed rules), Public Notices (outcomes and planned
actions), and the site changelog. Watching them means an alert can arrive while a change
is still a proposal, before it takes effect.

Two watchers live here:
  * FedrampFeedsWatcher reads the notices and changelog RSS feeds. Feeds only grow, so the
    snapshot is append-only.
  * FedrampRfcWatcher reads the RFC index page. Each RFC is tracked with its status (open or
    closed) and dates, so "RFC-0037 closed" is a change too.
"""

from __future__ import annotations

import hashlib
import re

from lxml import html  # nosec B410 - HTML only; no entities or DTDs are processed

from ..models import Item, NormalizedDoc
from .base import Getter, MissingDocument, Raw, safe_xml, squash

NOTICE_LINK = re.compile(r"/notices/(\d{4})")
RFC_LINK = re.compile(r"/rfcs/(\d{4})")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class FedrampFeedsWatcher:
    def __init__(self, framework: str, notices: str, changelog: str = "", **_: object):
        self.framework = framework
        self.feeds = [("notices.xml", notices), ("changelog.xml", changelog)]

    def collect(self, get: Getter) -> list[Raw]:
        raws = []
        for name, url in self.feeds:
            if not url:
                continue
            try:
                raws.append(get(name, url))
            except MissingDocument:
                pass
        if not raws:
            raise MissingDocument("no FedRAMP feeds found")
        return raws

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc:
        items: dict[str, Item] = {}
        for raw in raws:
            feed = raw.name.removesuffix(".xml")
            for entry in safe_xml(raw.body).iter("item"):
                title = squash(entry.findtext("title") or "")
                link = squash(entry.findtext("link") or "")
                guid = squash(entry.findtext("guid") or "")
                published = squash(entry.findtext("pubDate") or "")
                summary = _html_to_text(entry.findtext("description") or "")
                notice = NOTICE_LINK.search(link) if feed == "notices" else None
                if notice:
                    item_id = f"NTC-{notice.group(1)}"
                else:
                    # Changelog entries all link to the same page, so key on their content.
                    basis = guid or f"{title}|{published}"
                    item_id = f"{feed}:{hashlib.sha256(basis.encode()).hexdigest()[:12]}"
                items[item_id] = Item(
                    id=item_id, title=title, text=summary,
                    meta={"feed": feed, "published": published, "url": link},
                )
        return NormalizedDoc(
            framework=self.framework, version="", retrieved_at=retrieved_at,
            sources=[r.ref() for r in raws], append_only=True, items=items,
        )


class FedrampRfcWatcher:
    def __init__(self, framework: str, index: str, **_: object):
        self.framework = framework
        self.index_url = index

    def collect(self, get: Getter) -> list[Raw]:
        return [get("rfcs.html", self.index_url)]

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc:
        tree = html.fromstring(raws[0].body)  # nosec B320 - HTML parser, no entity expansion
        items: dict[str, Item] = {}
        for table in tree.xpath("//table"):
            status = _table_status(table)
            headers = [squash(th.text_content()).lower() for th in table.xpath(".//th")]
            for row in table.xpath(".//tr[td]"):
                cells = row.xpath("./td")
                links = row.xpath(".//a[@href]")
                number = next((m.group(1) for a in links
                               if (m := RFC_LINK.search(a.get("href", "")))), None)
                if not number:
                    continue
                values = [squash(c.text_content()) for c in cells]
                by_header = dict(zip(headers, values, strict=False))
                params = {"status": status}
                for key in ("opened", "closing", "closed"):
                    value = by_header.get(key, "")
                    if DATE.match(value):
                        params[key] = value
                rfc_id = f"RFC-{number}"
                items[rfc_id] = Item(
                    id=rfc_id,
                    title=by_header.get("request for comment on", ""),
                    text=by_header.get("description", ""),
                    params=params,
                    meta={"url": f"https://www.fedramp.gov/rfcs/{number}/"},
                )
        return NormalizedDoc(
            framework=self.framework, version=f"{len(items)} RFCs", retrieved_at=retrieved_at,
            sources=[raws[0].ref()], items=items,
        )


def _table_status(table) -> str:
    """The RFC page has an 'Open' table and a 'Closed' table; the heading above says which."""
    for heading in table.xpath("preceding::*[self::h1 or self::h2 or self::h3][1]"):
        text = squash(heading.text_content()).lower()
        if "closed" in text:
            return "closed"
        if "open" in text:
            return "open"
    return "unknown"


def _html_to_text(fragment: str) -> str:
    if not fragment.strip():
        return ""
    return squash(html.fromstring(f"<div>{fragment}</div>").text_content())  # nosec B320
