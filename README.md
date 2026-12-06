# tokbudget

Catch prompt changes that silently grow LLM token cost.

`tokbudget` records token counts for your prompt files as a JSON snapshot and
fails CI when a prompt grows beyond a percentage limit. It makes no network
calls, needs no API keys, and has no runtime dependencies beyond the Python
standard library.

## Install

`tokbudget` isn't on PyPI yet — install it directly from this repository:

```bash
pip install git+https://github.com/HarshalSant/tokbudget.git
```

Or clone it and install in editable mode for local development:

```bash
git clone https://github.com/HarshalSant/tokbudget.git
cd tokbudget
pip install -e .
```

tiktoken is optional. Install it alongside for OpenAI-accurate token counts:

```bash
pip install "git+https://github.com/HarshalSant/tokbudget.git#egg=tokbudget[tiktoken]"
# or, from a local clone:
pip install -e ".[tiktoken]"
```

Without tiktoken, `tokbudget` falls back to a character-based heuristic
(see [Token-counting caveats](#token-counting-caveats)). Run `tokbudget
check` to see which method is actually in effect — the `SKIP` line reports
it if the method ever differs from the baseline.

## How to use it

Three steps, start to finish:

**1. Point it at your prompt files and record a baseline.**

```bash
tokbudget snapshot "prompts/**/*.md" -o .tokbudget.json
```

```
recorded 4 prompt file(s) to .tokbudget.json
```

**2. Commit the baseline file.** `.tokbudget.json` is the thing CI will
compare future changes against — treat it like a lockfile.

```bash
git add .tokbudget.json
git commit -m "Add tokbudget baseline"
```

**3. Run `check` in CI (or locally before pushing) on every change.**

```bash
tokbudget check "prompts/**/*.md" --baseline .tokbudget.json --max-increase 10
```

If nobody touched a prompt, or a prompt only shrank, this exits `0`:

```
RESULT: PASS
```

If a prompt grew past the limit, it exits `1` and names the offender:

```
FAIL prompts/system.md: 412 -> 530 (+28.6%)
RESULT: FAIL (1 regression(s))
```

**When the growth is intentional** (you added a real new instruction and
accept the cost), re-run `snapshot` to update the baseline and commit it —
that re-baselines the file so future `check` runs compare against the new,
larger size instead of flagging it forever:

```bash
tokbudget snapshot "prompts/**/*.md" -o .tokbudget.json
git add .tokbudget.json
git commit -m "Re-baseline: prompts/system.md grew intentionally"
```

See [GitHub Actions example](#github-actions-example) below for wiring step
3 into CI so this happens automatically on every pull request.

## Command reference

### `tokbudget snapshot PATTERN... -o FILE`

Expands the glob patterns (recursive `**` supported), counts tokens for every
matched file, and writes a JSON snapshot to `FILE`.

| Flag | Required | Description |
|---|---|---|
| `PATTERN...` | yes | One or more glob patterns, e.g. `"prompts/**/*.md"` |
| `-o`, `--output FILE` | yes | Path to write the snapshot JSON to |

Output: `recorded N prompt file(s) to FILE`

### `tokbudget check PATTERN... --baseline FILE [--max-increase PCT]`

Recomputes token counts for the matched files and compares them against the
baseline snapshot.

| Flag | Required | Description |
|---|---|---|
| `PATTERN...` | yes | One or more glob patterns |
| `--baseline FILE` | yes | Path to a snapshot produced by `snapshot` |
| `--max-increase PCT` | no | Maximum allowed percentage increase (default: `10`) |

Output is one line per finding, followed by a result line:

| Prefix | Meaning |
|---|---|
| `FAIL path: before -> after (+pct%)` | Token count grew by more than `--max-increase` |
| `NEW path` | File exists now but not in the baseline (reported, never fails) |
| `GONE path` | File was in the baseline but no longer matches (reported, never fails) |
| `SKIP path: counting method mismatch` | Baseline and current counting method differ; comparison skipped |
| `RESULT: PASS` | No regressions found |
| `RESULT: FAIL (N regression(s))` | One or more regressions found |

#### Exit codes

| Code | Meaning |
|---|---|
| `0` | No file grew beyond the limit |
| `1` | At least one file grew beyond the limit |

## Architecture

Three modules, each with one job, no module reaching outside its own layer:

```
                 ┌────────────────────┐
  argv  ───────▶ │   tokbudget.cli     │  argparse: "snapshot" / "check"
                 │   main(argv) -> int │  subcommands, prints output,
                 └─────────┬───────────┘  returns the process exit code
                           │ calls
                           ▼
                 ┌────────────────────┐
                 │  tokbudget.budget   │  glob expansion, snapshot build,
                 │  collect()          │  baseline comparison, JSON I/O.
                 │  make_snapshot()    │  Owns every rule in this README's
                 │  check()            │  "Design decisions" section.
                 │  load/save_snapshot │
                 └─────────┬───────────┘
                           │ calls, per matched file
                           ▼
                 ┌────────────────────┐
                 │ tokbudget.counting  │  count_tokens(text)
                 │  count_tokens()     │  -> (count: int, method: str)
                 └────────────────────┘
```

- **`tokbudget.counting`** — the only module that knows how to turn text
  into a number. `count_tokens(text)` returns `(count, method)`. It tries
  `tiktoken`'s `cl100k_base` encoding first (`method="tiktoken"`) and falls
  back to a character-based heuristic (`method="heuristic"`) if `tiktoken`
  isn't importable. The `tiktoken` call lives in its own private function,
  `_count_with_tiktoken`, specifically so tests can monkeypatch *that*
  function to raise `ImportError` and deterministically exercise the
  fallback path without needing to uninstall a real package.

- **`tokbudget.budget`** — the core logic, and the only module with
  business rules in it:
  - `_expand_patterns(patterns)` runs each glob pattern through
    `glob.glob(..., recursive=True)` (so `**` works), filters to regular
    files, de-duplicates across overlapping patterns, and normalizes paths
    to `/`-separators so snapshots are portable across OSes.
  - `collect(patterns)` reads each matched file as UTF-8 and calls
    `count_tokens` (imported as `budget.count_tokens`, which is why tests
    patch it at that name, not in `counting`) to build `{path: {"tokens",
    "method"}}`.
  - `make_snapshot(patterns)` wraps `collect()`'s output with a
    `snapshot_version` tag.
  - `check(baseline, patterns, max_increase_pct)` recomputes current counts
    via `collect()` and diffs them against the baseline's `files`, bucketing
    every path into exactly one of: a `Finding` in `regressions`, `new_files`,
    `removed_files`, or `skipped_method_mismatch`. It raises `ValueError`
    immediately if the baseline's `snapshot_version` doesn't match this
    version of `tokbudget` — stale comparisons never happen silently.
  - `load_snapshot` / `save_snapshot` are the only functions that touch
    disk directly; everything else works on plain dicts, which is what
    makes the whole module testable without a filesystem.

- **`tokbudget.cli`** — a thin `argparse` wrapper around `budget`. It owns
  *zero* business logic: it parses `snapshot`/`check` arguments, calls into
  `budget`, formats each result as one printed line (`FAIL`/`NEW`/`GONE`/
  `SKIP`, then a `RESULT:` line), and maps the outcome to an exit code via
  `main(argv=None) -> int`. Keeping formatting here (not in `budget`) is
  what lets the test suite call `check()` directly and assert on structured
  `Finding` objects instead of parsing printed text.

**Why three layers:** `counting` can be swapped (e.g. a future tokenizer)
without `budget` changing. `budget` can be used as a library — e.g. from a
pre-commit hook or a Python script — without going through the CLI at all.
`cli` can change its flags or output format without touching comparison
logic. Each layer is also independently unit-tested for exactly this reason.

## Snapshot format

```json
{
  "snapshot_version": 1,
  "files": {
    "examples/prompts/summarize.md": {
      "tokens": 87,
      "method": "heuristic"
    }
  }
}
```

- `snapshot_version` is checked on every `check` run; a mismatch raises an
  error rather than silently comparing incompatible data.
- `files` maps each matched file path (`/`-separated, even on Windows) to its
  token count and the counting method used to produce it.
- Snapshots are written with `indent=2`, `sort_keys=True`, and a trailing
  newline, so they diff cleanly in version control.

## Design decisions

- **No network calls, no API keys.** Token counting is either local
  (`tiktoken`) or a simple heuristic — `tokbudget` never calls a model
  provider's API.
- **Percentages, not absolute counts.** A fixed token budget doesn't scale
  across prompts of different sizes; a percentage growth limit does.
  A change exactly equal to `--max-increase` passes; only a change strictly
  greater than the limit fails.
- **Decreases never fail.** Shrinking a prompt is never a regression.
- **A zero-token baseline never counts as a regression.** Division by zero
  is avoided by definition, not by a special-cased error path.
- **New and removed files are informational.** Adding or deleting a prompt
  file isn't a token regression in itself, so `NEW`/`GONE` never affect the
  exit code.
- **A counting-method change is skipped, not failed.** If you add or remove
  `tiktoken` between the baseline and a later run, counts become
  incomparable; `tokbudget` reports that honestly as `SKIP` rather than
  reporting a possibly-bogus percentage change.

## Token-counting caveats

- Without `tiktoken` installed, counts are a rough heuristic
  (`max(1, round(len(text) / 4))`), not an exact token count for any
  specific model.
- With `tiktoken`, `tokbudget` always uses the `cl100k_base` encoding. This
  is a reasonable approximation for many OpenAI models but is not the exact
  encoding used by every provider or every model version.
- `tokbudget` measures the token count of the prompt file's raw text only —
  see [Limits](#limits) for what that does and doesn't capture.

## GitHub Actions example

```yaml
name: tokbudget
on: [pull_request]

jobs:
  check-prompt-budget:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install git+https://github.com/HarshalSant/tokbudget.git
      - run: tokbudget check "prompts/**/*.md" --baseline .tokbudget.json --max-increase 10
```

## Testing

```bash
pip install -e ".[dev]"
pytest
```

## Limits

- Measures the token length of prompt *files* only — it does not account
  for model output tokens, few-shot examples assembled at runtime, or
  provider-side prompt caching.
- Uses a single encoding (`cl100k_base`, or the heuristic) regardless of
  which model or provider the prompt is ultimately sent to; actual token
  counts will vary by model.
- Early release: the snapshot format and CLI may change between minor
  versions until `1.0`.
