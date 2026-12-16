"""AWS adapter: Organizations for scopes and tags; Security Hub and Config for facts.

Where it runs: in the organization's management account, or in an account that is a
delegated administrator for Organizations, Security Hub and AWS Config. From there it can
read everything it needs through the org-wide views those services already provide:
  * Organizations: roots, OUs, accounts, and their tags.
  * Security Hub (delegated admin): failing controls per account, with the related
    requirements AWS publishes for each control (e.g. "NIST.800-53.r5 SI-2").
  * AWS Config aggregator: config rule compliance and resource counts per account.
So no role is needed in each member account for Milestone 2. Every client is wrapped in
ReadOnlyClient, and the IAM policy in infra/aws/ grants read-only actions only.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable

from .base import Fact, Scope
from .readonly import ReadOnlyClient

ClientFactory = Callable[[str], object]


def boto3_clients(profile: str | None = None, region: str | None = None) -> ClientFactory:
    import boto3  # imported here so OtterLight works without AWS installed

    session = boto3.Session(profile_name=profile, region_name=region)
    return lambda service: session.client(service)


class AwsAdapter:
    cloud = "aws"

    def __init__(self, clients: ClientFactory, config_aggregator: str = "",
                 use_security_hub: bool = True):
        self._make = clients
        self._clients: dict[str, ReadOnlyClient] = {}
        self.config_aggregator = config_aggregator
        self.use_security_hub = use_security_hub

    def _client(self, service: str) -> ReadOnlyClient:
        if service not in self._clients:
            self._clients[service] = ReadOnlyClient(self._make(service))
        return self._clients[service]

    # --- Scopes -------------------------------------------------------------------------

    def scopes(self) -> list[Scope]:
        org = self._client("organizations")
        out: list[Scope] = []
        for root in org.list_roots()["Roots"]:
            out.append(Scope(id=f"aws:{root['Id']}", cloud="aws", kind="root",
                             name=root.get("Name", "Root"), labels=self._tags(root["Id"])))
            self._walk(root["Id"], out)
        return out

    def _walk(self, parent: str, out: list[Scope], depth: int = 0) -> None:
        if depth > 6:                       # Organizations allows at most 5 OU levels
            return
        org = self._client("organizations")
        for page in org.get_paginator("list_accounts_for_parent").paginate(ParentId=parent):
            for acct in page["Accounts"]:
                state = acct.get("State") or acct.get("Status", "")
                if str(state).upper() not in ("ACTIVE", ""):
                    continue
                out.append(Scope(id=f"aws:{acct['Id']}", cloud="aws", kind="account",
                                 name=acct.get("Name", ""), parent_id=f"aws:{parent}",
                                 labels=self._tags(acct["Id"])))
        for page in org.get_paginator("list_organizational_units_for_parent").paginate(
                ParentId=parent):
            for ou in page["OrganizationalUnits"]:
                out.append(Scope(id=f"aws:{ou['Id']}", cloud="aws", kind="group",
                                 name=ou.get("Name", ""), parent_id=f"aws:{parent}",
                                 labels=self._tags(ou["Id"])))
                self._walk(ou["Id"], out, depth + 1)

    def _tags(self, resource_id: str) -> dict[str, str]:
        org = self._client("organizations")
        tags: dict[str, str] = {}
        for page in org.get_paginator("list_tags_for_resource").paginate(ResourceId=resource_id):
            for tag in page["Tags"]:
                tags[tag["Key"]] = tag["Value"]
        return tags

    # --- Facts --------------------------------------------------------------------------

    def facts(self, account_ids: list[str]) -> list[Fact]:
        wanted = {a.removeprefix("aws:") for a in account_ids}
        if not wanted:
            return []
        out: list[Fact] = []
        if self.use_security_hub:
            out.extend(self._security_hub(wanted))
        if self.config_aggregator:
            out.extend(self._config(wanted))
        return out

    def _security_hub(self, accounts: set[str]) -> list[Fact]:
        hub = self._client("securityhub")
        counts: Counter = Counter()
        related: dict[tuple[str, str], tuple[str, ...]] = {}
        ordered = sorted(accounts)
        # Security Hub caps the number of values in one filter, so ask in batches of 20.
        batches = [ordered[i:i + 20] for i in range(0, len(ordered), 20)]
        pages = (
            page
            for batch in batches
            for page in hub.get_paginator("get_findings").paginate(
                Filters={
                    "RecordState": [{"Value": "ACTIVE", "Comparison": "EQUALS"}],
                    "ComplianceStatus": [{"Value": "FAILED", "Comparison": "EQUALS"}],
                    "AwsAccountId": [{"Value": a, "Comparison": "EQUALS"} for a in batch],
                },
                PaginationConfig={"PageSize": 100})
        )
        for page in pages:
            for finding in page["Findings"]:
                compliance = finding.get("Compliance") or {}
                control = compliance.get("SecurityControlId")
                account = finding.get("AwsAccountId")
                if not control or account not in accounts:
                    continue
                key = (account, control)
                counts[key] += 1
                related[key] = tuple(sorted(set(related.get(key, ())) |
                                            set(compliance.get("RelatedRequirements") or [])))
        return [Fact(scope_id=f"aws:{acct}", kind="securityhub_control", ref=control,
                     status="FAILED", count=n, related=related[(acct, control)])
                for (acct, control), n in sorted(counts.items())]

    def _config(self, accounts: set[str]) -> list[Fact]:
        cfg = self._client("config")
        out: list[Fact] = []
        cursor = None                      # Config's NextToken for the next page
        while True:
            kwargs = {"ConfigurationAggregatorName": self.config_aggregator,
                      "Filters": {"ComplianceType": "NON_COMPLIANT"}, "Limit": 1000}
            if cursor:
                kwargs["NextToken"] = cursor
            page = cfg.describe_aggregate_compliance_by_config_rules(**kwargs)
            for rule in page.get("AggregateComplianceByConfigRules", []):
                if rule.get("AccountId") in accounts:
                    out.append(Fact(scope_id=f"aws:{rule['AccountId']}", kind="config_rule",
                                    ref=rule["ConfigRuleName"], status="NON_COMPLIANT"))
            cursor = page.get("NextToken")
            if not cursor:
                break
        for account in sorted(accounts):
            page = cfg.get_aggregate_discovered_resource_counts(
                ConfigurationAggregatorName=self.config_aggregator,
                Filters={"AccountId": account}, GroupByKey="RESOURCE_TYPE")
            for group in page.get("GroupedResourceCounts", []):
                out.append(Fact(scope_id=f"aws:{account}", kind="resource_type",
                                ref=group["GroupName"], count=int(group["ResourceCount"])))
        return sorted(set(out), key=lambda f: (f.scope_id, f.kind, f.ref))

    # --- Health -------------------------------------------------------------------------

    def doctor(self) -> list[str]:
        problems = []
        try:
            org = self._client("organizations").describe_organization()["Organization"]
            if org.get("FeatureSet") != "ALL":
                problems.append("Organizations must have all features enabled to read tags")
        except Exception as exc:  # noqa: BLE001 - report every failure, don't crash
            problems.append(f"cannot read AWS Organizations: {exc}")
        if self.use_security_hub:
            try:
                self._client("securityhub").describe_hub()
            except Exception as exc:  # noqa: BLE001
                problems.append(f"Security Hub not readable here (need delegated admin): {exc}")
        if self.config_aggregator:
            try:
                self._client("config").describe_configuration_aggregators(
                    ConfigurationAggregatorNames=[self.config_aggregator])
            except Exception as exc:  # noqa: BLE001
                problems.append(f"Config aggregator {self.config_aggregator!r} not found: {exc}")
        return problems
