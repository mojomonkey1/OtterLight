from conftest import by_id

from otterlight.models import ChangeType


def test_new_rfc_and_closed_rfc_are_detected(replay):
    changes = by_id(replay("fedramp-rfcs").changes)
    assert changes["RFC-0037"].change_type == ChangeType.ADDED
    assert changes["RFC-0037"].after.params == {
        "status": "open", "opened": "2026-12-01", "closing": "2027-01-15"}
    closed = changes["RFC-0036"]
    assert closed.change_type == ChangeType.PARAMETER_CHANGED
    assert "status: open -> closed" in closed.summary
    assert "RFC-0035" not in changes


def test_new_notice_is_detected_and_feeds_are_append_only(replay):
    result = replay("fedramp-updates")
    changes = by_id(result.changes)
    assert changes["NTC-0018"].change_type == ChangeType.ADDED
    assert changes["NTC-0018"].after.text == "Fixture outcome of RFC-0032."
    assert "NTC-0017" not in changes
    changelog = [c for c in result.changes if c.item_id.startswith("changelog:")]
    assert len(changelog) == 1 and changelog[0].change_type == ChangeType.ADDED
