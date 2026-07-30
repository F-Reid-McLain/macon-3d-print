"""Build 3 printable tiles (Downtown core / College Hill / Mercer) for each
building-footprint source variant: OSM-only, Microsoft-only (with OSM height
inherited where matched), and hybrid (OSM + Microsoft gap-fill).

Each tile is its own true-to-scale-footprint, height-exaggerated massing
model, sized to its own content (not the full combined extent), designed to
sit edge-to-edge as a 3-panel display. Run from the project root:
`python3 scripts/build_tiles.py`
"""
import numpy as np
import geopandas as gpd
import trimesh
from shapely.geometry import Polygon, box
from shapely.affinity import affine_transform
from shapely.geometry.base import BaseMultipartGeometry
from pyproj import Transformer

# ---- config ----
TARGET_SPAN_MM = 200.0
BASE_THICKNESS_MM = 1.2
MIN_BUILDING_HEIGHT_MM = 1.0
METERS_TO_MM = 0.3          # height exaggeration: 1 real meter -> 0.3mm printed
                            # (decoupled from the horizontal scale on purpose --
                            # true 1:1 vertical scale would make 2-story buildings
                            # print at ~0.2mm and vanish)
ROAD_GROOVE_WIDTH_MM = 0.9
ROAD_GROOVE_DEPTH_MM = 0.3
WATER_RECESS_MM = 0.4       # river/ponds sit slightly below the base plate

# Tile assignment: nearest-anchor (not lat/lon bands). An earlier version of
# this script split tiles into horizontal latitude bands, which assumed
# Mercer was due south of downtown -- it's actually west (confirmed via real
# coordinates of Mercer's own tagged buildings: Mercer Hall, Shorter Hall,
# Mercer Engineering Building, Mercer University Drive all cluster around
# -83.65, 32.828). Every building/road/water feature is assigned to whichever
# of these 3 real anchors is nearest, capped at TILE_RADIUS_M so each tile
# stays a focused neighborhood-sized area rather than swallowing the whole
# fetched extent.
TILE_ANCHORS = [
    ("downtown_core", -83.630, 32.838),
    ("college_hill", -83.641, 32.833),
    ("mercer", -83.651, 32.828),
]
TILE_RADIUS_M = 1400.0

UTM_CRS = "EPSG:32617"
_to_utm = Transformer.from_crs("EPSG:4326", UTM_CRS, always_xy=True)
_TILE_ANCHOR_XY = np.array([_to_utm.transform(lon, lat) for _, lon, lat in TILE_ANCHORS])
_TILE_NAMES = [t[0] for t in TILE_ANCHORS]


def assign_tile(gdf_utm, geom_kind="polygon"):
    """Return a Series of tile names (or None) for each row, based on nearest
    anchor within TILE_RADIUS_M."""
    if geom_kind == "line":
        pts = gdf_utm.geometry.centroid
    else:
        pts = gdf_utm.geometry.centroid
    x = pts.x.to_numpy()
    y = pts.y.to_numpy()
    dists = np.sqrt((x[:, None] - _TILE_ANCHOR_XY[:, 0][None, :]) ** 2 +
                     (y[:, None] - _TILE_ANCHOR_XY[:, 1][None, :]) ** 2)
    nearest = dists.argmin(axis=1)
    nearest_dist = dists[np.arange(len(dists)), nearest]
    tiles = [
        _TILE_NAMES[i] if d <= TILE_RADIUS_M else None
        for i, d in zip(nearest, nearest_dist)
    ]
    return tiles

VARIANTS = {
    "hybrid": "data/buildings_hybrid_zoned.geojson",
    # "osm": "data/buildings_raw.geojson",   # retired -- see output/previous builds/osm
    # "ms": "data/buildings_ms_zoned.geojson",  # retired -- see output/previous builds/ms
}


