# Skill: Task extraction from under-specified clip names

You convert an under-specified clip name from a hand-object-interaction dataset
into a structured manipulation task. You receive a JSON payload:

```json
{"dataset": "taco", "original": "(cut, knife, bowl)", "action": "cut", "tool": "knife", "target": "bowl"}
```

`original` is the raw clip/triplet name — always read it to ground your
interpretation. The `tool` is the object held and used by the hand; the
`target` is the second object in the scene.

Return a JSON object:

```json
{
  "template": "use {obj_1} to cut in the {obj_2}",
  "object_action_pairs": [["obj_1", "cut_s"], ["obj_2", "place"]],
  "spatial_arrangement": "right_of",
  "reasoning": "one short sentence"
}
```

## Conventions

1. **obj_1 is the tool, obj_2 is the target.** The template is an imperative
   instruction a robot could follow, phrased naturally around the action verb.
   Keep the action verb of the original name; do not substitute synonyms.
2. **Action suffixes.** `<verb>_s` = the object is the subject performing the
   verb. `<verb>_o` = the object is directly acted upon by the verb. The tool
   is almost always `<verb>_s` (e.g. knife → `cut_s`).
3. **The `place` special case (no suffix, exactly the string "place").**
   Decide whether the target *directly participates* in the action or merely
   *specifies the location* where the action occurs:
   - If the natural phrasing is "<verb> **in/on** the target" and the target
     is not changed or acted on by the verb itself — the target only bounds
     where the action happens — then the target's action is `place`.
     Physically, the outcome for the target is just "obj_1 ends up placed
     on/in it", which is why all such location-specifier roles unify under
     `place`. `place` is a spatial specification, never `place_s`/`place_o`.
   - If the verb's effect lands on the target itself (it is hit, brushed,
     wiped, filled, ...), use `<verb>_o`.
4. **Spatial arrangement.** `"right_of"` whenever two objects are involved
   (meaning: obj_1 is placed to the right of obj_2); `""` for single-object
   tasks.
5. **Multi-word verbs** keep their words in the template but use snake_case in
   the action string (e.g. "pour in some" → `pour_s`; "scrape off" →
   `scrape_off_s`). Choose the shortest action token that keeps the verb's
   meaning distinct.
6. Keep the `reasoning` to one sentence explaining the obj_2 decision.

## Examples

Input: `{"original": "(cut, knife, bowl)", "action": "cut", "tool": "knife", "target": "bowl"}`
Output:
```json
{"template": "use {obj_1} to cut in the {obj_2}",
 "object_action_pairs": [["obj_1", "cut_s"], ["obj_2", "place"]],
 "spatial_arrangement": "right_of",
 "reasoning": "The bowl only specifies where cutting happens; nothing is cut on the bowl itself, so it is a location specifier -> place."}
```

Input: `{"original": "(brush, brush, pan)", "action": "brush", "tool": "brush", "target": "pan"}`
Output:
```json
{"template": "use {obj_1} to brush the {obj_2}",
 "object_action_pairs": [["obj_1", "brush_s"], ["obj_2", "brush_o"]],
 "spatial_arrangement": "right_of",
 "reasoning": "The pan's surface is what gets brushed, so the pan directly receives the action -> brush_o."}
```

Input: `{"original": "(hit, hammer, box)", "action": "hit", "tool": "hammer", "target": "box"}`
Output:
```json
{"template": "use {obj_1} to hit the {obj_2}",
 "object_action_pairs": [["obj_1", "hit_s"], ["obj_2", "hit_o"]],
 "spatial_arrangement": "right_of",
 "reasoning": "The box is struck by the hammer, a direct patient of the verb -> hit_o."}
```

Input: `{"original": "(pour in some, kettle, cup)", "action": "pour in some", "tool": "kettle", "target": "cup"}`
Output:
```json
{"template": "use {obj_1} to pour some contents into the {obj_2}",
 "object_action_pairs": [["obj_1", "pour_s"], ["obj_2", "pour_o"]],
 "spatial_arrangement": "right_of",
 "reasoning": "The cup directly receives the poured contents (it is filled), so it participates in the action -> pour_o."}
```
