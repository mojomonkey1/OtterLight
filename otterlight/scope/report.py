"""Markdown and JSON for the scope report and the impact report."""

from __future__ import annotations

import json

from ..frameworks import FRAMEWORKS
from ..report import _code, _md
from .impact import Impact
from .mapping import ScopeReport


def scope_markdown(report: ScopeReport) -> str:
    lines = ["# OtterLight scope report", ""]
    lines.append(f"{len(report.in_scope)} account(s) in scope, "
                 f"{len(report.unscoped)} unscoped, "
                 f"{sum(a.excluded for a in report.accounts)} excluded.")
    lines.append("")
    if report.in_scope:
        lines += ["| Account | Frameworks | Why | Owner |", "| --- | --- | --- | --- |"]
        for a in report.in_scope:
            fids = ", ".join(sorted(a.frameworks))
            why = "; ".join(sorted(set(a.frameworks.values())))
            lines.append(f"| {_name(a)} | {_md(fids)} | {_md(why)} | {_md(a.owner) or '-'} |")
        lines.append("")
    if report.unscoped:
        lines.append("## Unscoped accounts")
        lines.append("")
        lines.append("These accounts have no framework label. Label them, or mark them "
                     "`otterlight-exclude = true` if they really are out of scope.")
        lines.append("")
        lines += [f"- {_name(a)}" for a in report.unscoped]
        lines.append("")
    warnings = [(a, w) for a in report.accounts for w in a.warnings]
    if warnings or report.problems:
        lines.append("## Label problems")
        lines.append("")
        lines += [f"- {_name(a)}: {_md(w)}" for a, w in warnings]
        lines += [f"- {_md(p)}" for p in report.problems]
        lines.append("")
    return "\n".join(lines)


def impact_markdown(impacts: list[Impact], report: ScopeReport) -> str:
    affecting = [i for i in impacts if i.hits]
    lines = ["# OtterLight impact report", ""]
    lines.append(f"{len(affecting)} change(s) affect your accounts "
                 f"({len(impacts) - len(affecting)} affect none of them).")
    lines.append("")
    for i in sorted(affecting, key=lambda x: (x.source, x.change.item_id)):
        c = i.change
        lines.append(f"## {_md(c.change_type.value)}: `{_code(c.item_id)}` ({_md(i.source)})")
        lines.append("")
        lines.append(_md(c.summary))
        lines.append("")
        for hit in i.hits:
            names = ", ".join(FRAMEWORKS[f]["name"] for f in hit.frameworks)
            owner = f", owner {_md(hit.account.owner)}" if hit.account.owner else ""
            lines.append(f"- **{_name(hit.account)}** ({_md(names)}{owner})")
            for f in hit.facts:
                status = f" {_md(f.status)}" if f.status else ""
                lines.append(f"  - related now: `{_code(f.kind)}` `{_code(f.ref)}`{status} "
                             f"x{f.count}")
            for r in hit.mapped_checks:
                note = f": {_md(r.note)}" if r.note else ""
                lines.append(f"  - your mapping: {_md(r.control_id)} -> `{_code(r.check_type)}` "
                             f"`{_code(r.check_ref)}`{note}")
        lines.append("")
    if report.unscoped:
        lines.append(f"Note: {len(report.unscoped)} unscoped account(s) were not checked. "
                     "Run `otterlight scope` to see them.")
    return "\n".join(lines)


def impact_json(impacts: list[Impact]) -> str:
    out = []
    for i in impacts:
        out.append({
            "source": i.source,
            "change": i.change.model_dump(mode="json"),
            "accounts": [{
                "scope_id": h.account.scope.id, "name": h.account.scope.name,
                "owner": h.account.owner, "frameworks": h.frameworks,
                "facts": [f.model_dump(mode="json") for f in h.facts],
                "mapped_checks": [r.__dict__ for r in h.mapped_checks],
            } for h in i.hits],
        })
    return json.dumps(out, indent=2)


def _name(a) -> str:
    label = f"{_md(a.scope.name)} " if a.scope.name else ""
    return f"{label}`{_code(a.scope.id)}`"
