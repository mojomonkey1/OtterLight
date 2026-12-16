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

## Milestone 1 notes

* Change detection is deterministic and lives in `otterlight/diff.py`.
* Known renames (FedRAMP Low/Moderate/High -> Class B/C/D) are listed in
  `otterlight/frameworks.py`, each with the reason that appears in the alert.
* FedRAMP sections we don't parse field by field yet (definitions, KSIs, control
  guidance) are fingerprinted as a whole, so any change to them still raises an alert.
* Still to do in Milestone 1 follow-ups: FedRAMP RFC and notice tracking, and a first live
  run to confirm each source's real format (especially the ISO page IDs).
