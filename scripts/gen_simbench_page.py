"""Generate the SimBench overview page (docs/simbench_page.html).

Computes all stats live from db/assets.pkl and db/tasks.pkl, so the page
always reflects the current databases. Edit this script (not the HTML output)
and re-run:

    .venv/bin/python scripts/gen_simbench_page.py

then ask Claude to republish docs/simbench_page.html to the existing artifact
URL so the shared link updates in place.
"""

import base64
import html
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from simbench.db import load_asset_db, load_task_db  # noqa: E402


def compute_stats() -> dict:
    adb, tdb = load_asset_db(), load_task_db()
    assets = list(adb.assets.values())
    by_type = Counter(a.type for a in assets)
    # type-level view = union over the type's assets (for the matrix chart)
    type_actions: dict[str, set] = {}
    for a in assets:
        type_actions.setdefault(a.type, set()).update(a.actions)
    type_actions = {t: sorted(acts) for t, acts in type_actions.items()}

    def src_kind(sources):  # "cs", "clip", or "both"
        cs = any(s.startswith("common_sense") for s in sources)
        clip = any(not s.startswith("common_sense") for s in sources)
        return "both" if cs and clip else ("cs" if cs else "clip")

    # per (type, action): aggregate provenance across the type's assets
    provenance: dict[str, dict[str, str]] = {}
    for a in assets:
        for act, srcs in a.actions.items():
            prev = provenance.setdefault(a.type, {}).get(act)
            kind = src_kind(srcs)
            provenance[a.type][act] = kind if prev in (None, kind) else "both"

    action_count = Counter(act for a in assets for act in a.actions)

    def n_candidates(action):
        return len(adb.search_by_action(action))

    tasks = []
    for t in sorted(tdb, key=lambda x: int(x.task_id.split("_")[1])):
        slots = [{"slot": slot, "action": act, "candidates": n_candidates(act)}
                 for slot, act in t.object_action_pairs]
        combos = (slots[0]["candidates"] * max(slots[1]["candidates"] - 1, 0)
                  if len(slots) == 2 else slots[0]["candidates"])
        tasks.append({"id": t.task_id, "template": t.template, "origin": t.original,
                      "slots": slots, "combos": combos})
    return {
        "n_assets": len(adb), "n_tasks": len(tdb),
        "n_raw_tasks": 151,  # triplets before dedupe
        "ex": {a: n_candidates(a) for a in ("cut_s", "place", "pour_s", "pour_o", "screw_s", "screw_o", "stir_s")},
        "assets_by_type": dict(by_type.most_common()),
        "assets_by_action": dict(action_count.most_common()),
        "type_actions": type_actions,
        "provenance": provenance,
        "tasks": tasks,
        "total_combos": sum(t["combos"] for t in tasks),
    }


S = Path(__file__).parent.parent / "docs"
d = compute_stats()


def img_data(name: str) -> str:
    """Embed a docs/ image as a data URI (artifacts must be self-contained)."""
    return "data:image/png;base64," + base64.b64encode((S / name).read_bytes()).decode()

ROLE = {"s": "subject", "o": "object", "p": "place"}


def role_of(action: str) -> str:
    if action == "place":
        return "p"
    return "s" if action.endswith("_s") else "o"


def esc(x) -> str:
    return html.escape(str(x), quote=True)


# ---------- chart fragments (HTML bar rows) ----------

def bar_rows(items, vmax, color_fn, tip_fn, value_fn=None, mono=True):
    rows = []
    for name, val in items:
        pct = 100.0 * val / vmax
        shown = value_fn(name, val) if value_fn else val
        rows.append(
            f'<div class="row" data-tip="{esc(tip_fn(name, val))}">'
            f'<span class="rl{" mono" if mono else ""}">{esc(name)}</span>'
            f'<span class="track"><span class="fill {color_fn(name)}" style="width:{pct:.2f}%"></span></span>'
            f'<span class="rv">{shown}</span></div>'
        )
    return "\n".join(rows)


