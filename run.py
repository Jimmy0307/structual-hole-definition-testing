"""One entry point for the whole study.

python run.py raw        rebuild data/annual from three PatentsView files in data/raw (optional, about 5 minutes)
python run.py measure    compute every measure on every window
python run.py verify     compare with the accepted results of the original run
python run.py conclude   recompute every headline number and the hole lists
python run.py all        measure + verify + conclude
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from patent_holes import config


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("raw", "measure", "verify", "conclude", "all"))
    parser.add_argument("--raw-folder", type=Path, default=config.RAW)
    parser.add_argument("--windows", nargs="+", default=config.all_windows(), help="default: all 25")
    parser.add_argument("--workers", type=int, default=4, help="parallel processes; each needs about 1-2 GB")
    parser.add_argument("--full-lists", action="store_true", help="also write the 1.7 million pooled company holes (about 350 MB)")
    args = parser.parse_args()
    unknown = set(args.windows) - set(config.all_windows())
    if unknown:
        parser.error(f"unknown windows: {sorted(unknown)}")
    if args.step == "all" and len(args.windows) < len(config.all_windows()):
        parser.error("--windows works with measure and verify; 'all' always uses the 25 windows that the conclusions need")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    ok = True
    if args.step == "raw":
        from patent_holes import build_annual
        build_annual.build(args.raw_folder)
    if args.step in ("measure", "all"):
        from patent_holes import measure
        measure.run(config.LAYERS, args.windows, args.workers)
    if args.step in ("verify", "all"):
        from patent_holes import verify
        ok &= verify.run(args.windows)
    if args.step in ("conclude", "all"):
        from patent_holes import conclude
        ok &= conclude.run(args.full_lists)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
