"""Populate the SimBench databases from TACO — runnable from scratch.

Meshes are NOT reprocessed: assets point at the already-uploaded GCS USDs.
Everything else (tasks, per-asset actions with provenance) is rebuilt.

Pipeline:
  1. ensure the deterministic index exists (scripts/index_taco.py)
  2. TASKS   — one gpt call per triplet (skills/task_extraction.md);
               TaskDB.add_task() each, then dedupe()
  3. CLIP ACTIONS — deterministic, PER MESH: each mesh inherits the derived
               slot action of every (triplet, role) it appears in, with
               source "taco_<clip>" (one representative clip per
               (mesh, triplet): the first, sorted, of that mesh's own
               appearances — the cited clip really contains this mesh)
  4. ASSETS  — AssetDB.add_asset(asset, exclude_actions=<its clip actions>,
               hints={"dims_cm": ...}): an asset arriving without actions
               triggers the common-sense LLM, which derives exactly 3 actions
               distinct from the clip-derived ones, informed by the
               instance's real dimensions (source "common_sense_<model>");
               then add_asset_action() for every clip-derived (action, source)
  5. report  — db/asset_action_table.json (human-readable, with sources)

Usage: .venv/bin/python scripts/populate_taco.py [--limit N]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from simbench.db import (  # noqa: E402
    ACTION_RE, DEFAULT_ASSET_DB, DEFAULT_TASK_DB, Asset, Task,
    load_asset_db, load_task_db,
)
from simbench.llm import call_skill  # noqa: E402

ROOT = Path(__file__).parent.parent
INDEX_PATH = ROOT / "data/taco/taco_index.json"
CATALOG_PATH = Path("~/sim_benchmark/assets/objects/taco/taco_catalog.json").expanduser()
GCS_PREFIX = "gs://foundational-research/AssetDB/TACO_Dataset_V1"
DATASET = "taco"


# ---------------------------------------------------------------- utilities

def call_with_retry(skill: str, payload: dict, retries: int = 3) -> dict:
    for attempt in range(retries):
        try:
            return call_skill(skill, payload)
        except Exception as e:  # noqa: BLE001 - retry any transient API error
            if attempt == retries - 1:
                raise
            print(f"  retry {attempt + 1} after error: {e}", flush=True)
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def load_index() -> dict:
    if not INDEX_PATH.exists():
        print("index missing; running scripts/index_taco.py", flush=True)
        subprocess.run([sys.executable, str(ROOT / "scripts/index_taco.py")], check=True)
    return json.loads(INDEX_PATH.read_text())


def load_dims() -> dict[str, list[float]]:
    """mesh_id ('045') -> bounding-box dims in cm, from sim_benchmark's catalog.

    Purely informational hints for the common-sense LLM; missing entries are
    tolerated (the hint is simply omitted).
    """
    if not CATALOG_PATH.exists():
        print(f"note: {CATALOG_PATH} missing — deriving without dims hints", flush=True)
        return {}
    catalog = json.loads(CATALOG_PATH.read_text())["objects"]
    return {name.split("_")[1]: [round(x * 100, 1) for x in info["dims"]]
            for name, info in catalog.items()}


# ---------------------------------------------------------------- step 2: tasks

def normalize_action(action: str) -> str:
    """Canonicalize an LLM-emitted action token (snake_case, lowercase)."""
    return action.strip().lower().replace("-", "_").replace(" ", "_")


def extract_tasks(triplets: dict) -> dict[str, dict]:
    """One LLM call per triplet; returns triplet_name -> extraction result.

    Actions are normalized, then validated immediately — a malformed result
    is retried with the error attached, so bad output fails fast on the
    offending triplet instead of poisoning the DB build later.
    """
    results = {}
    for i, (name, info) in enumerate(sorted(triplets.items())):
        payload = {"dataset": DATASET, "original": name, "action": info["action"],
                   "tool": info["tool"], "target": info["target"]}
        for attempt in range(3):
            out = call_with_retry("task_extraction", payload)
            pairs = [(slot, normalize_action(act))
                     for slot, act in out["object_action_pairs"]]
            bad = [a for _, a in pairs if not ACTION_RE.match(a)]
            if ({s for s, _ in pairs} == {"obj_1", "obj_2"} and not bad
                    and "{obj_1}" in out["template"] and "{obj_2}" in out["template"]):
                break
            payload["previous_error"] = (
                f"your last answer was rejected: bad actions {bad} or bad slots/template "
                f"{pairs} / {out['template']!r}. Actions must be snake_case "
                f"'<verb>_s'/'<verb>_o' or 'place'; slots must be obj_1 and obj_2.")
            print(f"  re-asking {name}: {payload['previous_error']}", flush=True)
        else:
            raise ValueError(f"task extraction failed for {name}")
        out["object_action_pairs"] = pairs
        results[name] = out
        print(f"[task {i + 1}/{len(triplets)}] {name} -> {out['template']} {pairs}", flush=True)
    return results


def build_task_db(task_results: dict) -> None:
    task_db = load_task_db()
    for i, (name, out) in enumerate(sorted(task_results.items())):
        task_db.add_task(Task(
            task_id=f"{DATASET}_{i}",
            template=out["template"],
            object_action_pairs=[tuple(p) for p in out["object_action_pairs"]],
            spatial_arrangement=out["spatial_arrangement"],
            dataset=DATASET,
            original=name,
        ))
    removed = task_db.dedupe()
    task_db.save()
    print(f"tasks: {len(task_db)} saved ({removed} duplicates collapsed)", flush=True)


# ------------------------------------------------- step 3: clip-derived actions

def derive_clip_actions(index: dict, task_results: dict) -> dict[str, dict[str, set[str]]]:
    """mesh_id -> action -> set of sources ("taco_<clip>").

    Per (mesh, triplet): the derived slot action for the mesh's role, sourced
    to the first (sorted) clip in which THIS mesh appears for that triplet.
    """
    # (mesh, triplet, role) -> sorted clips of this mesh's own appearances
    appearances: dict[tuple, list[str]] = defaultdict(list)
    for mesh_id, uses in index["mesh_usage"].items():
        for u in uses:
            if u["triplet"] in task_results:
                appearances[(mesh_id, u["triplet"], u["role"])].append(u["clip"])

    clip_actions: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for (mesh_id, triplet, role), clips in appearances.items():
        pairs = dict(task_results[triplet]["object_action_pairs"])
        action = pairs["obj_1"] if role == "tool" else pairs["obj_2"]
        clip_actions[mesh_id][action].add(f"{DATASET}_{sorted(clips)[0]}")
    return clip_actions


# --------------------------------------------------------------- step 4: assets

def build_asset_db(index: dict, clip_actions: dict) -> None:
    asset_db = load_asset_db()
    dims = load_dims()
    per_type_counter: dict[str, int] = defaultdict(int)
    mesh_ids = sorted(index["mesh_types"])

    for i, mesh_id in enumerate(mesh_ids):
        obj_name = index["mesh_types"][mesh_id][0]
        n = per_type_counter[obj_name]
        per_type_counter[obj_name] += 1
        evidence = clip_actions.get(mesh_id, {})
        hints = {"dims_cm": dims[mesh_id]} if mesh_id in dims else None

        asset = asset_db.add_asset(
            Asset(asset_id=f"{DATASET}_{obj_name}_{n}", type=obj_name,
                  path=f"{GCS_PREFIX}/{mesh_id}/{mesh_id}.usdc",
                  dataset=DATASET, original=f"{mesh_id}_cm.obj"),
            exclude_actions=set(evidence), hints=hints,
        )
        for action, sources in sorted(evidence.items()):
            for source in sorted(sources):
                asset_db.add_asset_action(asset.asset_id, action, source)
        print(f"[asset {i + 1}/{len(mesh_ids)}] {asset.asset_id} "
              f"({mesh_id}): {sorted(asset.actions)}", flush=True)

    asset_db.save()
    print(f"assets: {len(asset_db)} saved", flush=True)


def write_report(path: Path) -> None:
    asset_db = load_asset_db()
    table = {a.asset_id: {"type": a.type, "original": a.original,
                          "actions": {act: srcs for act, srcs in sorted(a.actions.items())}}
             for a in sorted(asset_db, key=lambda x: x.asset_id)}
    path.write_text(json.dumps(table, indent=1))
    print(f"report: {path}", flush=True)


# ---------------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="only process first N triplets (for testing)")
    args = ap.parse_args()

    index = load_index()
    triplets = index["triplets"]
    if args.limit:
        triplets = dict(sorted(triplets.items())[: args.limit])

    # from scratch: drop any existing databases
    for db_path in (DEFAULT_ASSET_DB, DEFAULT_TASK_DB):
        if db_path.exists():
            db_path.unlink()
            print(f"removed {db_path}", flush=True)

    task_results = extract_tasks(triplets)
    build_task_db(task_results)

    clip_actions = derive_clip_actions(index, task_results)
    if args.limit:
        print("--limit set: building only assets that appear in the sampled triplets")
        index = {**index, "mesh_types": {
            m: t for m, t in index["mesh_types"].items() if m in clip_actions}}
    build_asset_db(index, clip_actions)
    write_report(ROOT / "db/asset_action_table.json")


if __name__ == "__main__":
    main()
