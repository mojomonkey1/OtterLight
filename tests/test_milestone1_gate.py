"""Milestone 1 gate: replaying saved fixtures must catch two real-world changes.

1. NIST SP 800-53 Release 5.2.0 added SA-15(13), SA-24 and SI-2(7) and updated SI-2.
2. FedRAMP's Consolidated Rules for 2026 replaced "Moderate" with "Class C".
"""

from conftest import by_id

from otterlight.models import ChangeType


def test_nist_5_2_0_new_controls_are_detected(replay):
    result = replay("nist-800-53-r5")
    changes = by_id(result.changes)

    for new_control in ("SA-15(13)", "SA-24", "SI-2(7)"):
        assert changes[new_control].change_type == ChangeType.ADDED
    assert changes["SI-2"].change_type == ChangeType.MODIFIED
    assert changes["_document"].summary == "Version changed from 5.1.1 to 5.2.0."
    # Unchanged and already-withdrawn controls stay quiet.
    assert "AC-2" not in changes
    assert "SI-2(1)" not in changes


def test_fedramp_moderate_to_class_c_rename_is_detected(replay):
    result = replay("fedramp")
    changes = by_id(result.changes)

    rename = changes["class:c"]
    assert rename.change_type == ChangeType.RENAMED
    assert "baseline:moderate is now class:c" in rename.summary
    assert rename.before.id == "baseline:moderate"
    # The new rules themselves show up as additions, each with its own changelog date.
    assert changes["FRC-CSO-FCP"].change_type == ChangeType.ADDED
    assert changes["FRC-CSO-FCP"].after.meta["last_updated"] == "2026-06-24"
    assert "Class C:" in changes["FRC-CCL-UCC"].after.text
    # Legacy baseline is still published, so it must not be reported as withdrawn.
    assert "baseline:moderate" not in changes
