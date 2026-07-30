"""Build a fully-assembled combined model (all 21 tiles at their true
positions) and an exploded-view version (same, but each tile pushed
radially outward from center so the individual pieces are visible) for
documentation/visualization -- NOT meant to be printed as one piece; these
are big combined meshes for viewing in a 3D viewer or the rendered previews.

Run from the project root: `python3 scripts/build_assembly.py`
"""
import re
import glob
import numpy as np
import trimesh
from shapely.geometry import Point, box
from pyproj import Transformer

CENTER_LON, CENTER_LAT = -83.625, 32.833
RADIUS_M = 5614.34
TILE_SIZE_M = 3000.0
MM_PER_M = 0.08
EXPLODE_FACTOR = 1.6   # each tile's offset from center is multiplied by this

UTM_CRS = "EPSG:32617"
to_utm = Transformer.from_crs("EPSG:4326", UTM_CRS, always_xy=True)
CX, CY = to_utm.transform(CENTER_LON, CENTER_LAT)
CIRCLE = Point(CX, CY).buffer(RADIUS_M, quad_segs=128)

PREVIEW_OUT_DIR = "previews"     # full combined models (assembled/exploded) live with the diagrams
DATA_OUT_DIR = "output/assembly"  # tile_positions.json reference data


def tile_offset_mm(i, j):
    tx, ty = CX + i * TILE_SIZE_M, CY + j * TILE_SIZE_M
    square = box(tx - TILE_SIZE_M / 2, ty - TILE_SIZE_M / 2, tx + TILE_SIZE_M / 2, ty + TILE_SIZE_M / 2)
    clipped = square.intersection(CIRCLE)
    ox, oy = clipped.centroid.x, clipped.centroid.y
    return (ox - CX) * MM_PER_M, (oy - CY) * MM_PER_M


tile_files = sorted(glob.glob("output/grid/tile_*.stl"))
print(f"found {len(tile_files)} tiles")

assembled_meshes = []
exploded_meshes = []
tile_info = []
for f in tile_files:
    m = re.search(r"tile_([mp])(\d+)_([mp])(\d+)\.stl", f)
    si, vi, sj, vj = m.groups()
    i = -int(vi) if si == "m" else int(vi)
    j = -int(vj) if sj == "m" else int(vj)
    ox, oy = tile_offset_mm(i, j)

    mesh = trimesh.load(f)
    mesh_a = mesh.copy()
    mesh_a.apply_translation([ox, oy, 0])
    assembled_meshes.append(mesh_a)

    mesh_e = mesh.copy()
    mesh_e.apply_translation([ox * EXPLODE_FACTOR, oy * EXPLODE_FACTOR, 0])
    exploded_meshes.append(mesh_e)

    tile_info.append((f, i, j, ox, oy))
    print(f"  {f}: grid=({i:+d},{j:+d}) offset=({ox:.1f},{oy:.1f})mm faces={len(mesh.faces)}")

assembled = trimesh.util.concatenate(assembled_meshes)
exploded = trimesh.util.concatenate(exploded_meshes)

assembled.export(f"{PREVIEW_OUT_DIR}/assembled_full_model.stl")
exploded.export(f"{PREVIEW_OUT_DIR}/exploded_view_model.stl")
print(f"\nassembled: {len(assembled.faces)} faces, bounds={assembled.bounds.tolist()}")
print(f"exploded:  {len(exploded.faces)} faces, bounds={exploded.bounds.tolist()}")

import json
with open(f"{DATA_OUT_DIR}/tile_positions.json", "w") as fh:
    json.dump([{"file": f, "i": i, "j": j, "offset_mm": [ox, oy]} for f, i, j, ox, oy in tile_info], fh, indent=2)
print("wrote tile_positions.json")
