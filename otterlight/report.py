"""Turn change records into something a person reads (markdown) and a tool reads (JSON)."""

from __future__ import annotations

import json

from .models import ChangeRecord
from .runner import RunResult

ORDER = ["renamed", "withdrawn", "added", "modified", "parameter_changed", "status_changed",
         "version_changed"]


def to_json(results: list[RunResult]) -> str:
    return json.dumps(
        [c.model_dump(mode="json") for r in results for c in r.changes], indent=2,
    )


def to_markdown(results: list[RunResult]) -> str:
    lines = ["# OtterLight change report", ""]
    total = sum(len(r.changes) for r in results)
    lines.append(f"{total} change(s) across {len(results)} source(s).")
    lines.append("")
    for r in results:
        lines.append(f"## {r.framework} ({r.doc.version or 'no version'})")
        lines.append("")
        if r.snapshot_path is None:
            lines.append("No change since the last run.")
        elif not r.changes:
            lines.append("First snapshot saved. Changes will be reported from the next run.")
        else:
            for c in sorted(r.changes, key=_sort_key):
                lines.append(f"- **{c.change_type.value}** `{_code(c.item_id)}`: {_md(c.summary)}")
        lines.append("")
        for s in r.doc.sources:
            lines.append(f"Source: {s.url} (sha256 {s.sha256[:16]}...)")
        lines.append("")
    return "\n".join(lines)


def _sort_key(c: ChangeRecord):
    return (ORDER.index(c.change_type.value), c.item_id)


def _md(text: str) -> str:
    # Source text is untrusted. Keep it from turning into links, HTML or formatting:
    # HTML characters become entities, markdown characters get a backslash.
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for ch in "\\`*_[]|":
        text = text.replace(ch, f"\\{ch}")
    return " ".join(text.split())


def _code(text: str) -> str:
    # IDs go inside `backticks`, so drop anything that could close the code span.
    return " ".join(text.replace("`", "'").split())[:120]
