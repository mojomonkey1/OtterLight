"""Command line: `otterlight sources | watch | verify | doctor | scope | impact`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .report import to_json, to_markdown
from .runner import (
    check_config,
    latest_changes,
    live_getter,
    load_config,
    replay_getter,
    run_one,
)
from .scope.impact import match
from .scope.mapping import resolve
from .scope.mappings import MappingError, load_mappings
from .scope.report import impact_json, impact_markdown, scope_markdown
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
    d = sub.add_parser("doctor", help="check the config, the snapshot folder and (optionally) a cloud")
    _cloud_args(d, required=False)

    s = sub.add_parser("scope", help="show which frameworks apply to which cloud accounts")
    _cloud_args(s)
    s.add_argument("--out", help="also write the report to this file")

    i = sub.add_parser("impact", help="match the latest framework changes to your accounts")
    _cloud_args(i)
    i.add_argument("--mappings", help="your clause/control-to-cloud-check mapping (CSV)")
    i.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    i.add_argument("--out", help="also write the report to this file")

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
        if args.adapter:
            problems += [f"{args.adapter}: {p}" for p in _adapter(args).doctor()]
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

    if args.command == "scope":
        report = resolve(_adapter(args).scopes())
        return _emit(scope_markdown(report), args.out, 1 if report.problems else 0)

    if args.command == "impact":
        rows = []
        if args.mappings:
            try:
                rows = load_mappings(Path(args.mappings).read_text(encoding="utf-8"))
            except MappingError as exc:
                print(f"Mapping file rejected: {exc}", file=sys.stderr)
                return 2
        adapter = _adapter(args)
        report = resolve(adapter.scopes())
        facts = adapter.facts([a.scope.id for a in report.in_scope])
        impacts = match(latest_changes(config, store), report, facts, rows)
        text = impact_json(impacts) if args.json else impact_markdown(impacts, report)
        return _emit(text, args.out, 0)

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


def _cloud_args(p: argparse.ArgumentParser, required: bool = True) -> None:
    p.add_argument("--adapter", choices=["aws", "fixture"], required=required,
                   help="where to read accounts from")
    p.add_argument("--fixture", help="saved scopes and facts (JSON) for --adapter fixture")
    p.add_argument("--aws-profile", help="AWS named profile (default: the usual AWS chain)")
    p.add_argument("--aws-region", help="AWS region for Security Hub and Config")
    p.add_argument("--config-aggregator", default="",
                   help="AWS Config aggregator name (optional)")
    p.add_argument("--no-security-hub", action="store_true",
                   help="don't read Security Hub findings")


def _adapter(args):
    if args.adapter == "fixture":
        from .adapters.fixture import FixtureAdapter
        if not args.fixture:
            raise SystemExit("--adapter fixture needs --fixture FILE")
        return FixtureAdapter(args.fixture)
    from .adapters.aws import AwsAdapter, boto3_clients
    return AwsAdapter(boto3_clients(args.aws_profile, args.aws_region),
                      config_aggregator=args.config_aggregator,
                      use_security_hub=not args.no_security_hub)


def _emit(text: str, out: str | None, code: int) -> int:
    print(text)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
