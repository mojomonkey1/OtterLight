# Security

OtterLight will eventually hold read access to whole cloud organizations and feed
internet content to an LLM. It has to pass its own audit, so security is designed in
from Milestone 1.

## Design rules

1. **Whatever reads untrusted text gets no tools and no access. Whatever has access
   never reads untrusted text.**
2. **Read-only, always.** OtterLight never writes to a customer's cloud.
3. **Deterministic first.** Code decides what changed. AI only explains it, and every
   explanation is validated.

## Controls in Milestone 1

| Threat | Control | Test |
| --- | --- | --- |
| Fetching from attacker-controlled hosts | HTTPS-only allowlist, checked on every redirect hop | `test_rejects_*`, `test_follows_redirect_within_allowlist` |
| Oversized responses | Size cap enforced while streaming | `test_size_cap_is_enforced_while_streaming` |
| XXE and entity expansion in XML | lxml parser with entities, DTDs and network off | `test_xml_external_entities_are_not_resolved` |
| Injection through source text into reports | HTML characters become entities, markdown characters are escaped | `test_hostile_text_cannot_inject_markdown` |
| Path traversal through document or framework names | Name checks in the replay reader and the store | `test_replay_blocks_path_traversal`, `test_unsafe_framework_names_are_refused` |
| Tampered or deleted history | Hash-chained, write-once, read-only snapshot files | `test_snapshot_tampering_is_detected`, `test_snapshot_deletion_is_detected` |
| Misconfigured sources | `otterlight doctor` refuses URLs off the allowlist | `test_config_rejects_urls_off_the_allowlist` |
| Scraping where it isn't welcome | robots.txt respected, identifying User-Agent | `test_robots_txt_disallow_is_respected` |
| Copyright | ISO pages yield status only; no standard text is stored | `test_iso_stage_change_is_detected_without_storing_text` |

CI runs pytest, ruff, bandit, pip-audit and gitleaks on every push and pull request.

## Reporting a problem

Please open a private security advisory on GitHub rather than a public issue.
