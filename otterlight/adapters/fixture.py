"""A cloud adapter that reads a saved JSON file instead of a real cloud.

Used for tests and demos: anyone can see how OtterLight maps changes to accounts without
an AWS, Azure or GCP account. The file holds the same scopes and facts a real adapter
returns:

    {"cloud": "aws",
     "scopes": [{"id": "aws:r-root", "kind": "root", "name": "Root", "labels": {}}, ...],
     "facts":  [{"scope_id": "aws:111111111111", "kind": "securityhub_control",
                 "ref": "SSM.1", "status": "FAILED", "related": ["NIST.800-53.r5 SI-2"]}]}
"""

from __future__ import annotations

import json
from pathlib import Path

from .base import Fact, Scope


class FixtureAdapter:
    def __init__(self, path: str | Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.cloud = data["cloud"]
        self._scopes = [Scope(cloud=self.cloud, **s) for s in data["scopes"]]
        self._facts = [Fact(**{**f, "related": tuple(f.get("related", []))})
                       for f in data.get("facts", [])]

    def scopes(self) -> list[Scope]:
        return list(self._scopes)

    def facts(self, account_ids: list[str]) -> list[Fact]:
        wanted = set(account_ids)
        return [f for f in self._facts if f.scope_id in wanted]

    def doctor(self) -> list[str]:
        return []
