# SimBench

A queryable **asset database** + **task dataset** built from hand-object-interaction
(HOI) datasets, feeding Isaac Sim scene generation via
[`~/sim_benchmark`](../sim_benchmark). Design doc: [`simbench design.md`](simbench%20design.md).

Currently populated from **TACO**: 162 assets (20 types) and 34 deduplicated
task templates.

---

## 1. How to use this repo

The consumer workflow: **select a task template → search assets by action →
pick objects → generate a scene.**

```bash
# list all task templates
.venv/bin/python scripts/generate_scene.py --list

# full pipeline for one task: search the asset DB for objects whose action
# lists match the template's blanks, pick one per slot (seeded random),
# write a scenegen spec, and build the Isaac scene
.venv/bin/python scripts/generate_scene.py --task taco_72 --seed 7

# CPU screenshot of the result (works without GPU graphics)
.venv/bin/python scripts/preview_scene_cpu.py ~/sim_benchmark/scene/<name>.usda
```

What happens under the hood (`simbench/pipeline.py`):

1. **Select a task.** `Task.template` is an instruction with `{obj_1}`/`{obj_2}`
   blanks; `Task.object_action_pairs` says which action each blank requires,
   e.g. `[("obj_1", "pour_s"), ("obj_2", "pour_o")]`.
2. **Search objects.** `AssetDB.search_by_action(action)` returns every asset
   whose own action table contains the required action (exact string match;
   actions are per-asset, with provenance). Any returned asset is a valid
   filler — the cut-in task alone matches 30 assets for `cut_s` and 63 for
   `place`.
3. **Pick and generate.** One asset per slot is picked with a seeded RNG,
   mapped to its sim_benchmark catalog name (`045_cm.obj` → `taco_045`), and a
   spec JSON is written with the task's spatial arrangement (`right_of` →
   obj_1 placed right of obj_2). `python -m sim_benchmark.scenegen build`
   turns the spec into `scene/<name>.usda`; sim_benchmark's own asset search
   is skipped because we name exact catalog objects.

Programmatic use:

```python
from simbench.db import load_asset_db, load_task_db
from simbench.pipeline import generate_scene

task = load_task_db().get("taco_19")
candidates = load_asset_db().search_by_action("cut_s")   # all valid obj_1 fillers
scene_path = generate_scene("taco_19", seed=3)           # full pipeline
```

For agents: the `simbench-scenegen` skill (`.claude/skills/simbench-scenegen/`)
wraps this whole workflow, including the manual-spec escape hatch and
hardware-aware preview guidance.

Scene generation requires Isaac Sim 5.x + Isaac Lab at
`/root/RoboLab/.venv/bin/python`. Optional follow-ups from sim_benchmark:
`scripts/settle_scene.py` (contact-accurate rest poses), `scenegen validate`,
`scripts/render_scene.py` (RTX render — needs a GPU with graphics APIs; on
compute-only GPU nodes use our `scripts/preview_scene_cpu.py` instead).

### Databases and conventions

Two pickle files under `db/`, managed by `simbench/db.py`. Actions belong to
**each specific asset** (objects sharing a name can differ enough to support
different actions), and every action keeps its provenance:

