"""Snapshotting and checking of prompt token counts."""

import glob
import json
import os
from dataclasses import dataclass, field

from tokbudget.counting import count_tokens

SNAPSHOT_VERSION = 1


def _expand_patterns(patterns):
    """Expand glob patterns (with recursive '**' support) into a sorted,
    de-duplicated list of regular file paths, using '/' separators."""
    paths = set()
    for pattern in patterns:
        for match in glob.glob(pattern, recursive=True):
            if os.path.isfile(match):
                paths.add(match.replace(os.sep, "/"))
    return sorted(paths)


def collect(patterns):
    """Collect token counts for every file matched by patterns.

    Returns {path: {"tokens": n, "method": m}}.
    """
    files = {}
    for path in _expand_patterns(patterns):
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        tokens, method = count_tokens(text)
        files[path] = {"tokens": tokens, "method": method}
    return files


def make_snapshot(patterns):
    return {"snapshot_version": SNAPSHOT_VERSION, "files": collect(patterns)}


def load_snapshot(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_snapshot(snapshot, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, sort_keys=True)
        f.write("\n")


@dataclass
class Finding:
    path: str
    before: int
    after: int
    change_pct: float


@dataclass
class CheckResult:
    regressions: list = field(default_factory=list)
    new_files: list = field(default_factory=list)
    removed_files: list = field(default_factory=list)
    skipped_method_mismatch: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.regressions


def check(baseline, patterns, max_increase_pct=10):
    if baseline.get("snapshot_version") != SNAPSHOT_VERSION:
        raise ValueError(
            "snapshot_version mismatch: baseline has "
            f"{baseline.get('snapshot_version')!r}, expected {SNAPSHOT_VERSION!r}"
        )

    baseline_files = baseline.get("files", {})
    current_files = collect(patterns)

    result = CheckResult()

    for path in sorted(current_files):
        current = current_files[path]
        if path not in baseline_files:
            result.new_files.append(path)
            continue

        before_entry = baseline_files[path]
        if before_entry.get("method") != current["method"]:
            result.skipped_method_mismatch.append(path)
            continue

        before = before_entry["tokens"]
        after = current["tokens"]
        if before == 0:
            continue

        change_pct = (after - before) / before * 100
        if change_pct > max_increase_pct:
            result.regressions.append(Finding(path, before, after, change_pct))

    for path in sorted(baseline_files):
        if path not in current_files:
            result.removed_files.append(path)

    return result
