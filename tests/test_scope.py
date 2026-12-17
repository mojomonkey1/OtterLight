from pathlib import Path

import pytest

from otterlight.adapters.base import Scope
from otterlight.adapters.fixture import FixtureAdapter
from otterlight.scope.mapping import resolve
from otterlight.scope.mappings import MappingError, load_mappings

CLOUD = Path(__file__).parent / "fixtures" / "cloud"


def report():
    return resolve(FixtureAdapter(CLOUD / "aws-org.json").scopes())


def account(r, account_id):
    return next(a for a in r.accounts if a.scope.id == f"aws:{account_id}")


def test_ou_labels_are_inherited():
    gov_prod = account(report(), "111111111111")
    assert set(gov_prod.frameworks) == {"fedramp-rev5-c", "nist-800-53-r5"}
    assert gov_prod.frameworks["fedramp-rev5-c"] == "label on group Government"
    assert gov_prod.owner == "govcloud-team"


def test_account_can_opt_out_and_legacy_labels_warn():
    legacy = account(report(), "222222222222")
    assert set(legacy.frameworks) == {"fedramp-rev5-c"}
    assert "relabel as otterlight-fw-fedramp-rev5-c" in legacy.warnings[0]


def test_excluded_ou_wins_over_account_labels():
    r = report()
    assert account(r, "444444444444").excluded
    assert all(a.scope.id != "aws:444444444444" for a in r.in_scope + r.unscoped)


def test_unscoped_accounts_are_always_reported():
    assert [a.scope.name for a in report().unscoped] == ["shared-services"]


def test_bad_labels_are_problems_not_silence():
    scopes = [
        Scope(id="aws:r", cloud="aws", kind="root"),
        Scope(id="aws:1", cloud="aws", kind="account", parent_id="aws:r",
              labels={"otterlight-fw-made-up": "in-scope", "otterlight-fw-hipaa": "yes please"}),
    ]
    r = resolve(scopes)
    assert any("unknown framework 'made-up'" in p for p in r.problems)
    assert any("'yes please'" in p for p in r.problems)
    assert r.unscoped[0].scope.id == "aws:1"


def test_cycle_in_parent_data_does_not_hang():
    scopes = [Scope(id="aws:a", cloud="aws", kind="group", parent_id="aws:b"),
              Scope(id="aws:b", cloud="aws", kind="group", parent_id="aws:a"),
              Scope(id="aws:1", cloud="aws", kind="account", parent_id="aws:a")]
    assert len(resolve(scopes).accounts) == 1


def test_mapping_upload_is_validated():
    rows = load_mappings((CLOUD / "mappings.csv").read_text())
    assert rows[0].framework == "iso27001" and rows[0].check_ref == "cloudtrail-enabled"

    header = "framework,control_id,cloud,check_type,check_ref,note\n"
    bad = {
        "unknown framework": "soc9,X,aws,config_rule,r,\n",
        "cloud must be": "hipaa,164.308,oracle,config_rule,r,\n",
        "check_type": "hipaa,164.308,aws,run_command,r,\n",
        "formula injection": "hipaa,164.308,aws,config_rule,r,=HYPERLINK(\"https://evil\")\n",
        "characters": "hipaa,164.308,aws,config_rule,r;rm -rf,\n",
        "too many columns": "hipaa,164.308,aws,config_rule,r,note,extra\n",
    }
    for expected, line in bad.items():
        with pytest.raises(MappingError, match=expected):
            load_mappings(header + line)
    with pytest.raises(MappingError, match="header"):
        load_mappings("a,b,c\n1,2,3\n")
