# tokbudget

Catch prompt changes that silently grow LLM token cost.

`tokbudget` records token counts for your prompt files as a JSON snapshot and
fails CI when a prompt grows beyond a percentage limit. It makes no network
calls, needs no API keys, and has no runtime dependencies beyond the Python
standard library.

## Install

```bash
pip install tokbudget
```

tiktoken is optional. Install it for OpenAI-accurate token counts:

```bash
pip install "tokbudget[tiktoken]"
```

Without tiktoken, `tokbudget` falls back to a character-based heuristic
(see [Token-counting caveats](#token-counting-caveats)).

## Quick start

```bash
# Record a baseline snapshot of your prompt files.
tokbudget snapshot "prompts/**/*.md" -o .tokbudget.json

# Later, after editing prompts, check for regressions against the baseline.
tokbudget check "prompts/**/*.md" --baseline .tokbudget.json --max-increase 10
```

Commit `.tokbudget.json` to your repository. Re-run `snapshot` and commit the
updated file whenever a prompt growth is intentional.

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

- **`tokbudget.counting`** — `count_tokens(text)` returns `(count, method)`.
  It tries `tiktoken`'s `cl100k_base` encoding first (`method="tiktoken"`)
  and falls back to a character-based heuristic (`method="heuristic"`) if
  `tiktoken` isn't installed. The `tiktoken` call lives in its own function
  so tests can force the fallback deterministically.
- **`tokbudget.budget`** — the core logic:
  - `collect(patterns)` expands glob patterns and counts tokens per file.
  - `make_snapshot(patterns)` wraps `collect` with a version tag.
  - `check(baseline, patterns, max_increase_pct)` compares current token
    counts against a baseline and returns a `CheckResult`.
  - `load_snapshot` / `save_snapshot` handle JSON (de)serialization.
- **`tokbudget.cli`** — a thin `argparse`-based wrapper exposing `snapshot`
  and `check` as subcommands, and a `main(argv=None) -> int` entry point.

Data flow: `cli` parses arguments -> `budget` expands patterns and calls
`counting.count_tokens` per file -> results are compared or serialized ->
`cli` prints findings and returns an exit code.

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
      - run: pip install tokbudget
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