- **Asset**: `asset_id` (`taco_brush_0`), `type`, `path` (gs:// USD),
  `dataset`, `original` (source mesh, e.g. `045_cm.obj`), and
  `actions` — a dict mapping each action to its **source list** recording
  how it was generated: `common_sense_<model>` (LLM-derived when the asset
  was added) or `<dataset>_<clip>` (a specific clip **this asset appears
  in**, e.g. `taco_20231020_254`).
- **Task** (in `tasks.pkl`): `task_id`, `template`, `object_action_pairs`,
  `spatial_arrangement` (`""` or `"right_of"`), `dataset`,
  `original` (source triplet, e.g. `(cut, knife, bowl)`).

Search for a template blank is **one step**:
`AssetDB.search_by_action(action)` returns every asset whose own action
table carries the action; the pipeline picks uniformly among them.

Action naming:

- `<verb>_s` — the object is the **subject** performing the verb (knife → `cut_s`).
- `<verb>_o` — the object is **directly acted upon** (pan → `brush_o`).
- `place` — special case, bare, never suffixed: the object serves as a
  **spatial specification** ("cut *in the bowl*"), not an action participant;
  physically obj_1 just ends up placed on/in it.

---

## 2. How the DB was created

The build pipeline (already run; re-run only to rebuild or extend):

```
TACO dataset (GCS)
   │  scripts/index_taco.py            deterministic scan of Object_Poses
   ▼
data/taco/taco_index.json              mesh→type, mesh→clips, 151 triplets
   │
   ├─ scripts/convert_taco_to_usd.py --workers 48
   │      │   OBJ(cm) → USD(m): CoACD convex-decomposed colliders,
   │      │   RigidBodyAPI, mass = volume × 500 kg/m³   (~5 min for 206 meshes)
   │      ▼
   │  data/taco/usd/<id>/<id>.usd[ac]
   │      │  scripts/upload_assets.py
   │      ▼
   │  gs://foundational-research/AssetDB/TACO_Dataset_V1/
   │
   └─ scripts/populate_taco.py         gpt-5.6-luna judgment calls (~170)
          ▼
      db/assets.pkl + db/tasks.pkl + db/type_action_table.json
```

### Step-by-step, with the code used in each step

**Step 0 — define the DB schema and API.**
Code: `simbench/db.py`.
`Asset` and `Task` dataclasses define the record formats (including the
`dataset` + `original` back-reference fields). `_PickleDB` persists a dict of
records to one pickle file; `AssetDB` and `TaskDB` add `add`, `delete`,
exact-match `search_by_action`, and `TaskDB.dedupe()`. No data is created in
this step — everything later writes through this API.

**Step 1 — download TACO.**
Code: none (two `gsutil` commands, documented here for reproducibility):
```bash
gsutil cp gs://foundational-research/hoi-dataset/TACO_Dataset_Overall/Object_Models.zip \
          gs://foundational-research/hoi-dataset/TACO_Dataset_Overall/Object_Poses.zip data/taco/
python3 -m zipfile -e data/taco/Object_Models.zip data/taco/object_models/
python3 -m zipfile -e data/taco/Object_Poses.zip  data/taco/object_poses/
```
Input: TACO on GCS. Output: 206 meshes (`object_models_released/NNN_cm.obj`,
centimeter units) and 151 triplet directories
(`Object_Poses/(action, tool, target)/<clip>/{tool,target}_<mesh_id>.npy`).

**Step 2 — build the deterministic index.**
Code: `scripts/index_taco.py` (pure filesystem scan, no LLM).
Parses each triplet directory name with a regex, and reads the `.npy`
*filenames* inside each clip folder — `tool_045.npy` means mesh `045` played
the tool role in that clip, so the mesh's type is the triplet's tool word.
Output: `data/taco/taco_index.json` with three maps: `mesh_types`
(mesh → type; 162 meshes referenced, every one maps to exactly one type),
`mesh_usage` (mesh → list of (triplet, clip, role)), and `triplets`
(triplet → action/tool/target + clip list). The pose matrices themselves are
not used — only the naming.

**Step 3 — convert meshes to simulation-ready USD.**
Code: `scripts/convert_taco_to_usd.py` (deterministic; parallel via
`ProcessPoolExecutor`, `--workers 48`).
Per mesh: (1) load the OBJ with `trimesh` and scale ×0.01 (cm → m, baked into
vertices); (2) run CoACD convex decomposition (threshold 0.05) and take the
convex hull of each part as collision geometry; (3) author USD with
`usd-core`: `/Object` Xform with `RigidBodyAPI` + `MassAPI`
(mass = mesh volume × 500 kg/m³; convex-part volume when the mesh isn't
watertight), `/Object/visual` render mesh, `/Object/collisions/part_NN`
convex parts with `CollisionAPI`, `convexHull` approximation and `guide`
purpose (invisible); stage metadata Z-up, meters, kilograms. Output:
`data/taco/usd/<id>/<id>.usda` + `.usdc` for all 206 meshes (~5 min).

**Step 4 — upload the converted assets.**
Code: `scripts/upload_assets.py` (a `gsutil -m rsync -r` wrapper).
Output: `gs://foundational-research/AssetDB/TACO_Dataset_V1/<id>/<id>.usd[ac]`
— 412 files, 1.1 GiB, 206 entries. These gs:// paths are what the asset DB's
`path` field points to.

**Step 5 — populate both DBs (the only LLM-assisted step; runnable from
scratch, meshes untouched).**
Code: `scripts/populate_taco.py`, calling `simbench/llm.py::call_skill()`
(model `gpt-5.6-luna` from `.env`; each call sends one skill file as the
system prompt and one JSON payload, JSON response mode, no caching). The
script first deletes any existing `db/*.pkl`, then runs these sub-steps:

1. **`extract_tasks()`** — one call per triplet (151 total) with
   `skills/task_extraction.md` as the prompt. The model returns the template,
   the slot actions, and the spatial arrangement; actions are normalized to
   snake_case, then slots, template placeholders, and action format are
   validated immediately — a malformed result is re-asked with the specific
   rejection reason (up to 3 attempts) so bad output fails fast on the
   offending triplet. This
   is where the `place` vs `<verb>_o` judgment happens: is the target a true
   action participant (pan being brushed → `brush_o`) or only the location
   where the action happens (bowl in "cut in the bowl" → `place`)? The model
   always sees the original clip name for grounding.
2. **`build_task_db()`** — results become `Task` records added via
   `TaskDB.add_task()` (`original` = triplet name); `TaskDB.dedupe()`
   collapses identical (template, pairs, spatial) groups keeping the
   lowest-id representative → `db/tasks.pkl`.
3. **`derive_clip_actions()`** — deterministic, **per mesh**: from the
   index's `mesh_usage`, every (triplet, role) a mesh appears in contributes
   the triplet's derived slot action to THAT mesh, with source
   `taco_<clip>` (one representative clip per (mesh, triplet): the first,
   sorted, of the mesh's own appearances — the cited clip really contains
   this mesh). Result: mesh → action → source set.
4. **`build_asset_db()`** — one `Asset` per clip-referenced mesh (162) via
   `AssetDB.add_asset(asset, exclude_actions=<its clip actions>,
   hints={"dims_cm": ...})`. An asset arriving without actions triggers
   `simbench/extract_action_common_sense.py`
   (prompt: `skills/action_common_sense.md`), which derives **exactly 3
   common-sense actions for this specific instance** — the model sees the
   asset's real bounding-box dimensions (from sim_benchmark's catalog), so
   two same-name assets of very different size can genuinely differ; it
   reasons step by step, self-verifies, and code re-verifies (count,
   `_s`/`_o`/`place` format, no exclusions violated, no duplicates) with up
   to 3 retries. Sources: `common_sense_gpt-5.6-luna`; the exclusion list
   guarantees the 3 are distinct from the asset's clip-derived actions.
   Then every clip-derived action is attached via
   `add_asset_action(asset_id, action, "taco_<clip>")`.
   `path` = the step-4 gs:// usdc (this is why meshes never need
   reprocessing), `original` = `<id>_cm.obj` → `db/assets.pkl`.
