"""Match framework changes to the accounts they affect, with the evidence for each match.

For every change record we ask:
  1. Which frameworks does this change belong to? (A FedRAMP 20x rule doesn't affect a
     Rev5 account; an ISO 42001 change doesn't affect a 27001-only account.)
  2. Which accounts are labeled with one of those frameworks?
  3. In each of those accounts, what do we already see that relates to the change?
     * Security Hub controls whose published related requirements name the changed
       NIST control (e.g. "NIST.800-53.r5 SI-2").
     * Checks the customer mapped to the changed control in their uploaded mapping.

All of this is plain code. Milestone 3 adds Claude to explain the match and suggest what
to do; it will only ever see what this module produced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..adapters.base import Fact
from ..frameworks import FRAMEWORKS
from ..models import ChangeRecord, Item
from .mapping import AccountScope, ScopeReport
from .mappings import MappingRow

NIST_ID = re.compile(r"^([A-Z]{2}-\d+)(\(\d+\))?$")
ISO_FRAMEWORK = {"27001": "iso27001", "42001": "iso42001"}


@dataclass
class AccountHit:
    account: AccountScope
    frameworks: list[str]
    facts: list[Fact] = field(default_factory=list)
    mapped_checks: list[MappingRow] = field(default_factory=list)


@dataclass
class Impact:
    source: str
    change: ChangeRecord
    hits: list[AccountHit]


def frameworks_for(source: str, change: ChangeRecord) -> list[str]:
    """Which customer-facing frameworks a change from this source belongs to."""
    item = change.after or change.before
    out = []
    for fid, spec in FRAMEWORKS.items():
        if source not in spec["sources"]:
            continue
        if fid.startswith("iso") and not _iso_matches(fid, change.item_id):
            continue
        if "track" in spec and source == "fedramp" and not _fedramp_matches(spec, change, item):
            continue
        out.append(fid)
    return out


def match(changes: dict[str, list[ChangeRecord]], report: ScopeReport, facts: list[Fact],
          mappings: list[MappingRow] | None = None) -> list[Impact]:
    facts_by_scope: dict[str, list[Fact]] = {}
    for f in facts:
        facts_by_scope.setdefault(f.scope_id, []).append(f)
    mappings = mappings or []

    impacts = []
    for source, records in sorted(changes.items()):
        for change in records:
            if change.item_id == "_document":    # version bumps are shown in the header
                continue
            fids = set(frameworks_for(source, change))
            hits = []
            for account in report.in_scope:
                shared = sorted(fids & set(account.frameworks))
                if not shared:
                    continue
                scope_facts = facts_by_scope.get(account.scope.id, [])
                rows = [r for r in mappings
                        if r.framework in shared and r.cloud == account.scope.cloud
                        and _row_matches(r, change)]
                hits.append(AccountHit(
                    account=account, frameworks=shared,
                    facts=_related_facts(change.item_id, scope_facts, rows),
                    mapped_checks=rows,
                ))
            impacts.append(Impact(source=source, change=change, hits=hits))
    return impacts


def _related_facts(item_id: str, facts: list[Fact], rows: list[MappingRow]) -> list[Fact]:
    out = []
    changed = NIST_ID.match(item_id)
    for f in facts:
        by_requirement = changed and any(_nist_related(changed, r) for r in f.related)
        by_mapping = any(r.check_type == f.kind and r.check_ref == f.ref for r in rows)
        if by_requirement or by_mapping:
            out.append(f)
    return out


def _nist_related(changed: re.Match, requirement: str) -> bool:
    """'NIST.800-53.r5 SI-2(2)' relates to a change in SI-2, and SI-2 relates to SI-2(2)."""
    if not requirement.startswith("NIST.800-53.r5 "):
        return False
    m = NIST_ID.match(requirement.removeprefix("NIST.800-53.r5 ").strip())
    if not m:
        return False
    if m.group(1) != changed.group(1):
        return False
    return not changed.group(2) or not m.group(2) or m.group(2) == changed.group(2)


def _row_matches(row: MappingRow, change: ChangeRecord) -> bool:
    if row.framework.startswith("iso"):
        # ISO changes are whole-standard (new edition, amendment, review), so every mapped
        # clause of that standard is affected.
        return _iso_matches(row.framework, change.item_id)
    if row.control_id == change.item_id:
        return True
    changed = NIST_ID.match(change.item_id)
    return bool(changed and _nist_related(changed, f"NIST.800-53.r5 {row.control_id}"))


def _iso_matches(fid: str, item_id: str) -> bool:
    m = re.search(r"\b(27001|42001):", item_id)
    return bool(m) and ISO_FRAMEWORK.get(m.group(1)) == fid


def _fedramp_matches(spec: dict, change: ChangeRecord, item: Item | None) -> bool:
    if change.item_id.startswith("class:"):
        return change.item_id == f"class:{spec['class']}"
    if item is None:
        return True
    track = item.params.get("track", "all")
    if track not in ("all", spec["track"]):
        return False
    classes = item.params.get("classes", "")
    return not classes or spec["class"].upper() in [c.strip() for c in classes.split(",")]
