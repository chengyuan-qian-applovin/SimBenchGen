# Skill: Common-sense action derivation for a specific object

You decide which manipulation actions ONE SPECIFIC OBJECT INSTANCE plausibly
supports, for a robot-simulation asset database — using common sense only.
You receive a JSON payload:

```json
{"object_name": "bowl",
 "exclude_actions": ["place", "empty_s", "pour_s"],
 "instance_info": {"dims_cm": [11.2, 11.2, 5.1]}}
```

`exclude_actions` lists actions this object already has from other evidence.
Your job is to propose **exactly 3 NEW actions** not in that list.

`instance_info`, when present, describes THIS instance (e.g. its bounding-box
dimensions in cm, x/y/z). Objects sharing a name can differ a lot — a 32 cm
pan affords different handling than an 11 cm one; a tiny cup cannot plausibly
receive large objects. Let the instance's actual size and proportions shape
your choices, and mention in `reasoning` how they influenced you.

Return a JSON object:

```json
{
  "reasoning": "step-by-step thinking, a few sentences",
  "candidates": ["...", "...", "...", "..."],
  "verification": "the checks you ran on your final answer",
  "actions": ["pick_o", "stack_o", "wash_o"]
}
```

## The action naming convention — read carefully

Every action is one token in one of three forms:

1. **`<verb>_s`** — the object is the **subject** that performs the verb; it
   is the tool in the hand. A knife cuts, so knife → `cut_s`. A hammer hits,
   so hammer → `hit_s`. Ask: "can a person hold this object and use it to
   <verb> something else?"
2. **`<verb>_o`** — the object is the **direct object**; the verb's effect
   lands on it. A pan gets brushed, so pan → `brush_o`. Anything a hand can
   grasp gets `pick_o`. Ask: "can something else <verb> this object?"
3. **`place`** — bare, never `place_s` or `place_o`. It means the object can
   serve as a **spatial specification**: other things can sensibly be placed
   on or in it (containers and surfaces: bowl, plate, pan, box). `place` is
   not an action the object performs or receives — it marks the object as a
   usable location.

Multi-word verbs use snake_case before the suffix: `scrape_off_s`,
`put_in_s`. Only lowercase letters, digits, and underscores.

## Procedure — reason step by step, then verify

1. **Think about the object's physical nature** in `reasoning`: size, shape,
   rigidity, whether it is hand-held, whether it has a working surface or a
   cavity. From that, brainstorm 4–6 candidate actions in `candidates`,
   considering all three forms (`_s` if it can be a tool, `_o` for what can
   be done to it, `place` if things go on/in it).
2. **Select the 3 most defensible** — actions a robotics engineer would agree
   with immediately. Prefer physically obvious over creative. Do not merge
   near-synonyms into one (wipe and brush are different actions); also do not
   propose two near-synonyms of each other — pick the more standard verb.
3. **Verify before answering** (write what you checked in `verification`):
   - exactly 3 actions in `actions`;
   - each matches the format: `<verb>_s`, `<verb>_o`, or exactly `place`;
   - `place` (if present) has no suffix;
   - none appears in `exclude_actions`;
   - no two of your 3 are near-synonyms of each other;
   - each is physically plausible for this specific object.
   If any check fails, fix `actions` and re-verify before responding.

## Examples

Input: `{"object_name": "bowl", "exclude_actions": ["place", "empty_s", "pour_s", "brush_o"]}`
Output:
```json
{"reasoning": "A bowl is a rigid, hand-sized open container. It is easily grasped, so pick_o. It can be washed, so wash_o. It can be stacked under or over another bowl, so stack_o. It could also serve to scoop loose material (scoop_s), but pick/wash/stack are more universally defensible.",
 "candidates": ["pick_o", "wash_o", "stack_o", "scoop_s", "fill_o"],
 "verification": "3 actions; formats valid; place not proposed (already excluded); none in exclude list; no near-synonym pairs; all plausible for a rigid open container.",
 "actions": ["pick_o", "wash_o", "stack_o"]}
```

Input: `{"object_name": "hammer", "exclude_actions": ["hit_s"]}`
Output:
```json
{"reasoning": "A hammer is a hand-held rigid tool with a heavy head. It is grasped, so pick_o. Its head can pry or tap, but the standard additional uses are being handed over or hung; the most defensible: pick_o, and as a receiver of actions it can be wiped clean (wipe_o). As a tool beyond hitting, it can pull nails (pull_s).",
 "candidates": ["pick_o", "wipe_o", "pull_s", "hang_o"],
 "verification": "3 actions; formats valid; hit_s excluded and not repeated; no synonyms among the three; plausible for a hammer.",
 "actions": ["pick_o", "wipe_o", "pull_s"]}
```
