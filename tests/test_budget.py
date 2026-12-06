import json

import pytest

from tokbudget import budget


def _fake_count(text):
    """Deterministic stand-in: 1 token per character, method 'heuristic'."""
    return len(text), "heuristic"


@pytest.fixture(autouse=True)
def patched_counter(monkeypatch):
    monkeypatch.setattr(budget, "count_tokens", _fake_count)


def _write(path, n_chars):
    path.write_text("x" * n_chars, encoding="utf-8")


def test_unchanged_prompt_passes(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 100)
    baseline = budget.make_snapshot([str(f)])

    result = budget.check(baseline, [str(f)], max_increase_pct=10)

    assert result.ok
    assert result.regressions == []


def test_growth_beyond_limit_fails(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 100)
    baseline = budget.make_snapshot([str(f)])

    _write(f, 121)  # 21% growth
    result = budget.check(baseline, [str(f)], max_increase_pct=10)

    assert not result.ok
    assert len(result.regressions) == 1
    finding = result.regressions[0]
    assert finding.before == 100
    assert finding.after == 121
    assert finding.change_pct == pytest.approx(21.0)


def test_growth_exactly_at_limit_passes(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 100)
    baseline = budget.make_snapshot([str(f)])

    _write(f, 110)  # exactly 10% growth
    result = budget.check(baseline, [str(f)], max_increase_pct=10)

    assert result.ok


def test_decreases_never_fail(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 100)
    baseline = budget.make_snapshot([str(f)])

    _write(f, 1)  # huge decrease
    result = budget.check(baseline, [str(f)], max_increase_pct=10)

    assert result.ok


def test_zero_baseline_does_not_divide_by_zero(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 0)
    baseline = budget.make_snapshot([str(f)])

    _write(f, 5)
    result = budget.check(baseline, [str(f)], max_increase_pct=10)

    assert result.ok
    assert result.regressions == []


def test_new_file_reported_but_not_failed(tmp_path):
    f1 = tmp_path / "prompt1.md"
    _write(f1, 50)
    baseline = budget.make_snapshot([str(f1)])

    f2 = tmp_path / "prompt2.md"
    _write(f2, 50)
    result = budget.check(baseline, [str(f1), str(f2)], max_increase_pct=10)

    assert result.ok
    normalized_new = [p.replace("\\", "/") for p in result.new_files]
    assert str(f2).replace("\\", "/") in normalized_new


def test_removed_file_is_listed(tmp_path):
    f1 = tmp_path / "prompt1.md"
    _write(f1, 50)
    f2 = tmp_path / "prompt2.md"
    _write(f2, 50)
    baseline = budget.make_snapshot([str(f1), str(f2)])

    f2.unlink()
    result = budget.check(baseline, [str(f1), str(f2)], max_increase_pct=10)

    assert result.ok
    normalized_gone = [p.replace("\\", "/") for p in result.removed_files]
    assert str(f2).replace("\\", "/") in normalized_gone


def test_method_mismatch_is_skipped_not_failed(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 100)
    baseline = budget.make_snapshot([str(f)])
    # Corrupt the baseline's recorded method and inflate tokens so that,
    # if the mismatch weren't skipped, this would otherwise be a FAIL.
    baseline["files"][str(f).replace("\\", "/")]["method"] = "tiktoken"

    _write(f, 500)
    result = budget.check(baseline, [str(f)], max_increase_pct=10)

    assert result.ok
    assert result.regressions == []
    normalized_skipped = [p.replace("\\", "/") for p in result.skipped_method_mismatch]
    assert str(f).replace("\\", "/") in normalized_skipped


def test_version_mismatch_raises(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 50)
    baseline = budget.make_snapshot([str(f)])
    baseline["snapshot_version"] = 999

    with pytest.raises(ValueError):
        budget.check(baseline, [str(f)], max_increase_pct=10)


def test_no_matching_files_gives_empty_snapshot(tmp_path):
    snapshot = budget.make_snapshot([str(tmp_path / "does-not-exist-*.md")])

    assert snapshot == {"snapshot_version": budget.SNAPSHOT_VERSION, "files": {}}


def test_snapshot_round_trip_through_disk(tmp_path):
    f = tmp_path / "prompt.md"
    _write(f, 42)
    snapshot = budget.make_snapshot([str(f)])

    out = tmp_path / "snapshot.json"
    budget.save_snapshot(snapshot, str(out))

    assert out.read_text(encoding="utf-8").endswith("\n")
    loaded = budget.load_snapshot(str(out))
    assert loaded == snapshot


def test_save_snapshot_is_sorted_and_indented(tmp_path):
    f_b = tmp_path / "b.md"
    f_a = tmp_path / "a.md"
    _write(f_a, 10)
    _write(f_b, 10)
    snapshot = budget.make_snapshot([str(f_a), str(f_b)])

    out = tmp_path / "snapshot.json"
    budget.save_snapshot(snapshot, str(out))
    raw = out.read_text(encoding="utf-8")

    assert raw == json.dumps(snapshot, indent=2, sort_keys=True) + "\n"
