"""FedRAMP: the Consolidated Rules (2026+) plus the legacy Rev5 OSCAL baseline.

The Consolidated Rules file is FedRAMP's authoritative, machine-readable rulebook. Its top
level holds `info`, `FRD` (definitions), `FRR` (rules), `KSI` (key security indicators)
and optionally `CTL` (control guidance). Rules live at
FRR.<doc>.data.<all|20x|rev5>.<subset>.<RULE-ID>, and each rule carries `name`, `affects`,
`updated` (its own changelog), and either `statement` or `varies_by_class`.

We watch every rule on every track and class. Sections whose inner shape we don't parse
yet (definitions, KSIs, control guidance) are still tracked as a whole, so any edit to
them raises a change instead of slipping through.
"""

from __future__ import annotations

import hashlib
import json
import re

from ..models import Item, NormalizedDoc
from ..store import canonical_json
from .base import Getter, MissingDocument, Raw, squash

RULE_ID = re.compile(r"^(?!KSI-)[A-Z]{3}-[A-Z]{3}-[A-Z0-9]{3}$")
KSI_ID = re.compile(r"^KSI-[A-Z]{3}(-[A-Z0-9]{2,3})?$")
TRACKS = ("all", "20x", "rev5")


class FedrampWatcher:
    def __init__(self, framework: str, rules: str, legacy_moderate: str = "", **_: object):
        self.framework = framework
        self.rules_url = rules
        self.legacy_url = legacy_moderate

    def collect(self, get: Getter) -> list[Raw]:
        raws = []
        for name, url in (("rules.json", self.rules_url), ("legacy-moderate.json", self.legacy_url)):
            if not url:
                continue
            try:
                raws.append(get(name, url))
            except MissingDocument:
                pass
        if not raws:
            raise MissingDocument("no FedRAMP documents found")
        return raws

    def parse(self, raws: list[Raw], retrieved_at: str) -> NormalizedDoc:
        items: dict[str, Item] = {}
        version = ""
        for raw in raws:
            data = json.loads(raw.body)
            if raw.name == "rules.json":
                version = self._parse_rules(data, items)
            elif "profile" in data:
                legacy_version = self._parse_legacy_profile(data["profile"], items)
                version = version or legacy_version
        return NormalizedDoc(
            framework=self.framework, version=version, retrieved_at=retrieved_at,
            sources=[r.ref() for r in raws], items=items,
        )

    # --- Consolidated Rules -------------------------------------------------------------

    def _parse_rules(self, data: dict, items: dict[str, Item]) -> str:
        info = data.get("info", {})
        classes_seen: set[str] = set()

        for doc_key, doc in (data.get("FRR") or {}).items():
            doc_data = doc.get("data", {})
            for track in TRACKS:
                for subset_key, subset in (doc_data.get(track) or {}).items():
                    if not isinstance(subset, dict):
                        continue
                    subset_classes = _classes(subset.get("applicability", {}).get("classes", []))
                    classes_seen.update(subset_classes)
                    for rule_id, rule in subset.items():
                        if RULE_ID.match(rule_id) and isinstance(rule, dict):
                            item = _rule_item(rule_id, rule, doc_key, track, subset_key,
                                              subset_classes)
                            classes_seen.update(_classes(list((rule.get("varies_by_class") or {}))))
                            key = rule_id if rule_id not in items else f"{rule_id}@{track}"
                            items[key] = item.model_copy(update={"id": key})

        for ksi_id, ksi in _find_ids(data.get("KSI"), KSI_ID):
            items[ksi_id] = Item(
                id=ksi_id, title=str(ksi.get("name", "")),
                text=squash(str(ksi.get("statement", ""))),
                meta={"section": "KSI", "fingerprint": _fingerprint(ksi)},
            )

        # Sections tracked as a whole until we parse them field by field.
        for section in ("FRD", "CTL"):
            if section in data:
                items[f"section:{section}"] = Item(
                    id=f"section:{section}", title=f"FedRAMP {section} section",
                    meta={"fingerprint": _fingerprint(data[section])},
                )

        for c in sorted(classes_seen):
            items[f"class:{c}"] = Item(id=f"class:{c}", title=f"Class {c.upper()}")

        return f"rules v{info.get('version', '?')} ({info.get('last_updated', '?')})"

    # --- Legacy Rev5 OSCAL baseline -----------------------------------------------------

    def _parse_legacy_profile(self, profile: dict, items: dict[str, Item]) -> str:
        meta = profile.get("metadata", {})
        title = meta.get("title", "")
        level = next((w for w in ("low", "moderate", "high") if w in title.lower()), "unknown")
        ids: list[str] = []
        for imp in profile.get("imports", []):
            for inc in imp.get("include-controls", []):
                ids.extend(inc.get("with-ids", []))
        items[f"baseline:{level}"] = Item(
            id=f"baseline:{level}", title=title,
            text=f"{len(ids)} controls selected",
            params={"control_count": str(len(ids))},
            meta={"fingerprint": hashlib.sha256(",".join(sorted(ids)).encode()).hexdigest()},
        )
        return f"legacy baseline {meta.get('version', '?')}"


def _rule_item(rule_id: str, rule: dict, doc_key: str, track: str, subset: str,
               classes: list[str]) -> Item:
    if "statement" in rule:
        text = squash(str(rule["statement"]))
    else:
        by_class = rule.get("varies_by_class") or {}
        text = " | ".join(
            f"Class {k.upper()}: {squash(_statement(v))}" for k, v in sorted(by_class.items())
        )
    updated = sorted(rule.get("updated") or [], key=lambda u: str(u.get("date", "")))
    params = {"affects": ", ".join(rule.get("affects") or []), "track": track}
    if rule.get("force"):
        params["force"] = str(rule["force"])
    if classes:
        params["classes"] = ", ".join(c.upper() for c in classes)
    if rule.get("effective_date"):
        params["effective_date"] = json.dumps(rule["effective_date"], sort_keys=True)
    meta = {"document": doc_key, "subset": subset}
    if updated:
        meta["last_updated"] = str(updated[-1].get("date", ""))
        meta["last_comment"] = squash(str(updated[-1].get("comment", "")))
    return Item(id=rule_id, title=str(rule.get("name", "")), text=text, params=params, meta=meta)


def _statement(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("statement", json.dumps(value, sort_keys=True)))
    return str(value)


def _classes(values) -> list[str]:
    out = []
    for v in values or []:
        s = str(v).strip().lower().replace("class", "").strip()
        if len(s) == 1 and s.isalpha():
            out.append(s)
    return out


def _find_ids(node, pattern: re.Pattern, depth: int = 0):
    """Yield (id, dict) for every key matching pattern, anywhere in a nested structure."""
    if depth > 12:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str) and pattern.match(k) and isinstance(v, dict):
                yield k, v
            else:
                yield from _find_ids(v, pattern, depth + 1)
    elif isinstance(node, list):
        for v in node:
            yield from _find_ids(v, pattern, depth + 1)


def _fingerprint(value) -> str:
    return hashlib.sha256(canonical_json({"v": value})).hexdigest()
