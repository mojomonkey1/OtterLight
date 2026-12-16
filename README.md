# OtterLight 🦦💡

**A compliance change radar for your cloud.** OtterLight watches the official sources for
the frameworks you follow (NIST, FedRAMP, HIPAA, ISO) and tells you when something
changes. Soon it will also tell you which of your cloud accounts the change affects and
what you could do about it.

Security is serious, but it doesn't have to be boring. OtterLight does the tedious part
(reading changelogs every week) so GRC people can spend their time on judgment.

> **Status:** Milestone 2 of 4 (AWS accounts and impact matching). Open source showcase, not a
> commercial product. See the [design doc](docs/design.md).

## What it does today

| Source | Where the data comes from | What counts as a change |
| --- | --- | --- |
| NIST SP 800-53 Rev 5 | NIST's official OSCAL catalog (JSON) | Controls added, withdrawn, reworded, or with new parameters |
| FedRAMP | The Consolidated Rules file (FedRAMP says it's authoritative) + the legacy Rev5 baseline | New or changed rules on every track and class, KSIs, renames like Moderate → Class C |
| FedRAMP (coming) | Public Notices and changelog RSS feeds, the RFC index | New proposed rules (RFCs), RFCs closing, notices of outcomes and planned actions |
| HIPAA (in force) | eCFR API, 45 CFR Parts 160 and 164 | Any section of the regulation text changes |
| HIPAA (coming) | Federal Register API | New proposed or final rules |
| ISO/IEC 27001, 42001 | ISO catalog pages, **status only** | New editions, amendments, review or withdrawal (no ISO text is ever stored) |

Each run saves a snapshot, compares it with the last one, and prints a report like this:

```
## nist-800-53-r5 (5.2.0)
- **added** `SA-24`: New: SA-24 (...)
- **modified** `SI-2`: SI-2 (Flaw Remediation): text changed.
## fedramp (rules v01 (2026-06-24))
- **renamed** `class:c`: baseline:moderate is now class:c. FedRAMP Consolidated Rules
  for 2026 replaced the Moderate impact level with Class C.
```

## Which accounts does a change affect?

Label your AWS accounts or OUs with the frameworks they follow (plain Organizations tags,
e.g. `otterlight-fw-fedramp-rev5-c = in-scope`). OtterLight then matches each change to
the accounts it affects, along with what it already sees there:

```
## modified: `SI-2` (nist-800-53-r5)
- **gov-prod** `aws:111111111111` (FedRAMP rev5 Class C, NIST SP 800-53 Rev 5, owner govcloud-team)
  - related now: `securityhub_control` `Inspector.1` FAILED x3
  - your mapping: SI-2 -> `securityhub_control` `Inspector.1`: Vulnerability scanning evidence
```

* **Inheritance:** a label on an OU covers every account in it; an account can opt out.
* **Unscoped accounts are always reported.** Silent gaps are how audits go wrong.
* **Legacy labels still work but warn.** `fedramp-moderate` maps to `fedramp-rev5-c`.
* **Evidence, not guesses:** Security Hub publishes which NIST 800-53 requirements each
  control relates to, and your own uploaded mapping links any control (including ISO
  clauses) to the checks you use as evidence.
* **Read-only twice over:** a read-only IAM role that also denies data reads, plus a code
  guard that blocks any write call. Setup: [infra/aws/README.md](infra/aws/README.md).

Azure and GCP adapters plug into the same interface (`otterlight/adapters/base.py`).

## Try it in two minutes (no cloud account needed)

```bash
git clone https://github.com/mojomonkey1/OtterLight.git && cd OtterLight
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Replay the saved "before" and "after" fixtures to see a real report
otterlight --store /tmp/ol watch --replay tests/fixtures/before
otterlight --store /tmp/ol watch --replay tests/fixtures/after

# See which made-up accounts those changes affect
otterlight scope  --adapter fixture --fixture tests/fixtures/cloud/aws-org.json
otterlight --store /tmp/ol impact --adapter fixture --fixture tests/fixtures/cloud/aws-org.json \
  --mappings tests/fixtures/cloud/mappings.csv

# Check that no snapshot has been tampered with
otterlight --store /tmp/ol verify

# Watch the real sources (needs internet)
otterlight doctor
otterlight watch --out reports/latest.md
```

## How it's built

* **Plain code finds changes; AI only explains them (Milestone 3).** The differ is
  deterministic, so an alert is always backed by an exact before and after.
* **Machine-readable sources first.** Web pages are read only where no feed exists.
* **Every snapshot is hash-chained.** `otterlight verify` catches edited or deleted history.
* **One fetcher, many guardrails.** HTTPS only, an allowlist of hosts checked on every
  redirect, a size cap, robots.txt, and an honest User-Agent.
* **Untrusted text stays inert.** Source text is escaped before it reaches a report.

```
otterlight/
  fetch.py        the only code that touches the internet
  watchers/       one per source: nist, fedramp, fedramp_updates, ecfr, federal_register, iso
  diff.py         deterministic change records
  store.py        hash-chained snapshot store
  report.py       markdown and JSON reports
  adapters/       cloud adapters: base interface, aws, fixture, read-only guard
  scope/          labels -> frameworks, customer mappings, change -> account impact
  cli.py          otterlight sources | watch | verify | doctor | scope | impact
infra/aws/        read-only role (CloudFormation) and setup guide
tests/
  fixtures/       before/after replays + hostile inputs
```

## Roadmap

1. ✅ **Watchers and diffs.** Gate: replay finds the NIST 5.2.0 controls and the FedRAMP
   Class C rename.
2. ✅ **Cloud adapters, AWS first.** Gate: every change maps to the right labeled accounts
   (fixture org). Next: a run against a real AWS org, then Azure and GCP adapters.
3. **Analysis with Claude** (Bedrock, Microsoft Foundry, or Vertex AI). Tool-less calls,
   schema-validated output, citations checked against the snapshot.
4. **Weekly digest and deploy.** Email digest, Terraform modules, demo run.

## About the fixtures

The files in `tests/fixtures/` follow each source's real format, but the wording inside is
placeholder text written for tests. Control IDs, versions and dates match real events:
NIST SP 800-53 Release 5.2.0 (August 2025) and FedRAMP's Consolidated Rules for 2026.
Regenerate them with `python tests/make_fixtures.py`.

## License

MIT. See [LICENSE](LICENSE).
