"""Step 2 pipeline: task template -> matching assets -> generated scene.

Flow (simbench design.md):
  1. select a task from the task DB
  2. fill each template slot with an asset whose action list contains the
     slot's required action (exact match)
  3. hand the chosen objects + spatial arrangement to sim_benchmark's
     scenegen (spec JSON -> `python -m sim_benchmark.scenegen build`)

Asset search happens in OUR db; sim_benchmark's own object search is skipped by
naming exact catalog objects in the spec (asset.original "045_cm.obj" maps to
catalog name "taco_045").
"""

from __future__ import annotations

import json
import random
import re
import subprocess
from pathlib import Path

from .db import Asset, Task, load_asset_db, load_task_db

SIM_BENCHMARK_DIR = Path("~/sim_benchmark").expanduser()
ISAAC_PYTHON = Path("/root/RoboLab/.venv/bin/python")
RIGHT_OF_DISTANCE = 0.15


def catalog_name(asset: Asset) -> str:
    """'045_cm.obj' -> 'taco_045' (sim_benchmark catalog naming)."""
    mesh_id = re.match(r"(\d+)_cm\.obj$", asset.original).group(1)
    return f"taco_{mesh_id}"


def pick_assets(task: Task, seed: int) -> dict[str, Asset]:
    """Choose one asset per template slot by one-step exact action match:
    all assets whose own action table contains the slot's action are
    candidates, and one is picked uniformly (never reusing an asset already
    chosen for another slot)."""
    asset_db = load_asset_db()
    rng = random.Random(seed)
    chosen: dict[str, Asset] = {}
    for slot, action in task.object_action_pairs:
        taken = {a.asset_id for a in chosen.values()}
        candidates = [a for a in asset_db.search_by_action(action)
                      if a.asset_id not in taken]
        if not candidates:
            raise ValueError(f"no asset supports action '{action}' for slot {slot}")
        chosen[slot] = rng.choice(candidates)
    return chosen


def build_spec(task: Task, chosen: dict[str, Asset], seed: int) -> dict:
    prims: dict[str, str] = {}
    for i, (slot, asset) in enumerate(sorted(chosen.items()), start=1):
        name = asset.type
        if name in prims.values():
            name = f"{name}_{i}"
        prims[slot] = name

    objects = [{"prim": prims[slot], "object": catalog_name(asset)}
               for slot, asset in sorted(chosen.items())]

    predicates = []
    if task.spatial_arrangement == "right_of" and "obj_2" in prims:
        predicates.append({
            "type": "right-of",
            "object": prims["obj_1"],
            "reference": prims["obj_2"],
            "distance": RIGHT_OF_DISTANCE,
        })

    instruction = task.template.format(
        **{slot: prims[slot] for slot in prims}
    )
    scene_name = f"{task.task_id}__" + "__".join(
        catalog_name(chosen[s]) for s in sorted(chosen)
    )
    return {
        "name": scene_name,
        "description": instruction,
        "objects": objects,
        "predicates": predicates,
        "seed": seed,
    }


def generate_scene(task_id: str, seed: int = 0, build: bool = True) -> Path:
    """Full pipeline for one task; returns the generated scene path."""
    task = load_task_db().get(task_id)
    chosen = pick_assets(task, seed)
    spec = build_spec(task, chosen, seed)

    spec_path = SIM_BENCHMARK_DIR / "scene/_specs" / f"{spec['name']}.json"
    spec_path.write_text(json.dumps(spec, indent=2))
    print(f"task     : {task.task_id}  ({task.original})")
    for slot, asset in sorted(chosen.items()):
        print(f"{slot:8} : {asset.asset_id}  ({catalog_name(asset)})")
    print(f"instr    : {spec['description']}")
    print(f"spec     : {spec_path}")

    if build:
        subprocess.run(
            [str(ISAAC_PYTHON), "-m", "sim_benchmark.scenegen", "build",
             str(spec_path), "--force"],
            cwd=SIM_BENCHMARK_DIR, check=True,
        )
    return SIM_BENCHMARK_DIR / "scene" / f"{spec['name']}.usda"
