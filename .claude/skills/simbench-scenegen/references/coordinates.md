# The table frame

All scene coordinates are in metres, world frame, z up. The world origin is on
the floor, not on the table.

## Fixed geometry

Every generated scene has the same table as the hand-authored
`scene/taco_hoi_178_023.usda`, so scenes are interchangeable:

| | value |
| --- | --- |
| table top surface | `z = 0.5421` |
| table slab | 1.2 x 1.2 m, 2 cm thick, centred on `(0, 0)` |
| ground plane | `z = 0`, invisible, only there to catch dropped objects |
| default placement bounds | `x, y` in `[-0.45, 0.45]` |

The placement bounds are the table inset by 15 cm so nothing balances on the
lip. They are **not** a measured robot reach envelope.

An object's `z` is computed for you from its bounding box, so it rests on the
table with 2 mm of clearance. Never put `z` in a spec.

## Where the robot is

The robot stands on the **-y** side, at `(0, -0.58, 1.0)`, rotated to face `+y`.
Both rigs agree on this: `franka_duo`'s torso is at `y = -0.58`, and the clip's
floating wrists sit at `y` around `-0.20` to `-0.29`. The preview camera
(`REFERENCE_EYE = (0, -0.5625, 1.3281)`) is the robot's own eyepoint, so a
render from `scripts/render_scene.py` shows the scene as the robot sees it.

So from the robot's point of view:

| direction | axis |
| --- | --- |
| forward, away from the robot | `+y` |
| back, toward the robot | `-y` |
| the robot's left | `-x` |
| the robot's right | `+x` |

## Predicate directions are in the robot's frame

Every direction the spec can name is the robot's own, so the obvious reading is
the correct one:

| predicate | moves the object | from the robot |
| --- | --- | --- |
| `left-of` | `-x` | to the robot's **left** |
| `right-of` | `+x` | to the robot's **right** |
| `front-of` | `-y` | **nearer**, between the reference and the robot |
| `back-of` | `+y` | **further away**, behind the reference |

"Put the spoon to the left of the bowl", meaning the robot's left, is
`left-of`. In a render, `left-of` moves the object toward the left of frame.

The `facing-*` predicates use the same frame: `facing-right` (0 deg) points an
object along `+x`, `facing-front` (90) along `+y` — the way the robot faces —
`facing-left` (180) along `-x`, and `facing-back` (270) along `-y`.

**Prefer explicit `x` / `y` in `place-on-base` whenever the arrangement matters.**
It is unambiguous and it is what the committed specs do. Use the relative
predicates for loose arrangements where "somewhere beside it" is good enough.

## Reachability

This has not been measured, so treat it as guidance rather than a rule:

- The objects in the captured TACO sequence sit at `y` between `-0.08` and `0.0`
  and `x` between `-0.04` and `0.11`, and both arms reach them.
- The repo's own note on the robot config says the left arm reaches `-x` and the
  right arm reaches `+x`.
- Keep anything the robot must manipulate within roughly 0.25 m of the table
  centre. Put decoy or background objects further out.

If a task needs something at the edge of the table, say so when reporting the
scene, so the user knows reach is unverified there.

## Yaw

Yaw is degrees about `+z`, counter-clockwise seen from above, and is written into
the USDA as a quaternion. `facing-right` is 0 deg, `facing-front` 90,
`facing-left` 180, `facing-back` 270 -- in the robot's frame, the same one the
relative predicates use.

The solver models every footprint as an axis-aligned bounding box, so yaw does
not affect collision checking. A long object rotated 45 deg is reserved the same
space as if it were axis-aligned, which is conservative: it will not overlap
anything, but the layout may be more spread out than necessary.
