"""Convert TACO OBJ meshes (centimeter units) to sim-ready USD.

For each data/taco/object_models/object_models_released/<id>_cm.obj:
  1. Load with trimesh, scale cm -> m (x0.01), bake scale into vertices.
  2. Convex decomposition with CoACD -> collision parts.
  3. Author USD:       /Object                (Xform, RigidBodyAPI + MassAPI)
                       /Object/visual         (Mesh, render geometry)
                       /Object/collisions/... (convex parts, CollisionAPI,
                                               convexHull approximation, guide purpose)
  4. Write <id>.usda and <id>.usdc into data/taco/usd/<id>/.

Mass = volume x density (500 kg/m^3 default, a mid-range value for household
tools/containers; TACO ships no measured masses). Volume from the watertight
mesh when available, else from the convex-decomposition parts.

Usage: .venv/bin/python scripts/convert_taco_to_usd.py [--only 001,022] [--skip-existing] [--workers N]
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import coacd
import numpy as np
import trimesh
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics

ROOT = Path(__file__).parent.parent
OBJ_DIR = ROOT / "data/taco/object_models/object_models_released"
OUT_DIR = ROOT / "data/taco/usd"

CM_TO_M = 0.01
DENSITY_KG_M3 = 500.0
COACD_THRESHOLD = 0.05


def add_mesh_prim(stage: Usd.Stage, path: str, mesh: trimesh.Trimesh) -> UsdGeom.Mesh:
    prim = UsdGeom.Mesh.Define(stage, path)
    prim.CreatePointsAttr([Gf.Vec3f(*v) for v in mesh.vertices.astype(float)])
    prim.CreateFaceVertexCountsAttr([3] * len(mesh.faces))
    prim.CreateFaceVertexIndicesAttr(mesh.faces.flatten().tolist())
    prim.CreateExtentAttr([Gf.Vec3f(*mesh.bounds[0]), Gf.Vec3f(*mesh.bounds[1])])
    prim.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    return prim


def convert_one(obj_path: Path, out_dir: Path) -> dict:
    mesh_id = obj_path.stem.replace("_cm", "")
    mesh = trimesh.load(obj_path, force="mesh")
    mesh.apply_scale(CM_TO_M)

    # collision decomposition
    cmesh = coacd.Mesh(mesh.vertices, mesh.faces)
    parts = coacd.run_coacd(cmesh, threshold=COACD_THRESHOLD)
    part_meshes = [
        trimesh.Trimesh(vertices=np.asarray(v), faces=np.asarray(f)).convex_hull
        for v, f in parts
    ]

    volume = mesh.volume if mesh.is_watertight else sum(p.volume for p in part_meshes)
    mass = max(volume, 1e-6) * DENSITY_KG_M3

    out_dir.mkdir(parents=True, exist_ok=True)
    usda_path = out_dir / f"{mesh_id}.usda"

    stage = Usd.Stage.CreateNew(str(usda_path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdPhysics.SetStageKilogramsPerUnit(stage, 1.0)

    root = UsdGeom.Xform.Define(stage, "/Object")
    stage.SetDefaultPrim(root.GetPrim())
    UsdPhysics.RigidBodyAPI.Apply(root.GetPrim())
    mass_api = UsdPhysics.MassAPI.Apply(root.GetPrim())
    mass_api.CreateMassAttr(float(mass))

    add_mesh_prim(stage, "/Object/visual", mesh)

    UsdGeom.Scope.Define(stage, "/Object/collisions")
    for i, part in enumerate(part_meshes):
        p = add_mesh_prim(stage, f"/Object/collisions/part_{i:02d}", part)
        p.CreatePurposeAttr(UsdGeom.Tokens.guide)
        UsdPhysics.CollisionAPI.Apply(p.GetPrim())
        mesh_col = UsdPhysics.MeshCollisionAPI.Apply(p.GetPrim())
        mesh_col.CreateApproximationAttr(UsdPhysics.Tokens.convexHull)

    stage.GetRootLayer().Save()
    stage.Export(str(out_dir / f"{mesh_id}.usdc"))

    return {
        "mesh_id": mesh_id,
        "faces": len(mesh.faces),
        "collision_parts": len(part_meshes),
        "watertight": bool(mesh.is_watertight),
        "mass_kg": round(float(mass), 4),
    }


def _job(obj_path: Path) -> dict:
    coacd.set_log_level("error")
    mesh_id = obj_path.stem.replace("_cm", "")
    return convert_one(obj_path, OUT_DIR / mesh_id)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated mesh ids, e.g. 001,022")
    ap.add_argument("--skip-existing", action="store_true")
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()

    coacd.set_log_level("error")
    objs = sorted(OBJ_DIR.glob("*_cm.obj"))
    if args.only:
        keep = set(args.only.split(","))
        objs = [o for o in objs if o.stem.replace("_cm", "") in keep]
    if args.skip_existing:
        objs = [o for o in objs
                if not (OUT_DIR / o.stem.replace("_cm", "") /
                        f"{o.stem.replace('_cm', '')}.usdc").exists()]

    print(f"{len(objs)} meshes to convert, {args.workers} workers", flush=True)
    failed = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(_job, o): o for o in objs}
        for i, fut in enumerate(as_completed(futures)):
            try:
                print(f"[{i + 1}/{len(objs)}] {fut.result()}", flush=True)
            except Exception as e:  # noqa: BLE001 - report and continue
                failed.append(futures[fut].name)
                print(f"[{i + 1}/{len(objs)}] FAILED {futures[fut].name}: {e}", flush=True)
    if failed:
        print(f"FAILED meshes: {failed}", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
