"""CLI for the common-sense action deriver (testing / spot checks).

Usage:
  .venv/bin/python scripts/extract_action_common_sense.py bowl
  .venv/bin/python scripts/extract_action_common_sense.py bowl --exclude place,pour_s
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from simbench.extract_action_common_sense import derive_common_sense_actions  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("object_name")
    ap.add_argument("--exclude", default="", help="comma-separated actions to exclude")
    ap.add_argument("--dims", default="", help="instance dims in cm, e.g. 32,17,5")
    args = ap.parse_args()
    exclude = {a for a in args.exclude.split(",") if a}
    hints = {"dims_cm": [float(x) for x in args.dims.split(",")]} if args.dims else None
    actions, source = derive_common_sense_actions(args.object_name, exclude, hints=hints)
    print(f"{args.object_name}: {actions}  (source: {source})")


if __name__ == "__main__":
    main()
