"""Milestone 2 gate (AWS first): every change maps to the right labeled accounts.

Uses the Milestone 1 before/after fixtures for changes and a made-up AWS organization:
  gov-prod (111)        FedRAMP Rev5 Class C + NIST, via the Government OU
  gov-legacy (222)      FedRAMP via a legacy "moderate" label; opted out of NIST
  patient-portal (333)  HIPAA via the Health OU + ISO 27001 on the account
  sandbox-1 (444)       excluded through the Sandbox OU
  shared-services (555) unscoped
"""

from pathlib import Path

from conftest import FIXTURES

from otterlight.adapters.fixture import FixtureAdapter
from otterlight.diff import diff
from otterlight.models import ChangeRecord, ChangeType, Item, NormalizedDoc
from otterlight.runner import latest_changes, replay_getter, run_one
from otterlight.scope.impact import match
from otterlight.scope.mapping import resolve
from otterlight.scope.mappings import load_mappings

CLOUD = Path(__file__).parent / "fixtures" / "cloud"


def run_all(config, store):
    for phase, when in (("before", "2026-01-01T00:00:00Z"), ("after", "2026-12-15T00:00:00Z")):
        for source in config["sources"]:
            run_one(source, config, store, replay_getter(FIXTURES / phase / source), when)
    return latest_changes(config, store)


def impacts(config, store):
    adapter = FixtureAdapter(CLOUD / "aws-org.json")
    report = resolve(adapter.scopes())
    facts = adapter.facts([a.scope.id for a in report.in_scope])
    rows = load_mappings((CLOUD / "mappings.csv").read_text())
    return {(i.source, i.change.item_id): i for i in
            match(run_all(config, store), report, facts, rows)}


def accounts(impact):
    return sorted(h.account.scope.name for h in impact.hits)


def test_every_change_maps_to_the_right_accounts(config, store):
    got = impacts(config, store)

    # FedRAMP: both Class C accounts, including the one with the legacy label.
    assert accounts(got[("fedramp", "class:c")]) == ["gov-legacy", "gov-prod"]
    assert accounts(got[("fedramp", "FRC-CSO-FCP")]) == ["gov-legacy", "gov-prod"]
    assert accounts(got[("fedramp", "class:d")]) == []           # nobody is Class D
    assert accounts(got[("fedramp-rfcs", "RFC-0037")]) == ["gov-legacy", "gov-prod"]

    # NIST: gov-prod directly; gov-legacy opted out of NIST but FedRAMP is built on it.
    assert accounts(got[("nist-800-53-r5", "SI-2")]) == ["gov-legacy", "gov-prod"]

    # HIPAA in force and in rulemaking: only the Health account.
    assert accounts(got[("hipaa", "164.308")]) == ["patient-portal"]
    assert accounts(got[("hipaa-rulemaking", "2026-00002")]) == ["patient-portal"]

    # ISO 42001 changed, but nobody follows 42001; the 27001 account is not hit.
    assert accounts(got[("iso", "ISO/IEC 42001:2023")]) == []

    # Excluded and unscoped accounts never appear.
    every = {name for i in got.values() for name in accounts(i)}
    assert not every & {"sandbox-1", "shared-services"}


def test_matches_carry_their_evidence(config, store):
    got = impacts(config, store)
    hit = next(h for h in got[("nist-800-53-r5", "SI-2")].hits
               if h.account.scope.name == "gov-prod")
    assert [f.ref for f in hit.facts] == ["Inspector.1"]          # related to SI-2, not IA-2
    assert [r.check_ref for r in hit.mapped_checks] == ["Inspector.1"]
    # A new enhancement relates to findings on its base control.
    enh = next(h for h in got[("nist-800-53-r5", "SI-2(7)")].hits
               if h.account.scope.name == "gov-prod")
    assert [f.ref for f in enh.facts] == ["Inspector.1"]


def test_iso_change_uses_the_customers_own_mapping():
    adapter = FixtureAdapter(CLOUD / "aws-org.json")
    report = resolve(adapter.scopes())
    before = Item(id="ISO/IEC 27001:2022", params={"stage": "60.60"})
    after = Item(id="ISO/IEC 27001:2022", params={"stage": "90.92"})
    change = ChangeRecord(framework="iso", item_id=before.id,
                          change_type=ChangeType.PARAMETER_CHANGED, summary="stage changed",
                          before=before, after=after)
    rows = load_mappings((CLOUD / "mappings.csv").read_text())
    [impact] = match({"iso": [change]}, report,
                     adapter.facts([a.scope.id for a in report.in_scope]), rows)
    [hit] = impact.hits
    assert hit.account.scope.name == "patient-portal"
    assert [r.control_id for r in hit.mapped_checks] == ["A.8.15"]
    assert [f.ref for f in hit.facts] == ["cloudtrail-enabled"]


def test_fedramp_20x_rule_does_not_hit_rev5_accounts():
    adapter = FixtureAdapter(CLOUD / "aws-org.json")
    report = resolve(adapter.scopes())
    rule = Item(id="FRC-CSX-VVK", params={"track": "20x", "classes": "C"})
    [change] = diff(_doc([]), _doc([rule]))
    [impact] = match({"fedramp": [change]}, report, [])
    assert impact.hits == []


def _doc(items):
    return NormalizedDoc(framework="fedramp", retrieved_at="2026-01-01T00:00:00Z",
                         items={i.id: i for i in items})
