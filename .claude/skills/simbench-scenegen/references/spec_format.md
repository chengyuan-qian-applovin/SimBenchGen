# Scene spec format

A spec is JSON with up to five keys. Only `objects` is required.

```json
{
  "name": "spoon_in_bowl",
  "description": "A spoon lying on the table beside a bowl.",
  "objects": [ ... ],
  "predicates": [ ... ],
  "seed": 3
}
```

| key | meaning |
| --- | --- |
| `name` | Output scene stem. `build` writes `scene/<name>.usda` unless `--out` overrides it. |
| `description` | Copied into the USDA as a comment. Write it for a human reading the file later. |
| `objects` | What is in the scene. See below. |
| `predicates` | Where things go. Objects with no predicate are placed somewhere free. |
| `seed` | Seeds the random yaws and jitter. **Always set it**, or the scene changes on every build. |

## objects

Each entry selects one asset and names it in the stage.

```json
{"prim": "bowl", "object": "taco_023"}
{"prim": "spoon", "class": "spoon"}
{"prim": "big_bowl", "class": "bowl", "index": 11}
```

| field | meaning |
| --- | --- |
| `object` | Exact catalog name. Use when a specific mesh matters. |
| `class` | Category; picks a member. Use when any bowl will do. |
| `index` | Which member of the class, ordered smallest first. Defaults to 0. |
| `prim` | Name in the stage, and what task conditions refer to. Defaults to the class name. |

Exactly one of `object` or `class` is required. Duplicate `prim` names are
suffixed automatically (`bowl`, `bowl_2`).

Find valid values with:

```bash
/root/RoboLab/.venv/bin/python -m sim_benchmark.scenegen classes
/root/RoboLab/.venv/bin/python -m sim_benchmark.scenegen find teapot
```

## predicates

Every predicate names its target with `"object": "<prim name>"` -- the `prim`
from the objects list, not the catalog name.

### Placement on the table

```json
{"type": "place-on-base", "object": "bowl", "x": -0.05, "y": -0.08}
```

`x` and `y` are optional; omit both to let the solver choose. **Never pass `z`** --
rest height is computed from the mesh's bounding box.

This is the predicate to reach for by default. Explicit coordinates are
unambiguous, unlike the relative predicates below.

### Relative placement

```json
{"type": "right-of", "object": "brush", "reference": "bowl", "distance": 0.15}
```

Types: `left-of`, `right-of`, `front-of`, `back-of`. `distance` defaults to
0.1 m.

The directions are the robot's own: `left-of` is `-x` (the robot's left),
`right-of` is `+x`, `front-of` is `-y` (nearer the robot), `back-of` is `+y`.
The predicate constrains one axis and copies the other from the reference. See
`coordinates.md`.

### Alignment

```json
{"type": "align-center-lr", "object": "spoon", "reference": "bowl"}
```

Types: `align-left`, `align-right`, `align-front`, `align-back`,
`align-center-lr`, `align-center-fb`. These constrain one axis and leave the
other free, so pair them with a placement predicate.

### Orientation

```json
{"type": "facing-front", "object": "spoon"}
{"type": "random-rot", "object": "brush"}
```

`facing-right` is 0 deg, `facing-front` 90, `facing-left` 180, `facing-back` 270.
`random-rot` picks a yaw from the seed.

An object with no orientation predicate gets a random yaw anyway, so
`random-rot` is only worth writing to make that explicit.

### Stacking and containment

```json
{"type": "place-on", "object": "cup", "support": "plate"}
{"type": "place-in", "objects": ["spoon"], "container": "bowl"}
```

Note that `place-in` takes `objects` as a **list** and uses `container`, while
`place-on` takes a single `object` and uses `support`.

**Both are approximate.** The solver works from bounding boxes, so it has no idea
where a bowl's interior floor actually is; it will leave the object one to three
centimetres off its true contact point. Any scene using these must be settled:

```bash
/root/RoboLab/.venv/bin/python scripts/settle_scene.py scene/<name>.usda --replace
```

## What the build validates

`build` refuses to write a scene when:

- an object name or class is not in the catalog
- a predicate names an object or reference that is not in the scene
- the layout cannot be solved without overlapping footprints
- any object's footprint leaves the placement bounds

The error names the offending entry. Fix the spec, not the generated USDA.

## Worked example: a cluttered table with a stack

```json
{
  "name": "cluttered_stack",
  "description": "A cup stacked on a plate, with a knife and a brush scattered nearby.",
  "objects": [
    {"prim": "plate", "class": "plate"},
    {"prim": "cup", "class": "cup"},
    {"prim": "knife", "class": "knife"},
    {"prim": "brush", "object": "taco_178"}
  ],
  "predicates": [
    {"type": "place-on-base", "object": "plate", "x": -0.10, "y": -0.05},
    {"type": "place-on", "object": "cup", "support": "plate"},
    {"type": "place-on-base", "object": "knife", "x": 0.20, "y": -0.10},
    {"type": "facing-front", "object": "knife"},
    {"type": "place-on-base", "object": "brush", "x": 0.05, "y": 0.25},
    {"type": "random-rot", "object": "brush"}
  ],
  "seed": 11
}
```

Because the cup is stacked, this scene must be settled after building.
