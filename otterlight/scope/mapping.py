"""Turn cloud labels into "this account must follow these frameworks".

Label scheme (works in AWS, Azure and GCP, whose label rules are the strictest):

    otterlight-fw-<framework-id> = in-scope | out-of-scope
    otterlight-owner             = <team key>         (the config file maps it to an email)
    otterlight-exclude           = true               (skip this scope, e.g. sandboxes)

Rules:
  1. A parent's labels (root, OU / management group / folder) apply to everything under it.
  2. A closer label wins: an account can opt out of a framework its OU set, and back in.
  3. Legacy framework IDs (e.g. "fedramp-moderate") still work but raise a warning, so a
     rename like Moderate -> Class C becomes an alert instead of a broken mapping.
  4. An account with no framework and no exclude label is "unscoped" and always reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..adapters.base import Scope
from ..frameworks import FRAMEWORKS, LEGACY_FRAMEWORK_IDS

PREFIX = "otterlight-fw-"
OWNER = "otterlight-owner"
EXCLUDE = "otterlight-exclude"
IN, OUT = "in-scope", "out-of-scope"


@dataclass
class AccountScope:
    scope: Scope
    frameworks: dict[str, str] = field(default_factory=dict)   # framework id -> why
    owner: str = ""
    excluded: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class ScopeReport:
    accounts: list[AccountScope]
    problems: list[str]

    @property
    def in_scope(self) -> list[AccountScope]:
        return [a for a in self.accounts if not a.excluded and a.frameworks]

    @property
    def unscoped(self) -> list[AccountScope]:
        return [a for a in self.accounts if not a.excluded and not a.frameworks]


def resolve(scopes: list[Scope]) -> ScopeReport:
    by_id = {s.id: s for s in scopes}
    problems: list[str] = []
    seen_problems: set[str] = set()

    def problem(text: str) -> None:
        if text not in seen_problems:
            seen_problems.add(text)
            problems.append(text)

    accounts = []
    for account in (s for s in scopes if s.kind == "account"):
        result = AccountScope(scope=account)
        for node in _lineage(account, by_id):          # root first, account last
            where = "this account" if node.id == account.id else f"{node.kind} {node.name or node.id}"
            for key, raw_value in sorted(node.labels.items()):
                value = raw_value.strip().lower()
                if key == OWNER:
                    result.owner = raw_value.strip()
                elif key == EXCLUDE:
                    result.excluded = value == "true"
                elif key.startswith(PREFIX):
                    fid = key.removeprefix(PREFIX)
                    if fid in LEGACY_FRAMEWORK_IDS:
                        new = LEGACY_FRAMEWORK_IDS[fid]
                        result.warnings.append(
                            f"legacy label {key} on {where}: relabel as {PREFIX}{new}")
                        fid = new
                    if fid not in FRAMEWORKS:
                        problem(f"unknown framework {fid!r} in label {key} on {node.id}")
                        continue
                    if value == IN:
                        result.frameworks[fid] = f"label on {where}"
                    elif value == OUT:
                        result.frameworks.pop(fid, None)
                    else:
                        problem(f"label {key} on {node.id} has value {raw_value!r}; "
                                f"use {IN!r} or {OUT!r}")
        accounts.append(result)
    return ScopeReport(accounts=accounts, problems=problems)


def _lineage(scope: Scope, by_id: dict[str, Scope]) -> list[Scope]:
    chain, node, guard = [], scope, 0
    while node is not None and guard < 10:          # guard against a cycle in bad data
        chain.append(node)
        node = by_id.get(node.parent_id) if node.parent_id else None
        guard += 1
    return list(reversed(chain))
