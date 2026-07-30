"""Test terrain-draped tile bases (real USGS DEM instead of a flat plate) on
a couple of representative tiles, at a couple of vertical exaggeration
levels, before committing to rebuilding all 21 tiles. Run from project root.
"""
import numpy as np
import geopandas as gpd
import trimesh
import rioxarray
from scipy.ndimage import distance_transform_edt
from scipy.interpolate import RegularGridInterpolator
from shapely.geometry import Polygon, Point, box
from shapely.affinity import affine_transform
from shapely.geometry.base import BaseMultipartGeometry
from pyproj import Transformer

CENTER_LON, CENTER_LAT = -83.625, 32.833
RADIUS_M = 5614.34
TILE_SIZE_M = 3000.0
MM_PER_M = 0.08
BASE_THICKNESS_MM = 1.2
MIN_BUILDING_HEIGHT_MM = 1.0
METERS_TO_MM = 0.3
ROAD_GROOVE_WIDTH_MM = 0.9
ROAD_GROOVE_DEPTH_MM = 0.3
WATER_RECESS_MM = 0.4
DEM_SAMPLE_SPACING_M = 20.0  # heightfield grid spacing

UTM_CRS = "EPSG:32617"
to_utm = Transformer.from_crs("EPSG:4326", UTM_CRS, always_xy=True)
CX, CY = to_utm.transform(CENTER_LON, CENTER_LAT)
CIRCLE = Point(CX, CY).buffer(RADIUS_M, quad_segs=128)

# ---- load + fill DEM, build an interpolator in UTM meters ----
dem = rioxarray.open_rasterio("data/dem_10m.tif").squeeze()
arr = dem.values.astype(float)
mask = np.isnan(arr)
if mask.any():
    idx = distance_transform_edt(mask, return_distances=False, return_indices=True)
    arr = arr[tuple(idx)]
xs = dem.x.values
ys = dem.y.values
# RegularGridInterpolator needs increasing coordinates
if ys[0] > ys[-1]:
    ys = ys[::-1]
    arr = arr[::-1, :]
ELEV_MIN = float(arr.min())
terrain_interp = RegularGridInterpolator((ys, xs), arr, bounds_error=False, fill_value=None)


def elevation_at(x, y):
    return float(terrain_interp((y, x)))


def elevation_grid(xs_q, ys_q):
    X, Y = np.meshgrid(xs_q, ys_q)
    pts = np.column_stack([Y.ravel(), X.ravel()])
    return terrain_interp(pts).reshape(X.shape)


buildings_all = gpd.read_file("data/buildings_hybrid_zoned.geojson").to_crs(UTM_CRS)
roads_all = gpd.read_file("data/roads_raw.geojson").to_crs(UTM_CRS)
water_all = gpd.read_file("data/water_raw.geojson").to_crs(UTM_CRS)


def build_terrain_base(clip_shape_m, terrain_mm_per_m):
    """Heightfield mesh (rectangular grid over the tile's bounding box,
    trimmed to the real clip shape via boolean intersection)."""
    minx, miny, maxx, maxy = clip_shape_m.bounds
    nx = max(4, int(np.ceil((maxx - minx) / DEM_SAMPLE_SPACING_M)) + 1)
    ny = max(4, int(np.ceil((maxy - miny) / DEM_SAMPLE_SPACING_M)) + 1)
    xs_q = np.linspace(minx, maxx, nx)
    ys_q = np.linspace(miny, maxy, ny)
    elev = elevation_grid(xs_q, ys_q)  # shape (ny, nx)
    z = BASE_THICKNESS_MM + (elev - ELEV_MIN) * terrain_mm_per_m

    ox, oy = clip_shape_m.centroid.x, clip_shape_m.centroid.y
    X, Y = np.meshgrid(xs_q, ys_q)
    Xm = (X - ox) * MM_PER_M
    Ym = (Y - oy) * MM_PER_M

    verts_top = np.column_stack([Xm.ravel(), Ym.ravel(), z.ravel()])
    verts_bot = np.column_stack([Xm.ravel(), Ym.ravel(), np.zeros(z.size)])

    def vid(i, j, top):
        base = 0 if top else ny * nx
        return base + i * nx + j

    faces = []
    for i in range(ny - 1):
        for j in range(nx - 1):
            a, b, c, d = vid(i, j, True), vid(i, j + 1, True), vid(i + 1, j + 1, True), vid(i + 1, j, True)
            faces.append([a, b, c]); faces.append([a, c, d])
            a2, b2, c2, d2 = vid(i, j, False), vid(i, j + 1, False), vid(i + 1, j + 1, False), vid(i + 1, j, False)
            faces.append([a2, c2, b2]); faces.append([a2, d2, c2])  # flipped winding (facing down)

    # side walls around the 4 rectangle edges
    for j in range(nx - 1):
        i = 0
        faces.append([vid(i, j, True), vid(i, j, False), vid(i, j + 1, False)])
        faces.append([vid(i, j, True), vid(i, j + 1, False), vid(i, j + 1, True)])
        i = ny - 1
        faces.append([vid(i, j, True), vid(i, j + 1, False), vid(i, j, False)])
        faces.append([vid(i, j, True), vid(i, j + 1, True), vid(i, j + 1, False)])
    for i in range(ny - 1):
        j = 0
        faces.append([vid(i, j, True), vid(i + 1, j, False), vid(i, j, False)])
        faces.append([vid(i, j, True), vid(i + 1, j, True), vid(i + 1, j, False)])
        j = nx - 1
        faces.append([vid(i, j, True), vid(i, j, False), vid(i + 1, j, False)])
        faces.append([vid(i, j, True), vid(i + 1, j, False), vid(i + 1, j, True)])

    verts = np.vstack([verts_top, verts_bot])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.array(faces), process=True)
    mesh.merge_vertices()

    # trim to the real (square ∩ circle) shape with a tall clipping prism
    clip_local = affine_transform(clip_shape_m, [MM_PER_M, 0, 0, MM_PER_M, -ox * MM_PER_M, -oy * MM_PER_M])
    zmax = float(z.max()) + 5.0
    clip_parts = clip_local.geoms if isinstance(clip_local, BaseMultipartGeometry) else [clip_local]
    clip_prisms = [trimesh.creation.extrude_polygon(p, height=zmax + 5, engine="earcut") for p in clip_parts if p.area > 0]
    for c in clip_prisms:
        c.apply_translation([0, 0, -5])
    trimmed = trimesh.boolean.intersection([mesh] + clip_prisms, engine="manifold")
    return trimmed, (ox, oy)


