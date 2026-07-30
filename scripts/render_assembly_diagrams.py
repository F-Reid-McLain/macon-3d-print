import re
import glob
import json
import os
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from shapely.geometry import Point, box
from shapely.affinity import affine_transform
from shapely.geometry.base import BaseMultipartGeometry
from pyproj import Transformer

CENTER_LON, CENTER_LAT = -83.625, 32.833
RADIUS_M = 5614.34
TILE_SIZE_M = 3000.0
MM_PER_M = 0.08
EXPLODE_FACTOR = 1.6

UTM_CRS = "EPSG:32617"
to_utm = Transformer.from_crs("EPSG:4326", UTM_CRS, always_xy=True)
CX, CY = to_utm.transform(CENTER_LON, CENTER_LAT)
CIRCLE = Point(CX, CY).buffer(RADIUS_M, quad_segs=128)

with open("output/assembly/tile_positions.json") as f:
    positions = {os.path.basename(p["file"]).replace(".stl", ""): p for p in json.load(f)}


def tile_local_shape(i, j):
    """The tile's true plate footprint (square ∩ circle), in the SAME local
    mm frame as that tile's own exported building/road geojson (origin at
    the clipped shape's own centroid)."""
    tx, ty = CX + i * TILE_SIZE_M, CY + j * TILE_SIZE_M
    square = box(tx - TILE_SIZE_M / 2, ty - TILE_SIZE_M / 2, tx + TILE_SIZE_M / 2, ty + TILE_SIZE_M / 2)
    clipped = square.intersection(CIRCLE)
    ox, oy = clipped.centroid.x, clipped.centroid.y
    local = affine_transform(clipped, [MM_PER_M, 0, 0, MM_PER_M, -ox * MM_PER_M, -oy * MM_PER_M])
    return local, (ox - CX) * MM_PER_M, (oy - CY) * MM_PER_M


def add_polygon_patch(ax, poly, **kwargs):
    parts = poly.geoms if isinstance(poly, BaseMultipartGeometry) else [poly]
    for part in parts:
        xs, ys = part.exterior.xy
        ax.add_patch(mpatches.Polygon(list(zip(xs, ys)), **kwargs))


def render(exploded, title, out_path):
    fig, ax = plt.subplots(figsize=(16, 16))
    b_files = sorted(glob.glob("output/grid/tile_*_buildings.geojson"))
    for bf in b_files:
        name = re.search(r"(tile_[a-z0-9_]+)_buildings", bf).group(1)
        pos = positions[name]
        i, j = pos["i"], pos["j"]
        local_shape, ox, oy = tile_local_shape(i, j)
        if exploded:
            ox *= EXPLODE_FACTOR
            oy *= EXPLODE_FACTOR

        b = gpd.read_file(bf)
        b["geometry"] = b["geometry"].translate(ox, oy)
        b.plot(ax=ax, column="height_mm", cmap="OrRd", edgecolor="none", linewidth=0)

        rf = bf.replace("_buildings", "_roads")
        if os.path.exists(rf):
            r = gpd.read_file(rf)
            r["geometry"] = r["geometry"].translate(ox, oy)
            r.plot(ax=ax, color="steelblue", linewidth=0.25)

        shape_shifted = affine_transform(local_shape, [1, 0, 0, 1, ox, oy])
        add_polygon_patch(ax, shape_shifted, fill=False, edgecolor="black", linewidth=1.3)

        minx, miny, maxx, maxy = shape_shifted.bounds
        label = f"{i:+d},{j:+d}"
        ax.annotate(label, ((minx + maxx) / 2, maxy + 5), ha="center", va="bottom",
                    fontsize=9, fontweight="bold", color="black")

    # overlay the true circle boundary for reference (recentered at origin, same as tiles)
    circle_local = affine_transform(CIRCLE, [MM_PER_M, 0, 0, MM_PER_M, -CX * MM_PER_M, -CY * MM_PER_M])
    if not exploded:
        add_polygon_patch(ax, circle_local, fill=False, edgecolor="red", linewidth=1.0, linestyle="--")

    ax.set_title(title, fontsize=16)
    ax.set_aspect("equal")
    ax.autoscale_view()
    ax.set_xlabel("mm")
    ax.set_ylabel("mm")
    fig.tight_layout()
    fig.savefig(out_path, dpi=140, facecolor="white")
    plt.close(fig)
    print("saved", out_path)


render(False, "Downtown Macon 3D Map -- Assembled (21 tiles, true position)",
       "previews/assembly_diagram_assembled.png")
render(True, "Downtown Macon 3D Map -- Exploded View (21 tiles, radially separated)",
       "previews/assembly_diagram_exploded.png")
