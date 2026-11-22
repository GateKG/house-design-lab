"""Command line: `uv run hdl <command>`. Run `uv run hdl --help` for the list of commands."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from . import config


def _cmd_sim_testset(args: argparse.Namespace) -> None:
    from .sim.testset import run_testset

    manifest = run_testset(
        n=args.n,
        seed=args.seed,
        out_dir=args.out,
        workers=args.workers,
        max_villas=args.max_villas,
        retry_failed=args.retry_failed,
    )
    print(json.dumps(manifest, indent=1))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hdl", description="House Design Lab command line.")
    sub = parser.add_subparsers(dest="command", required=True)

    sim = sub.add_parser("sim-testset", help="Simulate the Abu Dhabi villa test set in EnergyPlus (resumable).")
    sim.add_argument("--n", type=int, default=300, help="number of villas to sample (default 300)")
    sim.add_argument("--seed", type=int, default=2026, help="random seed (default 2026)")
    sim.add_argument(
        "--workers",
        type=int,
        default=max(1, (os.cpu_count() or 2) - 4),
        help="simulations run at the same time (default: CPU threads minus 4)",
    )
    sim.add_argument("--out", type=Path, default=config.DATA_DIR / "uae_testset", help="output folder")
    sim.add_argument(
        "--max-villas",
        type=int,
        default=None,
        help="only the first K villas of the same sample (a pilot; results are reused later)",
    )
    sim.add_argument("--retry-failed", action="store_true", help="run failed runs again")
    sim.set_defaults(func=_cmd_sim_testset)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
