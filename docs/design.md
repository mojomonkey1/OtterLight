# OtterLight design

The full design doc (architecture, cloud adapters, threat model, milestones) lives here:
https://claude.ai/code/artifact/2b6eeb57-ad64-4ea7-a60d-b199f1282efb

## Decisions so far

| Question | Decision |
| --- | --- |
| Showcase or product? | Showcase. Open source, single-tenant. |
| Which FedRAMP rules? | All: Rev5 and 20x, every class, plus RFCs and notices. |
| ISO | Status only. Customers upload their own clause-to-cloud mapping. |
| First cloud | AWS. Azure and GCP adapters follow. |
| OtterPocket evidence export | Later. |

## Milestone 2 notes (AWS)

* OtterLight reads the org through org-wide views it doesn't have to build: Organizations
  (accounts, OUs, tags), Security Hub as delegated admin, and an optional Config
  aggregator. That needs one read-only role in one account, and none in member accounts.
  (The design doc's per-account role stays an option for orgs without those services.)
* NIST changes also reach FedRAMP accounts, because FedRAMP baselines are built on
  SP 800-53. FedRAMP 20x rules don't hit Rev5 accounts, and class-specific rules only hit
  accounts in that class.

## Milestone 1 notes

* Change detection is deterministic and lives in `otterlight/diff.py`.
* Known renames (FedRAMP Low/Moderate/High -> Class B/C/D) are listed in
  `otterlight/frameworks.py`, each with the reason that appears in the alert.
* FedRAMP sections we don't parse field by field yet (definitions, KSIs, control
  guidance) are fingerprinted as a whole, so any change to them still raises an alert.
* FedRAMP proposals are watched too: RFCs (open and closed), Public Notices and the
  changelog, so alerts can arrive before a rule takes effect.
* Still to do: a first live run to confirm each source's real format (especially the ISO
  page IDs and the FedRAMP RFC page layout).
