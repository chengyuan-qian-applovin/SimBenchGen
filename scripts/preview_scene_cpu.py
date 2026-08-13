"""CPU preview render of a sim_benchmark scene USDA (no GPU required).

Fallback for machines whose GPUs expose CUDA but no graphics API (this box:
compute-only pass-through, so Isaac's RTX renderer cannot start). Loads the
stage with usd-core, flattens every UsdGeom.Mesh to world space, and rasterizes
with pyrender on Mesa llvmpipe (surfaceless EGL). Camera matches
sim_benchmark/scripts/render_scene.py's MuJoCo reference viewpoint.

Usage: .venv/bin/python scripts/preview_scene_cpu.py <scene.usda> [--out out.png]
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

os.environ.setdefault("PYOPENGL_PLATFORM", "egl")

import numpy as np
import pyrender
import trimesh
from pxr import Usd, UsdGeom

_EYE = np.array([0.0, -0.5625, 1.3281])
_LOOKAT = np.array([0.0, -0.0106, 0.5421])
_RESOLUTION = (800, 600)
_FOVY = np.deg2rad(45.0)

_COLORS = [  # distinct matte colors per object, floor gets grey
    (0.65, 0.35, 0.25), (0.30, 0.50, 0.70), (0.45, 0.60, 0.30),
    (0.60, 0.45, 0.65), (0.70, 0.60, 0.30), (0.40, 0.65, 0.60),
]


def gather_meshes(stage: Usd.Stage) -> list[tuple[str, trimesh.Trimesh]]:
    cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    out = []
    for prim in stage.Traverse():
        if UsdGeom.Imageable(prim) and \
                UsdGeom.Imageable(prim).ComputePurpose() == UsdGeom.Tokens.guide:
            continue  # skip collision geometry
        if prim.IsA(UsdGeom.Cube):
            size = UsdGeom.Cube(prim).GetSizeAttr().Get()
            xf = np.array(cache.GetLocalToWorldTransform(prim))
            box = trimesh.creation.box(extents=(size, size, size))
            box.apply_transform(xf.T)  # row-major USD matrix -> column-major
            out.append((str(prim.GetPath()), box))
            continue
        if not prim.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(prim)
        pts = np.array(mesh.GetPointsAttr().Get(), dtype=float)
        counts = np.array(mesh.GetFaceVertexCountsAttr().Get())
        idx = np.array(mesh.GetFaceVertexIndicesAttr().Get())
        faces, k = [], 0
        for c in counts:  # triangulate fans for quads/ngons
            for j in range(1, c - 1):
                faces.append((idx[k], idx[k + j], idx[k + j + 1]))
            k += c
        xf = np.array(cache.GetLocalToWorldTransform(prim))  # row-major, row vectors
        pts_w = np.asarray(pts) @ xf[:3, :3] + xf[3, :3]
        out.append((str(prim.GetPath()), trimesh.Trimesh(pts_w, np.array(faces), process=False)))
    return out


def look_at(eye: np.ndarray, target: np.ndarray) -> np.ndarray:
    fwd = target - eye
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, np.array([0.0, 0.0, 1.0]))
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    pose = np.eye(4)
    pose[:3, 0], pose[:3, 1], pose[:3, 2], pose[:3, 3] = right, up, -fwd, eye
    return pose


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("--out")
    args = ap.parse_args()
    scene_path = Path(args.scene).resolve()
    out_path = Path(args.out) if args.out else scene_path.with_name(scene_path.stem + "_preview_cpu.png")

    stage = Usd.Stage.Open(str(scene_path))
    meshes = gather_meshes(stage)
    print(f"{len(meshes)} render meshes:", ", ".join(p for p, _ in meshes))

    scene = pyrender.Scene(bg_color=(0.9, 0.92, 0.95, 1.0), ambient_light=(0.35,) * 3)
    for i, (path, tm) in enumerate(meshes):
        color = (0.55, 0.55, 0.58) if "table" in path.lower() or "floor" in path.lower() \
            else _COLORS[i % len(_COLORS)]
        mat = pyrender.MetallicRoughnessMaterial(baseColorFactor=(*color, 1.0), roughnessFactor=0.8)
        scene.add(pyrender.Mesh.from_trimesh(tm, material=mat, smooth=False))

    cam_pose = look_at(_EYE, _LOOKAT)
    scene.add(pyrender.PerspectiveCamera(yfov=_FOVY), pose=cam_pose)
    scene.add(pyrender.DirectionalLight(intensity=4.0), pose=cam_pose)
    sun = np.eye(4); sun[:3, :3] = trimesh.transformations.euler_matrix(0.6, 0.4, 0)[:3, :3]
    scene.add(pyrender.DirectionalLight(intensity=2.5), pose=sun)

    r = pyrender.OffscreenRenderer(*_RESOLUTION)
    color, _ = r.render(scene)
    from PIL import Image
    Image.fromarray(color).save(out_path)
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
