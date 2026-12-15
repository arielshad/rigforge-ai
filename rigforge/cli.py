"""Command line: ``rigforge run``, ``rigforge view`` and ``rigforge eval`` (FR-40, FR-47).

Exit codes: 0 READY (or INCOMPLETE with --to-stage), 1 FAILED, 2 NEEDS_REVIEW, 64 usage error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

EX_USAGE = 64


class Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse uses exit code 2, which means NEEDS_REVIEW here
        self.print_usage(sys.stderr)
        self.exit(EX_USAGE, f"{self.prog}: error: {message}\n")


STAGE_CHOICES = [f"S{i}" for i in range(10)]


def build_parser() -> argparse.ArgumentParser:
    p = Parser(prog="rigforge", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True, parser_class=Parser)

    r = sub.add_parser("run", help="run the pipeline on one asset")
    r.add_argument("input", type=Path, help="GLB, FBX or OBJ file (never modified)")
    r.add_argument("--out", type=Path, required=True, help="output directory (everything is written here)")
    r.add_argument("--family", choices=["wheeled", "rotor", "tracked"], help="override family detection")
    r.add_argument("--length-m", type=float, help="real-world overall length in metres")
    r.add_argument("--from-stage", choices=STAGE_CHOICES, help="resume from this stage's predecessor checkpoint")
    r.add_argument("--to-stage", choices=STAGE_CHOICES, help="stop after this stage")
    vlm = r.add_mutually_exclusive_group()
    vlm.add_argument("--no-vlm", action="store_true", help="heuristics only, no model calls (default)")
    vlm.add_argument("--vlm", choices=["none", "replay"], default=None, help="VLM mode")
    r.add_argument("--cassette", type=Path, help="recorded VLM responses for --vlm replay")
    r.add_argument("--vlm-cap", type=int, default=None, help="max VLM calls per asset (default 12)")
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--max-tris", type=int, default=1_000_000)
    r.add_argument("-q", "--quiet", action="store_true")

    v = sub.add_parser("view", help="write an interactive 3D HTML report of a finished run (works offline)")
    v.add_argument("out", type=Path, help="a run's --out directory")
    v.add_argument("--html", type=Path, help="where to write it (default: <out>/viewer.html)")

    e = sub.add_parser("eval", help="run on every case in a directory and score against ground truth")
    e.add_argument("cases", type=Path, help="directory of cases: <case>/truth.json + one input file")
    e.add_argument("--out", type=Path, required=True)
    e.add_argument("--no-vlm", action="store_true", help="accepted for symmetry; eval never calls a VLM")
    e.add_argument("-q", "--quiet", action="store_true")
    return p


def _quiet_blender() -> None:
    import logging

    logging.getLogger("bpy").setLevel(logging.ERROR)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _quiet_blender()
    if args.cmd == "run":
        from rigforge import runner
        from rigforge.vlm import DEFAULT_CAP

        mode = "none" if args.no_vlm or args.vlm is None else args.vlm
        if mode == "replay" and args.cassette is None:
            build_parser().error("--vlm replay needs --cassette")
        opts = runner.Options(
            input=args.input, out=args.out, family=args.family, length_m=args.length_m,
            from_stage=args.from_stage, to_stage=args.to_stage, vlm=mode, cassette=args.cassette,
            vlm_cap=DEFAULT_CAP if args.vlm_cap is None else args.vlm_cap, seed=args.seed,
            max_tris=args.max_tris,
        )
        try:
            rep = runner.run(opts)
        except (runner.ResumeError, ValueError) as e:
            print(f"rigforge: error: {e}", file=sys.stderr)
            return 1
        print(f"{rep['status']}: {rep['message']}  (report: {args.out / 'report.md'})")
        return rep["exit_code"]
    if args.cmd == "view":
        from rigforge import viewer

        if not (args.out / "report.json").is_file():
            print(f"rigforge: error: {args.out} has no report.json (run the pipeline first)", file=sys.stderr)
            return 1
        print(viewer.view(args.out, args.html))
        return 0
    if args.cmd == "eval":
        from rigforge import evaluate

        summary = evaluate.run(args.cases, args.out)
        print(evaluate.summary_line(summary))
        return 0 if summary["qm9_pass"] else 1
    return EX_USAGE


if __name__ == "__main__":
    sys.exit(main())