def build_test_tile(i, j, terrain_mm_per_m, label):
    tx, ty = CX + i * TILE_SIZE_M, CY + j * TILE_SIZE_M
    square = box(tx - TILE_SIZE_M / 2, ty - TILE_SIZE_M / 2, tx + TILE_SIZE_M / 2, ty + TILE_SIZE_M / 2)
    clip_shape_m = square.intersection(CIRCLE)

    plate_mesh, (ox, oy) = build_terrain_base(clip_shape_m, terrain_mm_per_m)
    print(f"  [{label}] terrain base: watertight={plate_mesh.is_watertight}, "
          f"z range=[{plate_mesh.bounds[0][2]:.1f},{plate_mesh.bounds[1][2]:.1f}]")

    b = buildings_all[buildings_all.intersects(clip_shape_m)].copy()
    b["geometry"] = b["geometry"].intersection(clip_shape_m)
    b = b[~b["geometry"].is_empty]
    r = roads_all[roads_all.intersects(clip_shape_m)].copy()
    r["geometry"] = r["geometry"].intersection(clip_shape_m)
    r = r[~r["geometry"].is_empty]

    xf = lambda g: affine_transform(g, [MM_PER_M, 0, 0, MM_PER_M, -ox * MM_PER_M, -oy * MM_PER_M])

    building_meshes = []
    for _, row in b.iterrows():
        geom_utm = row["geometry"]
        terrain_z = BASE_THICKNESS_MM + (elevation_at(geom_utm.centroid.x, geom_utm.centroid.y) - ELEV_MIN) * terrain_mm_per_m
        geom = xf(geom_utm)
        polys = geom.geoms if isinstance(geom, BaseMultipartGeometry) else [geom]
        h_mm = max(row["height_m"] * METERS_TO_MM, MIN_BUILDING_HEIGHT_MM)
        for poly in polys:
            if not isinstance(poly, Polygon) or poly.area <= 0 or not poly.is_valid:
                continue
            poly = Polygon(poly.exterior)
            m = trimesh.creation.extrude_polygon(poly, height=h_mm, engine="earcut")
            m.apply_translation([0, 0, terrain_z])
            building_meshes.append(m)

    cut_shapes = []
    for line_utm in r["geometry"]:
        if line_utm.is_empty or line_utm.length == 0:
            continue
        terrain_z = BASE_THICKNESS_MM + (elevation_at(line_utm.centroid.x, line_utm.centroid.y) - ELEV_MIN) * terrain_mm_per_m
        line = xf(line_utm)
        ribbon = line.buffer(ROAD_GROOVE_WIDTH_MM / 2)
        parts = ribbon.geoms if isinstance(ribbon, BaseMultipartGeometry) else [ribbon]
        for part in parts:
            if part.is_empty or part.area <= 0:
                continue
            prism = trimesh.creation.extrude_polygon(part, height=ROAD_GROOVE_DEPTH_MM + 1.0, engine="earcut")
            prism.apply_translation([0, 0, terrain_z - ROAD_GROOVE_DEPTH_MM])
            if prism.is_volume:
                cut_shapes.append(prism)

    solid = plate_mesh
    if cut_shapes:
        solid.merge_vertices()
        for c in cut_shapes:
            c.merge_vertices()
        solid = trimesh.boolean.difference([solid] + cut_shapes, engine="manifold")

    solid = trimesh.util.concatenate([solid] + building_meshes)
    solid.merge_vertices()
    out_path = f"output/terrain_test/{label}.stl"
    solid.export(out_path)
    print(f"  [{label}] buildings={len(building_meshes)} roads={len(cut_shapes)} -> {out_path}")
    return solid


if __name__ == "__main__":
    import os
    os.makedirs("output/terrain_test", exist_ok=True)
    tests = [
        (0, 0, MM_PER_M, "downtown_true_scale"),
        (0, 0, MM_PER_M * 2.5, "downtown_exaggerated_2_5x"),
        (1, 0, MM_PER_M, "sparse_east_true_scale"),
        (1, 0, MM_PER_M * 2.5, "sparse_east_exaggerated_2_5x"),
    ]
    for i, j, terr_scale, label in tests:
        print(f"\n=== building {label} (tile {i:+d},{j:+d}, terrain scale {terr_scale:.3f} mm/m) ===")
        build_test_tile(i, j, terr_scale, label)
    print("\ndone")
