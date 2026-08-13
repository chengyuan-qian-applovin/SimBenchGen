"""Build a deterministic index of the TACO dataset from Object_Poses.

Scans data/taco/object_poses/Object_Poses/(action, tool, target)/<clip>/
{tool,target}_<mesh_id>.npy and emits data/taco/taco_index.json with:

  mesh_types:   mesh_id -> {"types": [..], "roles": {...}}  (types seen for this mesh)
  mesh_usage:   mesh_id -> [{"triplet": "...", "clip": "...", "role": "tool|target"}]
  triplets:     "(action, tool, target)" -> {"action","tool","target","clips":[...]}

Pure filesystem scan; no LLM involved.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

POSES_DIR = Path(__file__).parent.parent / "data/taco/object_poses/Object_Poses"
OUT_PATH = Path(__file__).parent.parent / "data/taco/taco_index.json"

TRIPLET_RE = re.compile(r"^\((?P<action>[^,]+), (?P<tool>[^,]+), (?P<target>[^)]+)\)$")


def main() -> None:
    mesh_types: dict[str, set[str]] = defaultdict(set)
    mesh_usage: dict[str, list[dict]] = defaultdict(list)
    triplets: dict[str, dict] = {}

    for tdir in sorted(POSES_DIR.iterdir()):
        m = TRIPLET_RE.match(tdir.name)
        if not m:
            print(f"skip unrecognized dir: {tdir.name}")
            continue
        action, tool, target = m["action"], m["tool"], m["target"]
        clips = sorted(d.name for d in tdir.iterdir() if d.is_dir())
        triplets[tdir.name] = {"action": action, "tool": tool, "target": target, "clips": clips}

        for clip in clips:
            for npy in (tdir / clip).glob("*.npy"):
                role, mesh_id = npy.stem.split("_")  # "tool_045" -> ("tool", "045")
                obj_type = tool if role == "tool" else target
                mesh_types[mesh_id].add(obj_type)
                mesh_usage[mesh_id].append(
                    {"triplet": tdir.name, "clip": clip, "role": role}
                )

    out = {
        "mesh_types": {k: sorted(v) for k, v in sorted(mesh_types.items())},
        "mesh_usage": dict(sorted(mesh_usage.items())),
        "triplets": triplets,
    }
    OUT_PATH.write_text(json.dumps(out, indent=1))

    multi = {k: v for k, v in out["mesh_types"].items() if len(v) > 1}
    print(f"triplets: {len(triplets)}, meshes referenced: {len(mesh_types)}")
    print(f"meshes with >1 type: {len(multi)}")
    for k, v in list(multi.items())[:10]:
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