types_sorted = list(d["assets_by_type"].items())
type_chart = bar_rows(
    types_sorted, max(v for _, v in types_sorted),
    lambda n: "c1",
    lambda n, v: f"{n}: {v} assets · actions: {', '.join(d['type_actions'][n])}",
    mono=False,
)

actions_sorted = list(d["assets_by_action"].items())
KIND_LABEL = {"clip": "clip-evidenced", "cs": "common sense", "both": "clip + common sense"}
def action_tip(name, val):
    provs = [t for t, acts in d["type_actions"].items() if name in acts]
    kinds = Counter(d["provenance"][t][name] for t in provs)
    kind_txt = ", ".join(f"{KIND_LABEL[k]}×{n}" for k, n in kinds.most_common())
    return f"{name}: {val} assets across {len(provs)} types ({', '.join(provs)}) — {kind_txt}"
action_chart = bar_rows(
    actions_sorted, max(v for _, v in actions_sorted),
    lambda n: {"s": "c2", "o": "c1", "p": "c3"}[role_of(n)],
    action_tip,
)

# ---------- matrix ----------
all_actions = [a for a, _ in actions_sorted]
matrix_actions = sorted(all_actions)  # matrix columns sorted by action name
mat_head = "".join(f'<div class="mh"><span>{esc(a)}</span></div>' for a in matrix_actions)
mat_rows = []
for t, _ in types_sorted:
    cells = []
    for a in matrix_actions:
        if a in d["type_actions"][t]:
            kind = KIND_LABEL[d["provenance"][t][a]]
            cells.append(f'<div class="mc dot-{role_of(a)}" data-tip="{esc(t)} supports {esc(a)} ({kind})"></div>')
        else:
            cells.append('<div class="mc"></div>')
    mat_rows.append(f'<div class="mr"><div class="mt">{esc(t)}</div>{"".join(cells)}</div>')
matrix = f'<div class="matrix"><div class="mr"><div class="mt"></div>{mat_head}</div>{"".join(mat_rows)}</div>'

# ---------- table fallbacks ----------
def table(headers, rows):
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    trs = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>'

type_table = table(["type", "assets", "actions"],
                   [(t, v, ", ".join(d["type_actions"][t])) for t, v in types_sorted])
tasks_sorted = sorted(d["tasks"], key=lambda t: -t["combos"])
task_table = table(["task", "template", "obj_1 action (candidates)", "obj_2 action (candidates)", "combinations"],
                   [(t["id"], t["template"],
                     f"{t['slots'][0]['action']} ({t['slots'][0]['candidates']})",
                     f"{t['slots'][1]['action']} ({t['slots'][1]['candidates']})" if len(t["slots"]) > 1 else "—",
                     f"{t['combos']:,}") for t in tasks_sorted])

