---
name: simbench-scenegen
description: >
  Generate Isaac Sim scenes from the SimBench task/asset databases. Use when a
  user wants a scene for a SimBench task (task_id like taco_19), wants to know
  which objects can fill a task's blanks, or needs a custom tabletop
  arrangement of TACO objects. Primary path is the automated DB pipeline
  (scripts/generate_scene.py); manual spec authoring is the escape hatch for
  arrangements the task DB does not describe.
license: CC-BY-NC-4.0
compatibility: >
  Requires this repo's db/*.pkl, a sim_benchmark checkout at ~/sim_benchmark,
  and Isaac Sim 5.x + Isaac Lab at /root/RoboLab/.venv/bin/python.
metadata:
  author: adapted from nvidia sim_benchmark sim-scenegen v1.0.0
  version: "1.0.0"
---

# SimBench scene generation

Turn a SimBench task into a `~/sim_benchmark/scene/<name>.usda`. The spec JSON,
object choice, and spatial predicate are produced automatically from the
databases — you do not hand-author specs on the primary path, and you never
write USDA text on any path.

## Primary path: from a task in the DB

```bash
cd /root/sim_assets

# 1. pick a task (40 templates; each lists its required actions)
.venv/bin/python scripts/generate_scene.py --list

# 2. build: searches db/assets.pkl by the template's actions, seeded-picks one
#    asset per blank, writes the spec, runs sim_benchmark's scenegen build
OMNI_KIT_ACCEPT_EULA=YES .venv/bin/python scripts/generate_scene.py --task taco_19 --seed 3
```

Different `--seed` values pick different valid objects for the same task —
that is the intended way to get scene variety. Actions live on each specific
asset (with provenance), so selection is one step: all assets carrying the
slot's action are candidates. To see every candidate for a blank:

```python
from simbench.db import load_asset_db, load_task_db
adb, task = load_asset_db(), load_task_db().get("taco_19")
for slot, action in task.object_action_pairs:
    print(slot, action, [a.asset_id for a in adb.search_by_action(action)])
```

Conventions inherited from the DB: `right_of` means obj_1 is placed to the
robot's right of obj_2 (+x); `place` on obj_2 means it is a location
specifier, so prefer arrangements where obj_1 can end up on/in it.

## Escape hatch: manual spec

For arrangements no task describes (three objects, stacking, specific
meshes), write the spec JSON yourself and build it directly:

```bash
/root/RoboLab/.venv/bin/python -m sim_benchmark.scenegen find bowl      # object lookup
/root/RoboLab/.venv/bin/python -m sim_benchmark.scenegen build scene/_specs/<name>.json
```

Load on demand (copied from sim_benchmark's sim-scenegen skill, which remains
the upstream source of truth for the solver):

- `references/spec_format.md` — every spec field and predicate, with examples
- `references/coordinates.md` — table frame, bounds, robot position

Name SimBench assets by exact catalog object: DB `original` `045_cm.obj` is
catalog `taco_045`.

## After building — settle, validate, preview

```bash
cd ~/sim_benchmark
# contact-accurate rest poses; needed if anything is stacked or contained
/root/RoboLab/.venv/bin/python scripts/settle_scene.py scene/<name>.usda --replace
# payloads resolve + nothing on the floor; run before declaring done
/root/RoboLab/.venv/bin/python -m sim_benchmark.scenegen validate scene/<name>.usda
```

Screenshots — pick by hardware:

- **GPU with graphics APIs** (Vulkan works): RTX render, ~30 s warm:
  `/root/RoboLab/.venv/bin/python scripts/render_scene.py scene/<name>.usda`
- **Compute-only GPU nodes** (this box: CUDA yes, Vulkan/EGL no — RTX cannot
  start; do not retry it): CPU raster with the same reference viewpoint, ~5 s:
  `cd /root/sim_assets && .venv/bin/python scripts/preview_scene_cpu.py ~/sim_benchmark/scene/<name>.usda`

Read the PNG and show it inline before reporting the scene as done.

## Failure modes

- `no asset supports action 'X'`: the task demands an action no asset
  carries (vocabulary drift, e.g. `stir_fry_s` vs `stir-fry_s`) — inspect
  with `search_by_action` and fix the DB entry, not the pipeline.
- Layout errors name the objects that could not be separated: use a different
  `--seed` (smaller objects), or on the manual path spread placements /
  raise `distance`.
- A missing payload is silent in USD — the object is simply absent from
  renders. `scenegen validate` catches it; run it.