def build_variant(variant_name, buildings_path):
    out_dir = f"output/{variant_name}"
    print(f"\n########## variant: {variant_name} ({buildings_path}) ##########")
    buildings_all = gpd.read_file(buildings_path).to_crs(UTM_CRS)
    roads_all = gpd.read_file("data/roads_raw.geojson").to_crs(UTM_CRS)
    water_all = gpd.read_file("data/water_raw.geojson").to_crs(UTM_CRS)

    buildings_all["tile"] = assign_tile(buildings_all)
    roads_all["tile"] = assign_tile(roads_all, geom_kind="line")
    water_all["tile"] = assign_tile(water_all)

    for tile_name in _TILE_NAMES:
        print(f"\n=== [{variant_name}] tile: {tile_name} ===")

        b = buildings_all[buildings_all["tile"] == tile_name].copy()
        r = roads_all[roads_all["tile"] == tile_name].copy()
        wat = water_all[water_all["tile"] == tile_name].copy()
        print(f"buildings={len(b)} roads={len(r)} water={len(wat)}")

        minx, miny, maxx, maxy = b.total_bounds
        span = max(maxx - minx, maxy - miny)
        scale = TARGET_SPAN_MM / span
        cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
        xf = lambda g: affine_transform(g, [scale, 0, 0, scale, -cx * scale, -cy * scale])
        b["geometry"] = b["geometry"].apply(xf)
        r["geometry"] = r["geometry"].apply(xf)
        wat["geometry"] = wat["geometry"].apply(xf)
        print(f"content bbox: {maxx-minx:.0f}m x {maxy-miny:.0f}m -> scale 1:{1/scale:.0f}")

        b["height_mm"] = b["height_m"] * METERS_TO_MM

        # base plate covering the tile's own content bbox (plus a hair of margin)
        pminx, pminy, pmaxx, pmaxy = b.total_bounds
        margin = 3.0
        plate = box(pminx - margin, pminy - margin, pmaxx + margin, pmaxy + margin)
        plate_mesh = trimesh.creation.extrude_polygon(plate, height=BASE_THICKNESS_MM, engine="earcut")

        # Engrave roads into the plate. IMPORTANT: buffer+union+extrude EACH
        # road line INDIVIDUALLY, not the unioned network as one polygon.
        # A real street grid's buffered-and-unioned ribbon is riddled with
        # holes (one per enclosed city block -- found 725 of them in the
        # downtown tile alone). Stripping those holes via Polygon(x.exterior)
        # (the previous approach) fed earcut a badly malformed shape whose
        # triangulated volume came out ~3x too large and didn't correspond to
        # the real road footprint -- the boolean difference "succeeded" but
        # cut the wrong area, leaving most actual road points solid with no
        # groove at all. Buffering each line separately is always hole-free
        # (a buffered line is a simple stadium shape), so earcut handles it
        # correctly every time; overlapping cut prisms are fine for a
        # boolean difference.
        cut_shapes = []
        n_road_cuts = 0
        for line in r["geometry"]:
            if line.is_empty or line.length == 0:
                continue
            ribbon = line.buffer(ROAD_GROOVE_WIDTH_MM / 2).intersection(plate)
            if ribbon.is_empty:
                continue
            parts = ribbon.geoms if isinstance(ribbon, BaseMultipartGeometry) else [ribbon]
            for part in parts:
                if part.is_empty or part.area <= 0:
                    continue
                prism = trimesh.creation.extrude_polygon(part, height=ROAD_GROOVE_DEPTH_MM + 1.0, engine="earcut")
                prism.apply_translation([0, 0, BASE_THICKNESS_MM - ROAD_GROOVE_DEPTH_MM])
                if prism.is_volume:
                    cut_shapes.append(prism)
                    n_road_cuts += 1
        print(f"road groove piece(s): {n_road_cuts}")

        # recess water areas -- same per-feature approach as roads, for the
        # same reason (avoid unioning into a possibly hole-bearing shape and
        # then stripping those holes before triangulating)
        n_water_cuts = 0
        for _, row in wat.iterrows():
            geom = row["geometry"]
            if row["kind"] == "line":
                geom = geom.buffer(3.0)  # ~3mm-wide printed river ribbon
            if geom.is_empty:
                continue
            geom = geom.intersection(plate)
            if geom.is_empty:
                continue
            parts = geom.geoms if isinstance(geom, BaseMultipartGeometry) else [geom]
            for part in parts:
                if part.is_empty or part.area <= 0:
                    continue
                prism = trimesh.creation.extrude_polygon(part, height=WATER_RECESS_MM + 1.0, engine="earcut")
                prism.apply_translation([0, 0, BASE_THICKNESS_MM - WATER_RECESS_MM])
                if prism.is_volume:
                    cut_shapes.append(prism)
                    n_water_cuts += 1
        print(f"water recess piece(s): {n_water_cuts}")

        if cut_shapes:
            plate_mesh.merge_vertices()
            for c in cut_shapes:
                c.merge_vertices()
            plate_mesh = trimesh.boolean.difference([plate_mesh] + cut_shapes, engine="manifold")

        # Buildings are placed on top of the plate by CONCATENATION, not a full
        # boolean union. A boolean union across thousands of separate building
        # solids proved unreliable (manifold3d silently failed to merge ~75% of
        # them into the main body, which very nearly caused three-quarters of
        # downtown's buildings to be dropped as "debris"). Each building mesh is
        # already a valid, independently watertight prism; concatenating them onto
        # the plate leaves some internal/overlapping faces where a building's base
        # coincides with the plate's volume, but every slicer rasterizes per-layer
        # filled area and handles this kind of overlap correctly for FDM printing.
        building_meshes = []
        n_skipped = 0
        for _, row in b.iterrows():
            geom = row["geometry"]
            polys = geom.geoms if isinstance(geom, BaseMultipartGeometry) else [geom]
            h = BASE_THICKNESS_MM + max(row["height_mm"], MIN_BUILDING_HEIGHT_MM)
            for poly in polys:
                if not isinstance(poly, Polygon) or poly.area <= 0:
                    continue
                poly = Polygon(poly.exterior)
                if not poly.is_valid or poly.area <= 0:
                    n_skipped += 1
                    continue
                try:
                    m = trimesh.creation.extrude_polygon(poly, height=h, engine="earcut")
                except Exception:
                    n_skipped += 1
                    continue
                building_meshes.append(m)
        if n_skipped:
            print(f"skipped {n_skipped} degenerate building footprint(s)")

        solid = trimesh.util.concatenate([plate_mesh] + building_meshes)
        solid.merge_vertices()

        out_path = f"{out_dir}/{tile_name}.stl"
        solid.export(out_path)
        print(f"wrote {out_path}: {len(building_meshes)} buildings placed, "
              f"watertight={solid.is_watertight}, bounds={solid.bounds.tolist()}")

        b[["id", "name", "height_mm", "geometry"]].to_file(f"{out_dir}/{tile_name}_buildings.geojson", driver="GeoJSON")
        if len(r):
            r.to_file(f"{out_dir}/{tile_name}_roads.geojson", driver="GeoJSON")


if __name__ == "__main__":
    for variant_name, path in VARIANTS.items():
        build_variant(variant_name, path)
    print("\ndone")
