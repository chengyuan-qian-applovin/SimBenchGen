"""CLI for the SimBench scene-generation pipeline.

Usage:
  .venv/bin/python scripts/generate_scene.py --list
  .venv/bin/python scripts/generate_scene.py --task taco_15 [--seed 3] [--no-build]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from simbench.db import load_task_db  # noqa: E402
from simbench.pipeline import generate_scene  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", help="task_id, e.g. taco_15")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-build", action="store_true",
                    help="write the spec but skip the Isaac scenegen build")
    ap.add_argument("--list", action="store_true", help="list all tasks")
    args = ap.parse_args()

    if args.list:
        for t in sorted(load_task_db(), key=lambda t: t.task_id):
            print(f"{t.task_id:10} {t.original:35} {t.template}")
        return

    if not args.task:
        ap.error("--task or --list required")
    scene = generate_scene(args.task, seed=args.seed, build=not args.no_build)
    print(f"scene    : {scene}")


if __name__ == "__main__":
    main()
