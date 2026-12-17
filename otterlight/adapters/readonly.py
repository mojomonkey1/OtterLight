"""A guard that makes cloud SDK clients read-only, in code as well as in IAM.

IAM is the real control: the OtterLight role only has read permissions. This wrapper is
a second, independent layer. If a bug (or a prompt-injected suggestion, later on) ever
tried to call a write API, the call fails here before it leaves the process.
"""

from __future__ import annotations

READ_PREFIXES = ("list_", "describe_", "get_", "search", "can_paginate")
# Reads that return data contents or secrets. OtterLight needs metadata only.
DENIED = {
    "get_object", "get_secret_value", "get_parameter", "get_parameters",
    "get_parameters_by_path", "get_item", "batch_get_item", "get_query_results",
    "get_log_events", "get_records", "get_session_token", "get_credentials_for_identity",
}


class WriteBlocked(PermissionError):
    pass


class ReadOnlyClient:
    def __init__(self, client):
        self._client = client

    def __getattr__(self, name: str):
        if name in DENIED:
            raise WriteBlocked(f"{name} reads data contents; OtterLight only reads metadata")
        if name == "get_paginator":
            return self._paginator
        if not name.startswith(READ_PREFIXES):
            raise WriteBlocked(f"{name} is not a read-only call; OtterLight never writes")
        return getattr(self._client, name)

    def _paginator(self, operation: str):
        if operation in DENIED or not operation.startswith(READ_PREFIXES):
            raise WriteBlocked(f"{operation} is not an allowed read-only call")
        return self._client.get_paginator(operation)
