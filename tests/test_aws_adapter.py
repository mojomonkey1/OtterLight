"""The AWS adapter against fake boto3 clients (no AWS account needed)."""

import pytest

from otterlight.adapters.aws import AwsAdapter
from otterlight.adapters.readonly import ReadOnlyClient, WriteBlocked
from otterlight.scope.mapping import resolve


class Paginator:
    def __init__(self, pages_for):
        self.pages_for = pages_for

    def paginate(self, **kwargs):
        return self.pages_for(**kwargs)


class FakeOrganizations:
    """Root -> OU 'Gov' (tagged) -> account 111; root -> account 999 (suspended)."""

    def __init__(self):
        self.tags = {
            "r-1": [],
            "ou-gov": [{"Key": "otterlight-fw-fedramp-rev5-c", "Value": "in-scope"}],
            "111111111111": [{"Key": "otterlight-owner", "Value": "gov-team"}],
        }

    def list_roots(self):
        return {"Roots": [{"Id": "r-1", "Name": "Root"}]}

    def describe_organization(self):
        return {"Organization": {"FeatureSet": "ALL"}}

    def get_paginator(self, op):
        if op == "list_accounts_for_parent":
            accounts = {"r-1": [{"Id": "999999999999", "Name": "old", "State": "SUSPENDED"}],
                        "ou-gov": [{"Id": "111111111111", "Name": "gov-prod", "State": "ACTIVE"}]}
            return Paginator(lambda ParentId: [{"Accounts": accounts.get(ParentId, [])}])
        if op == "list_organizational_units_for_parent":
            ous = {"r-1": [{"Id": "ou-gov", "Name": "Gov"}]}
            return Paginator(lambda ParentId: [{"OrganizationalUnits": ous.get(ParentId, [])}])
        if op == "list_tags_for_resource":
            return Paginator(lambda ResourceId: [{"Tags": self.tags.get(ResourceId, [])}])
        raise AssertionError(op)

    def create_account(self, **kwargs):          # must never be reachable
        raise AssertionError("write call leaked through")


class FakeSecurityHub:
    def __init__(self):
        self.filters = []

    def describe_hub(self):
        return {}

    def get_paginator(self, op):
        assert op == "get_findings"

        def pages(Filters, PaginationConfig):
            self.filters.append(Filters)
            return [{"Findings": [
                {"AwsAccountId": "111111111111", "Compliance": {
                    "SecurityControlId": "Inspector.1", "Status": "FAILED",
                    "RelatedRequirements": ["NIST.800-53.r5 SI-2"]}},
                {"AwsAccountId": "111111111111", "Compliance": {
                    "SecurityControlId": "Inspector.1", "Status": "FAILED",
                    "RelatedRequirements": ["NIST.800-53.r5 RA-5"]}},
                {"AwsAccountId": "222222222222", "Compliance": {"SecurityControlId": "S3.1"}},
            ]}]
        return Paginator(pages)


class FakeConfig:
    def describe_configuration_aggregators(self, **kwargs):
        return {}

    def describe_aggregate_compliance_by_config_rules(self, **kwargs):
        if "NextToken" not in kwargs:
            return {"AggregateComplianceByConfigRules": [
                {"ConfigRuleName": "cloudtrail-enabled", "AccountId": "111111111111"}],
                "NextToken": "page2"}
        return {"AggregateComplianceByConfigRules": [
            {"ConfigRuleName": "s3-public-read", "AccountId": "333333333333"}]}

    def get_aggregate_discovered_resource_counts(self, **kwargs):
        return {"GroupedResourceCounts": [{"GroupName": "AWS::S3::Bucket", "ResourceCount": 14}]}


def adapter():
    clients = {"organizations": FakeOrganizations(), "securityhub": FakeSecurityHub(),
               "config": FakeConfig()}
    return AwsAdapter(clients.__getitem__, config_aggregator="org-agg"), clients


def test_scopes_tags_and_hierarchy():
    a, _ = adapter()
    scopes = {s.id: s for s in a.scopes()}
    assert scopes["aws:111111111111"].parent_id == "aws:ou-gov"
    assert "aws:999999999999" not in scopes                 # suspended accounts skipped
    [acct] = resolve(list(scopes.values())).in_scope
    assert set(acct.frameworks) == {"fedramp-rev5-c"} and acct.owner == "gov-team"


def test_facts_from_security_hub_and_config():
    a, clients = adapter()
    facts = a.facts(["aws:111111111111"])
    hub = [f for f in facts if f.kind == "securityhub_control"]
    assert len(hub) == 1 and hub[0].count == 2
    assert hub[0].related == ("NIST.800-53.r5 RA-5", "NIST.800-53.r5 SI-2")
    rules = [f.ref for f in facts if f.kind == "config_rule"]
    assert rules == ["cloudtrail-enabled"]                     # other accounts filtered out
    counts = [f for f in facts if f.kind == "resource_type"]
    assert counts[0].count == 14
    sent = clients["securityhub"].filters[0]["AwsAccountId"]
    assert sent == [{"Value": "111111111111", "Comparison": "EQUALS"}]


def test_security_hub_account_filter_is_batched():
    a, clients = adapter()
    a.facts([f"aws:{n:012d}" for n in range(45)])
    assert [len(f["AwsAccountId"]) for f in clients["securityhub"].filters] == [20, 20, 5]


def test_doctor_is_clean_with_healthy_services():
    a, _ = adapter()
    assert a.doctor() == []


def test_read_only_guard_blocks_writes_and_data_reads():
    guarded = ReadOnlyClient(FakeOrganizations())
    with pytest.raises(WriteBlocked):
        guarded.create_account(AccountName="x")
    for name in ("delete_bucket", "put_object", "tag_resource", "get_secret_value",
                 "get_object"):
        with pytest.raises(WriteBlocked):
            getattr(guarded, name)
    with pytest.raises(WriteBlocked):
        guarded.get_paginator("get_object")
    assert guarded.list_roots()["Roots"][0]["Id"] == "r-1"
