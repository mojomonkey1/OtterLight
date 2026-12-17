"""A local, append-only snapshot store with a hash chain.

Each snapshot file records the SHA-256 of the snapshot before it. If anyone edits or
deletes an old snapshot to hide a change, `verify()` notices. In the cloud this same
interface sits on top of immutable object storage (S3 Object Lock, Azure immutable blobs,
GCS bucket lock); locally it's a folder.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from .models import NormalizedDoc

SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


def canonical_json(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class SnapshotStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _dir(self, framework: str) -> Path:
        # Framework IDs become folder names, so keep them boring.
        if not SAFE_NAME.match(framework):
            raise ValueError(f"unsafe framework id: {framework!r}")
        return self.root / framework

    def _files(self, framework: str) -> list[Path]:
        d = self._dir(framework)
        return sorted(d.glob("*.json")) if d.exists() else []

    def latest(self, framework: str) -> NormalizedDoc | None:
        files = self._files(framework)
        if not files:
            return None
        record = json.loads(files[-1].read_text(encoding="utf-8"))
        return NormalizedDoc.model_validate(record["doc"])

    def previous_and_latest(self, framework: str) -> tuple[NormalizedDoc | None,
                                                           NormalizedDoc | None]:
        """The last two snapshots, oldest first. Used to report the most recent changes."""
        files = self._files(framework)[-2:]
        docs = [NormalizedDoc.model_validate(json.loads(f.read_text(encoding="utf-8"))["doc"])
                for f in files]
        if not docs:
            return None, None
        return (docs[0], docs[1]) if len(docs) == 2 else (None, docs[0])

    def save(self, doc: NormalizedDoc) -> Path:
        files = self._files(doc.framework)
        prev_hash = self._file_hash(files[-1]) if files else ""
        record = {"prev_hash": prev_hash, "doc": doc.model_dump(mode="json")}
        body = canonical_json(record)
        digest = hashlib.sha256(body).hexdigest()
        d = self._dir(doc.framework)
        d.mkdir(parents=True, exist_ok=True)
        stamp = doc.retrieved_at.replace(":", "").replace("-", "")
        path = d / f"{len(files):06d}-{stamp}-{digest[:12]}.json"
        # "x" mode: never overwrite an existing snapshot.
        with open(path, "xb") as fh:
            fh.write(body)
        os.chmod(path, 0o444)
        return path

    def verify(self, framework: str) -> list[str]:
        """Return a list of problems. An empty list means the chain is intact."""
        problems: list[str] = []
        prev = ""
        for i, path in enumerate(self._files(framework)):
            if not path.name.startswith(f"{i:06d}-"):
                problems.append(f"{path.name}: sequence gap, expected #{i} (a snapshot is missing)")
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("prev_hash", "") != prev:
                problems.append(f"{path.name}: prev_hash does not match the snapshot before it")
            if not path.name.split("-")[-1].startswith(self._file_hash(path)[:12]):
                problems.append(f"{path.name}: contents changed after it was written")
            prev = self._file_hash(path)
        return problems

    @staticmethod
    def _file_hash(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()
