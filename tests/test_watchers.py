from conftest import FIXTURES, by_id

from otterlight.models import ChangeType
from otterlight.runner import replay_getter, run_one
from otterlight.watchers.nist import control_id


def test_control_ids_are_normalized():
    assert control_id("si-2") == "SI-2"
    assert control_id("si-2.7") == "SI-2(7)"
    assert control_id("sa-15.13") == "SA-15(13)"


def test_hipaa_section_change_is_detected(replay):
    changes = by_id(replay("hipaa").changes)
    assert changes["164.308"].change_type == ChangeType.MODIFIED
    assert changes["_document"].change_type == ChangeType.VERSION_CHANGED
    assert "164.306" not in changes


def test_federal_register_is_append_only(replay):
    changes = by_id(replay("hipaa-rulemaking").changes)
    assert changes["2026-00002"].change_type == ChangeType.ADDED
    assert changes["2026-00002"].after.params["effective_on"] == "2027-01-15"
    # The 2025 document fell out of the search window; that is not a withdrawal.
    assert "2025-00001" not in changes


def test_iso_stage_change_is_detected_without_storing_text(replay):
    result = replay("iso")
    changes = by_id(result.changes)
    change = changes["ISO/IEC 42001:2023"]
    assert change.change_type == ChangeType.PARAMETER_CHANGED
    assert change.before.params["stage"] == "60.60"
    assert change.after.params["stage"] == "90.92"
    # The amendment page is recognized as its own standard, not as the nav link.
    assert "ISO/IEC 27001:2022/Amd 1:2024" in result.doc.items
    assert all(item.text == "" for item in result.doc.items.values())


def test_first_run_reports_no_changes(config, store):
    result = run_one("nist-800-53-r5", config, store,
                     replay_getter(FIXTURES / "before" / "nist-800-53-r5"), "2026-01-01T00:00:00Z")
    assert result.changes == []
    assert result.snapshot_path is not None


def test_unchanged_rerun_saves_nothing(config, store):
    get = replay_getter(FIXTURES / "before" / "nist-800-53-r5")
    run_one("nist-800-53-r5", config, store, get, "2026-01-01T00:00:00Z")
    again = run_one("nist-800-53-r5", config, store, get, "2026-01-08T00:00:00Z")
    assert again.changes == []
    assert again.snapshot_path is None
