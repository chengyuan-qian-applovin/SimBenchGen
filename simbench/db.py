"""SimBench database: asset catalog and task dataset.

Two pickle files hold the state:

  - assets.pkl : dict[str, Asset]   keyed by asset_id
  - tasks.pkl  : dict[str, Task]    keyed by task_id

Actions belong to each SPECIFIC ASSET (same-name objects can differ enough to
support different actions), and every action records how it was generated:

  - "common_sense_<model>"   derived by an LLM when the asset was added
  - "<dataset>_<clip>"       evidenced by a specific dataset clip the asset
                             itself appears in

Searching an asset for a task-template blank is one step:
AssetDB.search_by_action(action) -> assets whose action table contains it.

Action naming convention:
  - "<verb>_s"  : the object is the subject performing <verb> (e.g. "brush_s").
  - "<verb>_o"  : the object is acted upon by <verb> (e.g. "pick_o").
  - "place"     : special case, no suffix. The object serves as a spatial
                  specification ("in/on the X") rather than an action
                  participant; obj_1 ends up placed on/in it.
"""

from __future__ import annotations

import pickle
import re
from dataclasses import dataclass, field
from pathlib import Path

ACTION_RE = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*_[so]$|^place$")


@dataclass
class Asset:
    asset_id: str            # "<dataset>_<name>_<num>", e.g. "taco_brush_0"
    type: str                # object name, e.g. "brush"
    path: str                # USD file location (gs:// URI or local path)
    dataset: str             # source dataset name, e.g. "taco"
    original: str            # back-reference into the source dataset, e.g. "045_cm.obj"
    actions: dict[str, list[str]] = field(default_factory=dict)
    # action -> sources, e.g. {"place":  ["taco_20231020_254"],
    #                          "pour_s": ["common_sense_gpt-5.6-luna"]}


@dataclass
class Task:
    task_id: str                                # "<dataset>_<num>", e.g. "taco_0"
    template: str                               # "use {obj_1} to cut in the {obj_2}"
    object_action_pairs: list[tuple[str, str]]  # [("obj_1", "cut_s"), ("obj_2", "place")]
    spatial_arrangement: str                    # "" for 1 object, "right_of" = obj_1 right of obj_2
    dataset: str                                # source dataset name, e.g. "taco"
    original: str                               # back-reference, e.g. "(cut, knife, bowl)"


def _validate_action(action: str) -> None:
    if not ACTION_RE.match(action):
        raise ValueError(
            f"malformed action {action!r}: expected '<verb>_s', '<verb>_o', or 'place'"
        )


class AssetDB:
    """Asset catalog (actions + provenance live on each asset)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.assets: dict[str, Asset] = {}
        if self.path.exists():
            with open(self.path, "rb") as f:
                self.assets = pickle.load(f)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "wb") as f:
            pickle.dump(self.assets, f)

    def add_asset(self, asset: Asset, exclude_actions: set[str] | None = None,
                  hints: dict | None = None) -> Asset:
        """Register an asset.

        If the asset arrives with NO actions, an LLM derives exactly 3
        common-sense actions for it (source "common_sense_<model>").
        `exclude_actions` keeps those 3 distinct from actions the caller will
        add from clip evidence; `hints` (e.g. {"dims_cm": [32, 17, 5]}) gives
        the model instance-specific context so two assets of the same name
        can genuinely differ. Re-adding an existing asset_id overwrites.
        """
        if not asset.actions:
            from .extract_action_common_sense import derive_common_sense_actions  # lazy: needs API key
            actions, source = derive_common_sense_actions(
                asset.type, exclude_actions or set(), hints=hints)
            asset.actions = {a: [source] for a in actions}
        for action in asset.actions:
            _validate_action(action)
        self.assets[asset.asset_id] = asset
        return asset

    def add_asset_action(self, asset_id: str, action: str, source: str) -> None:
        """Attach an action to a specific asset, recording where it came from.

        Used for clip-evidenced actions (source "<dataset>_<clip>"). If the
        action already exists, the source is appended (deduplicated) — the
        provenance list is the record of every reason we believe the action.
        """
        _validate_action(action)
        sources = self.assets[asset_id].actions.setdefault(action, [])
        if source not in sources:
            sources.append(source)

    def get_asset(self, asset_id: str) -> Asset:
        return self.assets[asset_id]

    def delete_asset(self, asset_id: str) -> None:
        del self.assets[asset_id]

    def search_by_action(self, action: str) -> list[Asset]:
        """One-step search: assets whose action table contains `action` (exact)."""
        return sorted((a for a in self.assets.values() if action in a.actions),
                      key=lambda a: a.asset_id)

    def search_assets_by_name(self, obj_name: str) -> list[Asset]:
        return sorted((a for a in self.assets.values() if a.type == obj_name),
                      key=lambda a: a.asset_id)

    def __len__(self) -> int:
        return len(self.assets)

    def __iter__(self):
        return iter(self.assets.values())


class TaskDB:
    """Task dataset, persisted to one pickle file."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.records: dict[str, Task] = {}
        if self.path.exists():
            with open(self.path, "rb") as f:
                self.records = pickle.load(f)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "wb") as f:
            pickle.dump(self.records, f)

    def add_task(self, task: Task) -> None:
        for _, action in task.object_action_pairs:
            _validate_action(action)
        self.records[task.task_id] = task

    def get(self, task_id: str) -> Task:
        return self.records[task_id]

    def delete(self, task_id: str) -> None:
        del self.records[task_id]

    def search_by_action(self, action: str) -> list[Task]:
        return [t for t in self if action in (a for _, a in t.object_action_pairs)]

    def dedupe(self) -> int:
        """Collapse tasks with identical (template, pairs, spatial arrangement).

        Keeps the lowest-task_id representative of each group (one origin);
        returns the number of removed duplicates.
        """
        seen: dict[tuple, str] = {}
        removed = []
        for task in sorted(self, key=lambda t: (len(t.task_id), t.task_id)):
            key = (task.template, tuple(task.object_action_pairs), task.spatial_arrangement)
            if key in seen:
                removed.append(task.task_id)
            else:
                seen[key] = task.task_id
        for task_id in removed:
            self.delete(task_id)
        return len(removed)

    def __len__(self) -> int:
        return len(self.records)

    def __iter__(self):
        return iter(self.records.values())


DEFAULT_ASSET_DB = Path(__file__).parent.parent / "db" / "assets.pkl"
DEFAULT_TASK_DB = Path(__file__).parent.parent / "db" / "tasks.pkl"


def load_asset_db(path: str | Path = DEFAULT_ASSET_DB) -> AssetDB:
    return AssetDB(path)


def load_task_db(path: str | Path = DEFAULT_TASK_DB) -> TaskDB:
    return TaskDB(path)
