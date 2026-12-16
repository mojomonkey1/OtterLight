import json

from conftest import FIXTURES

from otterlight.cli import main


def test_cli_replay_end_to_end(tmp_path, capsys):
    store = str(tmp_path / "snap")
    assert main(["--store", store, "watch", "--replay", str(FIXTURES / "before"),
                 "--retrieved-at", "2026-01-01T00:00:00Z"]) == 0
    capsys.readouterr()

    out_file = tmp_path / "report.md"
    assert main(["--store", store, "watch", "--replay", str(FIXTURES / "after"),
                 "--retrieved-at", "2026-12-15T00:00:00Z", "--out", str(out_file)]) == 0
    report = capsys.readouterr().out
    assert "**renamed** `class:c`" in report
    assert "**added** `SA-24`" in report
    assert out_file.read_text().strip() == report.strip()

    assert main(["--store", store, "verify"]) == 0


def test_cli_json_output(tmp_path, capsys):
    store = str(tmp_path / "snap")
    main(["--store", store, "watch", "--framework", "nist-800-53-r5",
          "--replay", str(FIXTURES / "before"), "--retrieved-at", "2026-01-01T00:00:00Z"])
    capsys.readouterr()
    main(["--store", store, "watch", "--framework", "nist-800-53-r5", "--json",
          "--replay", str(FIXTURES / "after"), "--retrieved-at", "2026-12-15T00:00:00Z"])
    records = json.loads(capsys.readouterr().out)
    assert {r["item_id"] for r in records} >= {"SA-24", "SI-2(7)", "SA-15(13)"}


def test_one_failing_source_does_not_hide_others(tmp_path, capsys):
    replay = tmp_path / "replay"
    (replay / "nist-800-53-r5").mkdir(parents=True)
    (replay / "nist-800-53-r5" / "catalog.json").write_bytes(
        (FIXTURES / "before" / "nist-800-53-r5" / "catalog.json").read_bytes())
    code = main(["--store", str(tmp_path / "s"), "watch", "--replay", str(replay),
                 "--framework", "nist-800-53-r5", "--framework", "hipaa"])
    out = capsys.readouterr()
    assert code == 1
    assert "nist-800-53-r5" in out.out
    assert "FAILED hipaa" in out.err


def test_doctor_passes(tmp_path):
    assert main(["--store", str(tmp_path / "s"), "doctor"]) == 0
