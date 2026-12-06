"""Command-line interface for tokbudget."""

import argparse
import sys

from tokbudget.budget import check, load_snapshot, make_snapshot, save_snapshot


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="tokbudget",
        description="Catch prompt changes that silently grow LLM token cost.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    snapshot_parser = subparsers.add_parser(
        "snapshot", help="Record token counts for prompt files to a JSON snapshot."
    )
    snapshot_parser.add_argument("patterns", nargs="+", metavar="PATTERN")
    snapshot_parser.add_argument("-o", "--output", required=True, metavar="FILE")

    check_parser = subparsers.add_parser(
        "check", help="Check prompt files against a baseline snapshot."
    )
    check_parser.add_argument("patterns", nargs="+", metavar="PATTERN")
    check_parser.add_argument("--baseline", required=True, metavar="FILE")
    check_parser.add_argument(
        "--max-increase", type=float, default=10, metavar="PCT"
    )

    return parser


def _run_snapshot(args):
    snapshot = make_snapshot(args.patterns)
    save_snapshot(snapshot, args.output)
    print(f"recorded {len(snapshot['files'])} prompt file(s) to {args.output}")
    return 0


def _run_check(args):
    baseline = load_snapshot(args.baseline)
    result = check(baseline, args.patterns, args.max_increase)

    for finding in result.regressions:
        print(
            f"FAIL {finding.path}: {finding.before} -> {finding.after} "
            f"({finding.change_pct:+.1f}%)"
        )
    for path in result.new_files:
        print(f"NEW {path}")
    for path in result.removed_files:
        print(f"GONE {path}")
    for path in result.skipped_method_mismatch:
        print(f"SKIP {path}: counting method mismatch")

    if result.ok:
        print("RESULT: PASS")
        return 0
    else:
        print(f"RESULT: FAIL ({len(result.regressions)} regression(s))")
        return 1


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "snapshot":
        return _run_snapshot(args)
    elif args.command == "check":
        return _run_check(args)

    parser.error("no command specified")
    return 2


if __name__ == "__main__":
    sys.exit(main())
