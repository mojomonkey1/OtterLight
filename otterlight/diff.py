"""Compare two snapshots of the same framework and list exactly what changed.

This is plain, deterministic code on purpose. The model never decides whether something
changed; it only explains a change record that this module already produced.
"""

from __future__ import annotations

from .frameworks import ITEM_RENAMES
from .models import ChangeRecord, ChangeType, Item, NormalizedDoc


def diff(before: NormalizedDoc | None, after: NormalizedDoc) -> list[ChangeRecord]:
    if before is not None and before.framework != after.framework:
        raise ValueError("cannot diff two different frameworks")

    # First run: there is nothing to compare with, so nothing has "changed".
    if before is None:
        return []

    def record(item_id: str, kind: ChangeType, summary: str,
               old: Item | None = None, new: Item | None = None) -> ChangeRecord:
        return ChangeRecord(
            framework=after.framework, item_id=item_id, change_type=kind, summary=summary,
            before=old, after=new, old_version=before.version, new_version=after.version,
            sources=after.sources,
        )

    changes: list[ChangeRecord] = []

    if before.version != after.version:
        changes.append(record(
            "_document", ChangeType.VERSION_CHANGED,
            f"Version changed from {before.version or 'unknown'} to {after.version or 'unknown'}.",
        ))

    # Known renames come first, so the old and new IDs aren't also reported as
    # an unrelated withdrawal and addition.
    renamed_old, renamed_new = set(), set()
    for old_id, (new_id, reason) in ITEM_RENAMES.get(after.framework, {}).items():
        if old_id in before.items and new_id not in before.items and new_id in after.items:
            changes.append(record(
                new_id, ChangeType.RENAMED, f"{old_id} is now {new_id}. {reason}",
                before.items[old_id], after.items[new_id],
            ))
            renamed_old.add(old_id)
            renamed_new.add(new_id)

    for item_id in sorted(set(before.items) | set(after.items)):
        old, new = before.items.get(item_id), after.items.get(item_id)

        if old is None and new is not None:
            if item_id in renamed_new:
                continue
            changes.append(record(item_id, ChangeType.ADDED, f"New: {_label(new)}.", None, new))

        elif old is not None and new is None:
            if item_id in renamed_old or after.append_only:
                continue
            changes.append(record(
                item_id, ChangeType.WITHDRAWN, f"No longer published: {_label(old)}.", old, None,
            ))

        elif old is not None and new is not None and old != new:
            changes.append(_compare(item_id, old, new, record))

    return changes


def _compare(item_id, old: Item, new: Item, record) -> ChangeRecord:
    if old.status != new.status:
        kind = ChangeType.WITHDRAWN if new.status == "withdrawn" else ChangeType.STATUS_CHANGED
        return record(item_id, kind,
                      f"{_label(new)} status changed from {old.status} to {new.status}.", old, new)

    if old.text == new.text and old.title == new.title and old.params != new.params:
        changed = sorted(k for k in set(old.params) | set(new.params)
                         if old.params.get(k) != new.params.get(k))
        details = ", ".join(
            f"{k}: {old.params.get(k, '(none)')} -> {new.params.get(k, '(none)')}"
            if len(old.params.get(k, "")) <= 40 and len(new.params.get(k, "")) <= 40 else k
            for k in changed
        )
        return record(item_id, ChangeType.PARAMETER_CHANGED,
                      f"{_label(new)}: parameters changed ({details}).", old, new)

    parts = []
    if old.title != new.title:
        parts.append(f"title changed from {old.title!r} to {new.title!r}")
    if old.text != new.text:
        parts.append("text changed")
    if old.params != new.params:
        parts.append("parameters changed")
    if old.meta != new.meta and not parts:
        parts.append("details changed")
    return record(item_id, ChangeType.MODIFIED, f"{_label(new)}: {'; '.join(parts)}.", old, new)


def _label(item: Item) -> str:
    return f"{item.id} ({item.title})" if item.title else item.id