5. **`write_report()`** — `db/asset_action_table.json`, the human-readable
   asset → action → sources table.

Every record is traceable: `Task.original` names the source triplet,
`Asset.original` the source mesh file, every object action carries its
sources, and `dataset` says which corpus a record came from — so a future
dataset (e.g. another HOI corpus) populates the same DBs by repeating
steps 1–5 with a new index script.

## Repository structure

```
simbench/            python package: db.py (DBs), llm.py (OpenAI), pipeline.py (usage)
scripts/             one purpose per file; build scripts (§2) + usage scripts (§1)
skills/              LLM instruction files (prompt + conventions + examples)
db/                  assets.pkl, tasks.pkl, type_action_table.json
data/taco/           downloaded TACO + taco_index.json + converted USD (not committed)
```

## Notes & known limitations

- 206 TACO meshes exist; 162 appear in clip pose data and get DB entries with
  clip-evidenced actions. The other 44 are converted/uploaded but stay out of
  the DB (no evidenced type).
- TACO meshes are untextured; masses are volume×density estimates
  (500 kg/m³), friction left to simulator defaults.
- Action tokens are normalized (snake_case) and format-validated at every
  entry point, which removed the earlier `stir-fry_s`/`stir_fry_s`
  vocabulary drift; task counts still vary a few units between rebuilds
  because LLM phrasings differ run to run and dedupe merges accordingly
  (no caching, by design).
- Clip-evidenced actions are per-mesh: an asset carries a clip-sourced
  action only if that exact mesh appears in such a clip, so some templates
  have fewer candidates than a name-level pooling would give.
- This machine's GPUs are compute-only pass-through (CUDA yes, Vulkan/EGL
  no) — Isaac's RTX renderer cannot run here; use `preview_scene_cpu.py` or a
  graphics-enabled host for renders.
- Reward/verification is out of scope for now (`sim-taskgen` in
  sim_benchmark is the natural next step).
