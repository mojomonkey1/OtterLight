"""Command line: `otterlight sources | watch | verify | doctor`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .report import to_json, to_markdown
from .runner import check_config, live_getter, load_config, replay_getter, run_one
from .store import SnapshotStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="otterlight", description=__doc__)
    parser.add_argument("--version", action="version", version=f"otterlight {__version__}")
    parser.add_argument("--config", help="path to a sources.toml (default: the built-in one)")
    parser.add_argument("--store", default=".otterlight/snapshots",
                        help="snapshot folder (default: .otterlight/snapshots)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("sources", help="list the framework sources OtterLight watches")

    w = sub.add_parser("watch", help="check sources for changes and print a report")
    w.add_argument("--framework", action="append",
                   help="only this source (repeatable). Default: all")
    w.add_argument("--replay", help="read saved documents from DIR/<source>/ instead of the web")
    w.add_argument("--retrieved-at", help=argparse.SUPPRESS)  # fixed timestamps for tests
    w.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    w.add_argument("--out", help="also write the report to this file")

    sub.add_parser("verify", help="check every snapshot hash chain for tampering")
    sub.add_parser("doctor", help="check the config and the snapshot folder")

    args = parser.parse_args(argv)
    config = load_config(args.config)
    store = SnapshotStore(args.store)

    if args.command == "sources":
        for name, settings in config["sources"].items():
            print(f"{name:20} watcher={settings['watcher']}")
        return 0

    if args.command == "doctor":
        problems = check_config(config)
        try:
            Path(args.store).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            problems.append(f"snapshot folder not writable: {exc}")
        for p in problems:
            print(f"PROBLEM: {p}")
        print("OK" if not problems else f"{len(problems)} problem(s)")
        return 0 if not problems else 1

    if args.command == "verify":
        bad = 0
        for name in config["sources"]:
            problems = store.verify(name)
            bad += len(problems)
            for p in problems:
                print(f"{name}: {p}")
        print("All snapshot chains intact." if not bad else f"{bad} problem(s) found.")
        return 0 if not bad else 1

    # watch
    problems = check_config(config)
    if problems:
        for p in problems:
            print(f"PROBLEM: {p}", file=sys.stderr)
        return 1
    names = args.framework or list(config["sources"])
    results, failures = [], []
    for name in names:
        if name not in config["sources"]:
            print(f"unknown source: {name}", file=sys.stderr)
            return 2
        get = replay_getter(Path(args.replay) / name) if args.replay else live_getter(config)
        try:
            results.append(run_one(name, config, store, get, args.retrieved_at))
        except Exception as exc:  # noqa: BLE001 - one broken source must not hide the others
            failures.append(f"{name}: {type(exc).__name__}: {exc}")

    report = to_json(results) if args.json else to_markdown(results)
    if failures and not args.json:
        report += "\n## Sources that failed this run\n\n" + "\n".join(f"- {f}" for f in failures)
    print(report)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
    for f in failures:
        print(f"FAILED {f}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
