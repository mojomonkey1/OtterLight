"""Framework IDs and known renames.

Framework IDs are versioned on purpose ("fedramp-rev5-c", not "FedRAMP Moderate"). When a
publisher renames something, it shows up here as a mapping, and the differ turns it into a
"renamed" alert instead of a silent broken mapping.
"""

from __future__ import annotations

# Old item ID -> (new item ID, why we believe it). The reason ends up in the alert.
ITEM_RENAMES: dict[str, dict[str, tuple[str, str]]] = {
    "fedramp": {
        "baseline:low": (
            "class:b",
            "FedRAMP Consolidated Rules for 2026 replaced the Low impact level with Class B.",
        ),
        "baseline:moderate": (
            "class:c",
            "FedRAMP Consolidated Rules for 2026 replaced the Moderate impact level with Class C.",
        ),
        "baseline:high": (
            "class:d",
            "FedRAMP Consolidated Rules for 2026 replaced the High impact level with Class D.",
        ),
    },
}

# Legacy scope labels customers may still have on their accounts -> current framework ID.
LEGACY_FRAMEWORK_IDS: dict[str, str] = {
    "fedramp-low": "fedramp-rev5-b",
    "fedramp-moderate": "fedramp-rev5-c",
    "fedramp-high": "fedramp-rev5-d",
}
