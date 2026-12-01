"""Command-line entrypoint for stratminer.

Wave 1 exposes the subcommand skeleton only: arguments are parsed and the
process exits cleanly. Pipeline implementations land in later waves.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import __version__

COMMANDS = ("ingest", "etl", "mine", "verify", "holdout")


def _not_implemented(args: argparse.Namespace) -> int:
    print(f"[stratminer] '{args.command}' is not implemented yet (Wave 1 scaffold).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stratminer",
        description=(
            "Track 1 Indian NSE cash-equity strategy mining and verification. "
            "Two-stage: fast Tier 1 mining, exact Tier 2 verification."
        ),
    )
    parser.add_argument("--version", action="version", version=f"stratminer {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    ingest = subparsers.add_parser("ingest", help="download immutable raw NSE archives")
    ingest.add_argument("--start", help="first date to ingest (YYYY-MM-DD)")
    ingest.add_argument("--end", help="last date to ingest (YYYY-MM-DD)")
    ingest.add_argument("--raw-dir", help="override the raw archive directory")
    ingest.set_defaults(func=_not_implemented)

    etl = subparsers.add_parser("etl", help="build adjusted panel, masks and features")
    etl.add_argument("--force", action="store_true", help="rebuild from raw archives")
    etl.set_defaults(func=_not_implemented)

    mine = subparsers.add_parser("mine", help="Tier 1 vectorized mining into the registry")
    mine.add_argument("--experiment", help="experiment id or config path")
    mine.add_argument("--profile", default=None, help="cost profile (default: experiment)")
    mine.add_argument("--max-trials", type=int, default=None, help="trial budget")
    mine.set_defaults(func=_not_implemented)

    verify = subparsers.add_parser("verify", help="Tier 2 verification and gates")
    verify.add_argument("--trial-id", required=False, help="trial id to verify")
    verify.add_argument(
        "--profiles",
        nargs="+",
        default=None,
        help="cost profiles (default: experiment verify_cost_profiles)",
    )
    verify.set_defaults(func=_not_implemented)

    holdout = subparsers.add_parser("holdout", help="one-shot frozen holdout evaluation")
    holdout.add_argument("--experiment", help="experiment id or config path")
    holdout.add_argument("--confirm", action="store_true", help="confirm holdout unlock")
    holdout.set_defaults(func=_not_implemented)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
