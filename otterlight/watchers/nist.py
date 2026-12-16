"""NIST SP 800-53 Rev 5, from NIST's official OSCAL catalog (JSON).

We diff structured data, not a web page: every control and enhancement becomes an Item
keyed by its control ID ("SI-2", "SI-2(7)"), with its statement text and parameters.
"""

from __future__ import annotations

import json

from ..models import Item, NormalizedDoc
from .base import Getter, Raw, squash


class NistWatcher:
    def __init__(self, framework: str, catalog: str, **_: object):
        self.framework = framework
        self.catalog_url = catalog

    def collect(self, get: Getter) -> list[Raw]:
        return [get("catalog.json", self.catalog_url)]

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc:
        raw = raws[0]
        catalog = json.loads(raw.body)["catalog"]
        meta = catalog.get("metadata", {})
        items: dict[str, Item] = {}
        for group in catalog.get("groups", []):
            for control in group.get("controls", []):
                self._walk(control, group.get("title", ""), items)
        return NormalizedDoc(
            framework=self.framework,
            version=str(meta.get("version", "")),
            retrieved_at=retrieved_at,
            sources=[raw.ref()],
            items=items,
        )

    def _walk(self, control: dict, family: str, items: dict[str, Item]) -> None:
        cid = control_id(control["id"])
        props = {p.get("name"): p.get("value", "") for p in control.get("props", [])}
        params = {p["id"]: param_text(p) for p in control.get("params", []) if "id" in p}
        items[cid] = Item(
            id=cid,
            title=control.get("title", ""),
            text=squash(statement_text(control.get("parts", []))),
            params=params,
            status="withdrawn" if props.get("status") == "withdrawn" else "active",
            meta={"family": family, "oscal_id": control["id"]},
        )
        for enhancement in control.get("controls", []):
            self._walk(enhancement, family, items)


def control_id(oscal_id: str) -> str:
    """'si-2' -> 'SI-2', 'si-2.7' -> 'SI-2(7)'. Stable even if NIST changes label styles."""
    base, _, enhancement = oscal_id.partition(".")
    return f"{base.upper()}({enhancement})" if enhancement else base.upper()


def statement_text(parts: list[dict]) -> str:
    out: list[str] = []
    for part in parts:
        if part.get("name") not in ("statement", "item"):
            continue
        label = next((p["value"] for p in part.get("props", []) if p.get("name") == "label"), "")
        prose = part.get("prose", "")
        if label or prose:
            out.append(f"{label} {prose}".strip())
        out.append(statement_text(part.get("parts", [])))
    return " ".join(x for x in out if x)


def param_text(param: dict) -> str:
    if "select" in param:
        choices = param["select"].get("choice", [])
        how = param["select"].get("how-many", "one")
        return f"select ({how}): " + " | ".join(squash(c) for c in choices)
    if "values" in param:
        return "value: " + ", ".join(param["values"])
    return squash(param.get("label", ""))