page = f"""<title>SimBench</title>
<style>
  :root {{
    --bg:#fcfcfb; --surface:#ffffff; --line:#e4e3df;
    --ink:#0b0b0b; --ink2:#52514e; --ink3:#8a887f;
    --c1:#2a78d6; --c2:#eb6834; --c3:#1baf7a; --llm:#4a3aa7;
    --track:#efeeea;
  }}
  @media (prefers-color-scheme: dark) {{
    :root:not([data-theme="light"]) {{
      --bg:#141413; --surface:#1a1a19; --line:#33322f;
      --ink:#ffffff; --ink2:#c3c2b7; --ink3:#8a887f;
      --c1:#3987e5; --c2:#d95926; --c3:#199e70; --llm:#9085e9;
      --track:#262624;
    }}
  }}
  :root[data-theme="dark"] {{
    --bg:#141413; --surface:#1a1a19; --line:#33322f;
    --ink:#ffffff; --ink2:#c3c2b7; --ink3:#8a887f;
    --c1:#3987e5; --c2:#d95926; --c3:#199e70; --llm:#9085e9;
    --track:#262624;
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
    font:15px/1.55 "Seravek","Avenir Next","Segoe UI",Arial,sans-serif; }}
  .mono {{ font-family:ui-monospace,"SF Mono",Menlo,Consolas,monospace; }}
  main {{ max-width:1040px; margin:0 auto; padding:2.6rem 1.4rem 4rem; }}
  h1 {{ font-size:2rem; margin:0 0 .3rem; letter-spacing:-0.01em; }}
  .sub {{ color:var(--ink2); max-width:64ch; margin:0 0 1.6rem; }}
  h2 {{ font-size:1.25rem; margin:2.8rem 0 .4rem; }}
  h2 .no {{ color:var(--c1); font-family:ui-monospace,Menlo,monospace; font-size:.8em; margin-right:.5rem; }}
  p.cap {{ color:var(--ink2); font-size:.9rem; max-width:70ch; margin:.2rem 0 1rem; }}

  .tiles {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:.7rem; margin:1.4rem 0; }}
  .tile {{ background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:.8rem 1rem; }}
  .tile b {{ display:block; font-size:1.7rem; font-variant-numeric:tabular-nums; letter-spacing:-0.01em; }}
  .tile span {{ color:var(--ink2); font-size:.8rem; }}

  figure {{ margin:1rem 0; background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:1rem 1.1rem; overflow-x:auto; }}
  figcaption {{ color:var(--ink2); font-size:.85rem; margin-top:.6rem; }}
  svg {{ max-width:100%; height:auto; display:block; }}

  .chart {{ display:flex; flex-direction:column; gap:3px; min-width:560px; }}
  .row {{ display:grid; grid-template-columns:110px 1fr 58px; align-items:center; gap:.6rem; }}
  .rl {{ font-size:.8rem; color:var(--ink2); text-align:right; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
  .rv {{ font-size:.78rem; color:var(--ink); font-variant-numeric:tabular-nums; }}
  .track {{ background:var(--track); border-radius:4px; height:14px; overflow:hidden; }}
  .fill {{ display:block; height:100%; border-radius:0 4px 4px 0; }}
  .fill.c1 {{ background:var(--c1); }} .fill.c2 {{ background:var(--c2); }} .fill.c3 {{ background:var(--c3); }}
  .legend {{ display:flex; gap:1.1rem; font-size:.8rem; color:var(--ink2); margin:.2rem 0 .6rem; flex-wrap:wrap; }}
  .sw {{ display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:.35rem; vertical-align:-1px; }}

  .matrix {{ display:flex; flex-direction:column; gap:2px; min-width:760px; }}
  .mr {{ display:grid; grid-template-columns:92px repeat({len(all_actions)}, 19px); gap:2px; align-items:end; }}
  .mt {{ font-size:.75rem; color:var(--ink2); text-align:right; padding-right:.4rem; align-self:center; }}
  .mh {{ height:86px; position:relative; }}
  .mh span {{ position:absolute; bottom:2px; left:11px; transform:rotate(-60deg); transform-origin:left bottom;
    font-size:.68rem; color:var(--ink3); white-space:nowrap; font-family:ui-monospace,Menlo,monospace; }}
  .mc {{ width:19px; height:19px; border-radius:5px; background:var(--track); }}
  .mc.dot-s {{ background:var(--c2); }} .mc.dot-o {{ background:var(--c1); }} .mc.dot-p {{ background:var(--c3); }}

  .examples {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:1rem; }}
  .examples img {{ width:100%; height:auto; border-radius:8px; border:1px solid var(--line); display:block; }}
  .examples .ex b {{ font-size:.9rem; }}
  .examples .ex p {{ color:var(--ink2); font-size:.82rem; margin:.35rem 0 0; }}

  details {{ margin:.4rem 0 0; }}
  summary {{ cursor:pointer; color:var(--ink2); font-size:.85rem; }}
  table {{ border-collapse:collapse; font-size:.8rem; margin-top:.5rem; }}
  th, td {{ text-align:left; padding:.25rem .6rem; border-bottom:1px solid var(--line); vertical-align:top; }}
  th {{ color:var(--ink2); font-weight:600; }}

  #tip {{ position:fixed; z-index:10; max-width:360px; background:var(--ink); color:var(--bg);
    font-size:.78rem; line-height:1.45; padding:.45rem .6rem; border-radius:8px; pointer-events:none;
    opacity:0; transition:opacity .08s; }}
</style>

<main>
<h1>SimBench</h1>
<p class="sub">A queryable asset database and task dataset built from the TACO hand-object-interaction dataset, feeding Isaac Sim scene generation.</p>

<h2><span class="no">§1</span>From task template to Isaac scene</h2>
<p class="cap">One concrete run of the usage pipeline (task <span class="mono">taco_19</span>, seed 9). Steps 1–3 are pure lookups in this repo's databases; the dashed box is the single external dependency — sim_benchmark's layout solver, which turns the spec into collision-free object placements.</p>

<figure>
<svg viewBox="0 0 980 240" role="img" aria-label="Usage pipeline: a task template's action slots are matched against the asset database, one asset is picked per slot, a spec is written, and sim_benchmark's scenegen builds the USD scene.">
  <defs><marker id="ar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M0,0 L8,4 L0,8 z" fill="currentColor"/></marker></defs>
  <g fill="none" stroke="currentColor" stroke-width="1.3">
    <rect x="8"   y="52" width="180" height="86" rx="10"/>
    <rect x="256" y="52" width="180" height="86" rx="10"/>
    <rect x="502" y="52" width="150" height="86" rx="10"/>
    <rect x="716" y="52" width="120" height="86" rx="10" stroke-dasharray="6 4"/>
    <rect x="880" y="52" width="92"  height="86" rx="10"/>
    <line x1="188" y1="95" x2="248" y2="95" marker-end="url(#ar)"/>
    <line x1="436" y1="95" x2="494" y2="95" marker-end="url(#ar)"/>
    <line x1="652" y1="95" x2="708" y2="95" marker-end="url(#ar)"/>
    <line x1="836" y1="95" x2="872" y2="95" marker-end="url(#ar)"/>
  </g>
  <g font-size="12.5" fill="currentColor">
    <text x="98"  y="74" text-anchor="middle" font-weight="600">1 · select task</text>
    <text x="98"  y="94" text-anchor="middle" fill="var(--ink2)" font-size="11">tasks.pkl ({d["n_tasks"]} templates)</text>
    <text x="98"  y="112" text-anchor="middle" font-size="10.5" font-family="ui-monospace,Menlo,monospace">"use {{obj_1}} to cut</text>
    <text x="98"  y="126" text-anchor="middle" font-size="10.5" font-family="ui-monospace,Menlo,monospace">in the {{obj_2}}"</text>

    <text x="346" y="74" text-anchor="middle" font-weight="600">2 · search by action</text>
    <text x="346" y="94" text-anchor="middle" fill="var(--ink2)" font-size="11">assets.pkl, per-asset actions</text>
    <text x="346" y="112" text-anchor="middle" font-size="10.5" font-family="ui-monospace,Menlo,monospace">cut_s → {d["ex"]["cut_s"]} assets</text>
    <text x="346" y="126" text-anchor="middle" font-size="10.5" font-family="ui-monospace,Menlo,monospace">place → {d["ex"]["place"]} assets</text>

    <text x="577" y="74" text-anchor="middle" font-weight="600">3 · pick + spec</text>
    <text x="577" y="94" text-anchor="middle" fill="var(--ink2)" font-size="11">seeded random</text>
    <text x="577" y="112" text-anchor="middle" font-size="10.5" font-family="ui-monospace,Menlo,monospace">spatula_2, pan_5</text>
    <text x="577" y="126" text-anchor="middle" font-size="10.5" font-family="ui-monospace,Menlo,monospace">right-of, d=0.15</text>

    <text x="776" y="74" text-anchor="middle" font-weight="600">scenegen build</text>
    <text x="776" y="94" text-anchor="middle" fill="var(--ink2)" font-size="11">sim_benchmark</text>
    <text x="776" y="112" text-anchor="middle" fill="var(--ink2)" font-size="10.5">layout solver,</text>
    <text x="776" y="126" text-anchor="middle" fill="var(--ink2)" font-size="10.5">rest heights</text>

    <text x="926" y="74" text-anchor="middle" font-weight="600">scene</text>
    <text x="926" y="94" text-anchor="middle" fill="var(--ink2)" font-size="11">.usda</text>
    <text x="926" y="112" text-anchor="middle" fill="var(--ink2)" font-size="10.5">+ preview /</text>
    <text x="926" y="126" text-anchor="middle" fill="var(--ink2)" font-size="10.5">settle / validate</text>

  </g>
  <g font-size="11" fill="var(--ink2)">
    <text x="8" y="196">Object choice is the variety knob: a different seed fills the same template with different valid objects</text>
    <text x="8" y="214">(the origin clip used a knife and bowl; seed 9 produced a spatula and pan — both satisfy cut_s / place).</text>
  </g>
</svg>
<figcaption><b>Figure 1.</b> Usage pipeline. Steps 1–3 are pure database queries in this repo; the dashed box delegates to sim_benchmark's collision-aware layout solver (the only step outside this repo).</figcaption>
</figure>

<figure>
  <div class="examples">
    <div class="ex">
      <img src="{img_data('preview_taco_125_seed2.png')}" alt="Generated scene: a screwdriver placed to the right of an open box on a table">
      <b class="mono">taco_125 · seed 2</b>
      <p>"use screwdriver to screw the box" — from origin <span class="mono">(screw, screwdriver, box)</span>; <span class="mono">screw_s</span> matches {d["ex"]["screw_s"]} assets and <span class="mono">screw_o</span> {d["ex"]["screw_o"]}, and the seed drew screwdriver_0 and box_2 (both clip-evidenced).</p>
    </div>
    <div class="ex">
      <img src="{img_data('preview_taco_142_seed4.png')}" alt="Generated scene: a spatula placed to the right of a shallow box on a table">
      <b class="mono">taco_142 · seed 4</b>
      <p>"use spatula to stir in the box" — from origin <span class="mono">(stir, spatula, bowl)</span>; the <span class="mono">place</span> slot ({d["ex"]["place"]} candidates) drew a box whose <span class="mono">place</span> action comes from common-sense provenance, not a clip.</p>
    </div>
  </div>
  <figcaption><b>Figure 2.</b> Two scenes generated by this pipeline (CPU preview renders, sim_benchmark's reference viewpoint). Different seeds fill the same template with different valid objects — that is the variety mechanism.</figcaption>
</figure>

<h2><span class="no">DB</span>What's in the database</h2>

<div class="tiles">
  <div class="tile"><b>{d["n_assets"]}</b><span>assets · 20 object types</span></div>
  <div class="tile"><b>{d["n_tasks"]}</b><span>task templates (deduped from 151 clips)</span></div>
  <div class="tile"><b>{len(all_actions)}</b><span>distinct actions</span></div>
  <div class="tile"><b>{d["total_combos"]:,}</b><span>valid (task, obj₁, obj₂) scenes</span></div>
</div>

<div class="legend"><span><span class="sw" style="background:var(--c2)"></span>subject actions (<span class="mono">_s</span>: performs the verb)</span>
<span><span class="sw" style="background:var(--c1)"></span>object actions (<span class="mono">_o</span>: acted upon)</span>
<span><span class="sw" style="background:var(--c3)"></span><span class="mono">place</span> (location specifier)</span></div>

<figure>
  <div class="chart">{type_chart}</div>
  <figcaption><b>Figure 3.</b> Assets per object type (162 total). Hover a row for the type's full action list.</figcaption>
  <details><summary>table view</summary>{type_table}</details>
</figure>

<p class="cap">Action names follow one convention: <span class="mono">&lt;verb&gt;_s</span> means the object is the <b>subject</b> that performs the verb (a knife carries <span class="mono">cut_s</span> — it does the cutting); <span class="mono">&lt;verb&gt;_o</span> means the object is the <b>direct object</b> the verb lands on (a pan carries <span class="mono">brush_o</span> — it gets brushed); and bare <span class="mono">place</span> — never suffixed — marks an object usable as a <b>location</b> ("cut <i>in the bowl</i>"): it neither performs nor receives the action, other things just end up placed on/in it.</p>

<figure>
  <div class="chart">{action_chart}</div>
  <figcaption><b>Figure 4.</b> How many assets support each of the {len(all_actions)} actions, colored by role. Container actions (<span class="mono">place</span>, <span class="mono">pick_o</span>) are widest; specialist tool verbs (<span class="mono">screw_s</span>, <span class="mono">hit_s</span>) are the scarcest.</figcaption>
</figure>

<figure>
  {matrix}
  <figcaption><b>Figure 5.</b> Type × action coverage. Rows are the 20 object types, columns the {len(all_actions)} actions; a filled cell means at least one asset of that type carries the action. Tool types (top rows of orange) and container types (blue + green) are cleanly separated.</figcaption>
</figure>

<figure>
  <details><summary>task list (all {d["n_tasks"]} templates, with slot actions, candidate counts, and scene combinations)</summary>{task_table}</details>
  <figcaption><b>Figure 6.</b> The task dataset: every template with its slot actions, per-slot candidate counts, and scene combinations (expand to view).</figcaption>
</figure>

<h2><span class="no">§2</span>How the database was built</h2>
<p class="cap">Deterministic Python everywhere except two judgment calls, which go to <span class="mono">gpt-5.6-luna</span> with instruction files ("skills") that double as the conventions documentation. Violet = LLM step; everything else is reproducible scripting.</p>

<figure>
<svg viewBox="0 0 980 372" role="img" aria-label="Build pipeline: a one-time mesh track converts and uploads USDs; the rebuildable clip track extracts tasks with an LLM (step 1), derives per-mesh clip actions deterministically (step 2), and adds assets whose remaining common-sense actions come from a dims-aware LLM skill (step 3). Every action stores its sources.">
  <defs><marker id="ar2" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
    <path d="M0,0 L8,4 L0,8 z" fill="currentColor"/></marker></defs>
  <g fill="none" stroke="currentColor" stroke-width="1.3">
    <rect x="8"   y="24" width="170" height="76" rx="10"/>
    <rect x="238" y="24" width="180" height="76" rx="10"/>
    <rect x="478" y="24" width="200" height="76" rx="10"/>
    <line x1="178" y1="62" x2="230" y2="62" marker-end="url(#ar2)"/>
    <line x1="418" y1="62" x2="470" y2="62" marker-end="url(#ar2)"/>
    <rect x="8"   y="140" width="170" height="82" rx="10"/>
    <rect x="238" y="140" width="180" height="82" rx="10"/>
    <rect x="478" y="140" width="200" height="82" rx="10" stroke="var(--llm)" stroke-width="2"/>
    <rect x="740" y="140" width="200" height="82" rx="10"/>
    <line x1="178" y1="181" x2="230" y2="181" marker-end="url(#ar2)"/>
    <line x1="418" y1="181" x2="470" y2="181" marker-end="url(#ar2)"/>
    <line x1="678" y1="181" x2="732" y2="181" marker-end="url(#ar2)"/>
    <rect x="238" y="258" width="180" height="96" rx="10"/>
    <rect x="478" y="258" width="200" height="96" rx="10" stroke="var(--llm)" stroke-width="2"/>
    <rect x="740" y="258" width="200" height="96" rx="10"/>
    <line x1="328" y1="222" x2="328" y2="250" marker-end="url(#ar2)"/>
    <line x1="500" y1="222" x2="410" y2="252" marker-end="url(#ar2)"/>
    <line x1="418" y1="306" x2="470" y2="306" marker-end="url(#ar2)"/>
    <line x1="678" y1="306" x2="732" y2="306" marker-end="url(#ar2)"/>
    <polyline points="678,62 960,62 960,306 946,306" stroke-dasharray="6 4" marker-end="url(#ar2)"/>
  </g>
  <g font-size="12.5" fill="currentColor">
    <text x="93" y="52" text-anchor="middle" font-weight="600">TACO meshes</text>
    <text x="93" y="72" text-anchor="middle" fill="var(--ink2)" font-size="11">206 OBJ (cm units)</text>
    <text x="328" y="48" text-anchor="middle" font-weight="600">convert_taco_to_usd.py</text>
    <text x="328" y="68" text-anchor="middle" fill="var(--ink2)" font-size="11">cm→m · CoACD colliders</text>
    <text x="328" y="83" text-anchor="middle" fill="var(--ink2)" font-size="11">mass = volume × 500 kg/m³</text>
    <text x="578" y="48" text-anchor="middle" font-weight="600">GCS AssetDB</text>
    <text x="578" y="68" text-anchor="middle" fill="var(--ink2)" font-size="11">TACO_Dataset_V1/ · 206 × usd</text>
    <text x="578" y="83" text-anchor="middle" fill="var(--ink2)" font-size="11">one-time · never rerun</text>

    <text x="93" y="166" text-anchor="middle" font-weight="600">TACO clips</text>
    <text x="93" y="186" text-anchor="middle" fill="var(--ink2)" font-size="11">151 triplets</text>
    <text x="93" y="201" text-anchor="middle" fill="var(--ink2)" font-size="11">2,316 clips</text>
    <text x="328" y="160" text-anchor="middle" font-weight="600">index_taco.py</text>
    <text x="328" y="178" text-anchor="middle" fill="var(--ink2)" font-size="11">deterministic scan:</text>
    <text x="328" y="193" text-anchor="middle" fill="var(--ink2)" font-size="11">mesh → type</text>
    <text x="328" y="208" text-anchor="middle" fill="var(--ink2)" font-size="11">mesh → (triplet, clip, role)</text>
    <text x="578" y="160" text-anchor="middle" font-weight="600" fill="var(--llm)">1 · task_extraction · LLM ×151</text>
    <text x="578" y="178" text-anchor="middle" fill="var(--ink2)" font-size="11">triplet → template + slot actions</text>
    <text x="578" y="193" text-anchor="middle" fill="var(--ink2)" font-size="11">place vs verb_o judgment</text>
    <text x="578" y="208" text-anchor="middle" fill="var(--ink2)" font-size="11">normalize · validate · re-ask</text>
    <text x="840" y="166" text-anchor="middle" font-weight="600">tasks.pkl</text>
    <text x="840" y="186" text-anchor="middle" fill="var(--ink2)" font-size="11">add_task() per triplet</text>
    <text x="840" y="201" text-anchor="middle" fill="var(--ink2)" font-size="11">{d["n_raw_tasks"]} → dedupe → {d["n_tasks"]}</text>

    <text x="328" y="278" text-anchor="middle" font-weight="600">2 · derive_clip_actions</text>
    <text x="328" y="296" text-anchor="middle" fill="var(--ink2)" font-size="11">deterministic join:</text>
    <text x="328" y="311" text-anchor="middle" fill="var(--ink2)" font-size="11">slot action per (mesh, role)</text>
    <text x="328" y="326" text-anchor="middle" fill="var(--ink2)" font-size="11">source taco_&lt;clip&gt;</text>
    <text x="328" y="341" text-anchor="middle" fill="var(--ink2)" font-size="11">(one clip per triplet)</text>
    <text x="578" y="278" text-anchor="middle" font-weight="600" fill="var(--llm)">3 · add_asset ×162</text>
    <text x="578" y="296" text-anchor="middle" fill="var(--ink2)" font-size="11">action_common_sense · LLM</text>
    <text x="578" y="311" text-anchor="middle" fill="var(--ink2)" font-size="11">dims-aware · exactly 3 · verified</text>
    <text x="578" y="326" text-anchor="middle" fill="var(--ink2)" font-size="11">excludes clip actions, then</text>
    <text x="578" y="341" text-anchor="middle" fill="var(--ink2)" font-size="11">add_asset_action(clip evidence)</text>
    <text x="840" y="278" text-anchor="middle" font-weight="600">assets.pkl</text>
    <text x="840" y="296" text-anchor="middle" fill="var(--ink2)" font-size="11">162 assets, per-asset</text>
    <text x="840" y="311" text-anchor="middle" fill="var(--ink2)" font-size="11">actions → source lists</text>
    <text x="840" y="326" text-anchor="middle" fill="var(--ink2)" font-size="11">+ asset_action_table.json</text>
  </g>
  <g font-size="10.5" fill="var(--ink2)">
    <text x="204" y="52" text-anchor="middle">meshes</text>
    <text x="444" y="52" text-anchor="middle">upload</text>
    <text x="204" y="171" text-anchor="middle">scan</text>
    <text x="444" y="171" text-anchor="middle">triplets</text>
    <text x="705" y="171" text-anchor="middle">tasks</text>
    <text x="336" y="242" text-anchor="start">mesh_usage</text>
    <text x="472" y="242" text-anchor="middle">slot actions</text>
    <text x="444" y="292" text-anchor="middle">clip</text>
    <text x="444" y="326" text-anchor="middle">actions</text>
    <text x="705" y="296" text-anchor="middle">save</text>
    <text x="954" y="245" text-anchor="end">asset.path</text>
  </g>
  <g font-size="10.5" fill="var(--ink2)">
    <rect x="10" y="272" width="14" height="14" rx="4" fill="none" stroke="var(--llm)" stroke-width="2"/>
    <text x="32" y="283">LLM judgment step</text>
    <rect x="10" y="298" width="14" height="14" rx="4" fill="none" stroke="currentColor"/>
    <text x="32" y="309">deterministic</text>
    <line x1="10" y1="330" x2="24" y2="330" stroke="currentColor" stroke-dasharray="5 3"/>
    <text x="32" y="334">one-time / reference</text>
  </g>
  </svg>
<figcaption><b>Figure 7.</b> Build pipeline. Top row: the one-time mesh track (convert + upload) that populate_taco.py never reruns — assets simply reference the uploaded USDs. Bottom two rows: the rebuildable clip track in execution order — (1) an LLM turns each triplet into a task template with slot actions; (2) a deterministic join attaches those slot actions to the exact meshes appearing in the clips, sourced taco_&lt;clip&gt;; (3) each asset is added with its clip actions as exclusions, and a dims-aware LLM derives its 3 remaining common-sense actions. Every action ends up with a provenance list.</figcaption>
</figure>

<p class="cap">Full commands and conventions: <span class="mono">README.md</span> §1/§2 in the repo; the two skill files under <span class="mono">skills/</span> are the authoritative statement of the action-naming rules (<span class="mono">verb_s</span> / <span class="mono">verb_o</span> / bare <span class="mono">place</span>).</p>
</main>

<div id="tip" role="tooltip"></div>
<script>
  const tip = document.getElementById("tip");
  let raf = 0;
  document.addEventListener("pointerover", e => {{
    const el = e.target.closest("[data-tip]");
    if (!el) {{ tip.style.opacity = 0; return; }}
    tip.textContent = el.dataset.tip;
    tip.style.opacity = 1;
  }});
  document.addEventListener("pointermove", e => {{
    if (tip.style.opacity === "0") return;
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {{
      const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
      let x = e.clientX + pad, y = e.clientY + pad;
      if (x + w > innerWidth - 8) x = e.clientX - w - pad;
      if (y + h > innerHeight - 8) y = e.clientY - h - pad;
      tip.style.left = x + "px"; tip.style.top = y + "px";
    }});
  }});
  document.addEventListener("pointerout", e => {{
    if (!e.relatedTarget || !e.relatedTarget.closest || !e.relatedTarget.closest("[data-tip]")) tip.style.opacity = 0;
  }});
</script>
"""

S.mkdir(exist_ok=True)
out = S / "simbench_page.html"
out.write_text(page)
print(f"wrote {out} ({len(page)//1024} KB)")
