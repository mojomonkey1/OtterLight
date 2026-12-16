"""Glue: config -> watcher -> snapshot -> diff -> change records."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from urllib.parse import urlsplit

from .diff import diff
from .fetch import Fetcher
from .models import ChangeRecord, NormalizedDoc
from .store import SAFE_NAME, SnapshotStore
from .watchers import WATCHERS
from .watchers.base import Getter, MissingDocument, Raw


def load_config(path: str | Path | None = None) -> dict:
    if path:
        return tomllib.loads(Path(path).read_text(encoding="utf-8"))
    return tomllib.loads(resources.files("otterlight").joinpath("sources.toml").read_text())


def build_watcher(framework: str, config: dict):
    if not SAFE_NAME.match(framework):
        raise ValueError(f"unsafe framework id: {framework!r}")
    settings = dict(config["sources"][framework])
    kind = settings.pop("watcher")
    return WATCHERS[kind](framework=framework, **settings)


def live_getter(config: dict) -> Getter:
    f = config["fetch"]
    fetcher = Fetcher(
        allowed_hosts=set(f["allowed_hosts"]), user_agent=f["user_agent"],
        timeout_seconds=int(f["timeout_seconds"]), max_bytes=int(f["max_bytes"]),
        respect_robots_txt=bool(f.get("respect_robots_txt", True)),
    )

    def get(name: str, url: str) -> Raw:
        got = fetcher.get(url)
        return Raw(name=name, url=got.url, body=got.body)

    return get


def replay_getter(folder: str | Path) -> Getter:
    """Read saved documents instead of downloading. Used for tests, demos and offline runs."""
    base = Path(folder).resolve()

    def get(name: str, url: str) -> Raw:
        path = (base / name).resolve()
        if path.parent != base:          # no "../" tricks in document names
            raise ValueError(f"unsafe document name: {name!r}")
        if not path.is_file():
            raise MissingDocument(name)
        return Raw(name=name, url=url, body=path.read_bytes())

    return get


@dataclass
class RunResult:
    framework: str
    doc: NormalizedDoc
    changes: list[ChangeRecord]
    snapshot_path: Path | None      # None when nothing changed since the last snapshot


def run_one(framework: str, config: dict, store: SnapshotStore, get: Getter,
            retrieved_at: str | None = None) -> RunResult:
    # Never diff against history that may have been tampered with.
    problems = store.verify(framework)
    if problems:
        raise RuntimeError(f"snapshot history failed verification: {problems[0]}")
    watcher = build_watcher(framework, config)
    when = retrieved_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    raws = watcher.collect(get)
    doc = watcher.parse(raws, when)
    previous = store.latest(framework)
    changes = diff(previous, doc)
    unchanged = previous is not None and not changes and \
        [s.sha256 for s in previous.sources] == [s.sha256 for s in doc.sources]
    path = None if unchanged else store.save(doc)
    return RunResult(framework, doc, changes, path)


def latest_changes(config: dict, store: SnapshotStore) -> dict[str, list[ChangeRecord]]:
    """What changed between the last two snapshots of every source."""
    out = {}
    for name in config["sources"]:
        problems = store.verify(name)
        if problems:
            raise RuntimeError(f"{name}: snapshot history failed verification: {problems[0]}")
        before, after = store.previous_and_latest(name)
        if after is not None:
            out[name] = diff(before, after)
    return out


def check_config(config: dict) -> list[str]:
    """Problems with the config: unknown watchers, or URLs the allowlist would refuse."""
    problems = []
    allowed = set(config["fetch"]["allowed_hosts"])
    for name, settings in config.get("sources", {}).items():
        if not SAFE_NAME.match(name):
            problems.append(f"{name}: source names must be lowercase letters, digits, dashes")
        if settings.get("watcher") not in WATCHERS:
            problems.append(f"{name}: unknown watcher {settings.get('watcher')!r}")
        for value in settings.values():
            for url in value if isinstance(value, list) else [value]:
                if isinstance(url, str) and url.startswith("http"):
                    parts = urlsplit(url)
                    if parts.scheme != "https":
                        problems.append(f"{name}: not HTTPS: {url}")
                    elif parts.hostname not in allowed:
                        problems.append(f"{name}: host not on allowlist: {parts.hostname}")
    return problems
