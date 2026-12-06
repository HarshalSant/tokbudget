import json

import pytest

from tokbudget import budget
from tokbudget.cli import main


def _fake_count(text):
    return len(text), "heuristic"


@pytest.fixture(autouse=True)
def patched_counter(monkeypatch):
    monkeypatch.setattr(budget, "count_tokens", _fake_count)


def _write(path, n_chars):
    path.write_text("x" * n_chars, encoding="utf-8")


def test_no_subcommand_exits_via_systemexit():
    with pytest.raises(SystemExit):
        main([])


def test_snapshot_command_writes_file_and_prints_count(tmp_path, capsys):
    f = tmp_path / "prompt.md"
    _write(f, 40)
    out = tmp_path / "snap.json"

    code = main(["snapshot", str(f), "-o", str(out)])

    assert code == 0
    captured = capsys.readouterr()
    assert f"recorded 1 prompt file(s) to {out}" in captured.out
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["snapshot_version"] == budget.SNAPSHOT_VERSION


def test_snapshot_then_check_passes(tmp_path, capsys):
    f = tmp_path / "prompt.md"
    _write(f, 100)
    baseline = tmp_path / "baseline.json"
    assert main(["snapshot", str(f), "-o", str(baseline)]) == 0

    code = main(["check", str(f), "--baseline", str(baseline)])

    assert code == 0
    captured = capsys.readouterr()
    assert "RESULT: PASS" in captured.out


def test_snapshot_then_check_fails_on_growth(tmp_path, capsys):
    f = tmp_path / "prompt.md"
    _write(f, 100)
    baseline = tmp_path / "baseline.json"
    assert main(["snapshot", str(f), "-o", str(baseline)]) == 0

    _write(f, 200)  # 100% growth
    code = main(["check", str(f), "--baseline", str(baseline), "--max-increase", "10"])

    assert code == 1
    captured = capsys.readouterr()
    assert "FAIL" in captured.out
    assert "RESULT: FAIL" in captured.out


def test_cli_rejects_bad_baseline_version(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 50)
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps({"snapshot_version": 999, "files": {}}), encoding="utf-8"
    )

    with pytest.raises(ValueError):
        main(["check", str(f), "--baseline", str(baseline)])
