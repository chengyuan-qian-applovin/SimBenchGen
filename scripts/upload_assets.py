"""Upload converted USD assets to the GCS AssetDB.

Syncs data/taco/usd/ -> gs://foundational-research/AssetDB/TACO_Dataset_V1/
(one folder per mesh id, each holding <id>.usda and <id>.usdc).

Usage: python3 scripts/upload_assets.py [--dry-run]
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

LOCAL = Path(__file__).parent.parent / "data/taco/usd"
REMOTE = "gs://foundational-research/AssetDB/TACO_Dataset_V1"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cmd = ["gsutil", "-m", "rsync", "-r"]
    if args.dry_run:
        cmd.append("-n")
    cmd += [str(LOCAL), REMOTE]
    subprocess.run(cmd, check=True)

    listing = subprocess.run(
        ["gsutil", "ls", f"{REMOTE}/"], check=True, capture_output=True, text=True
    )
    print(f"remote now holds {len(listing.stdout.splitlines())} entries")


if __name__ == "__main__":
    main()
