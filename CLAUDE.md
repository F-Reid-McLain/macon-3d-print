# CLAUDE.md

Guidance for working in this repo.

## What this project is

A physically-printable 3D relief map of downtown Macon, GA, built from real OSM/Microsoft building footprints and real USGS terrain data. The deliverable is `output/print_ready/*.stl` — 21 tiles at a fixed 1:12,500 scale that physically assemble into one composite model. This repo is print-focused only; the interactive web version lives in the sibling `macon-3d-map` repo and has its own copy of the shared scripts (the two are expected to diverge over time, not stay in sync).

## Pipeline order matters

Each script in `scripts/` reads the previous step's output:

```
fetch_osm.py -> parse_osm.py -> filter_ms_footprints.py -> merge_footprints.py -> assign_zones.py -> build_grid.py -> build_assembly.py / render_assembly_diagrams.py
```

`build_grid.py`'s `BUILDINGS_PATH` constant (`data/buildings_hybrid_zoned.geojson`) is the canonical building dataset — always the output of the *full* chain above, not an earlier intermediate.

## Key constants worth knowing before touching `build_grid.py`

- `CENTER_LON, CENTER_LAT = -83.625, 32.833`, `RADIUS_M = 5614.34` — the circle's center/radius were derived from a user-drawn boundary on an official GDOT map, sized to fit inside Bibb County's real boundary. Don't casually change these without re-deriving.
- `MM_PER_M = 0.08` is the **fixed** real-world-to-mm scale shared across every tile — this is what makes the 21 tiles physically assemble into one consistent-scale model. Per-tile auto-fit scaling would break that; don't reintroduce it.
- `TERRAIN_MM_PER_M = MM_PER_M * 2.5` — the 2.5x vertical exaggeration was confirmed against test tiles as looking right; not arbitrary.
- Road/water grooves are cut by extruding and boolean-differencing **each line/polygon individually**, never after a `unary_union` of all roads first. Unioning first produces a polygon riddled with interior holes, which feeds `trimesh`'s `earcut` a malformed shape with roughly 3x the correct volume — this was a real, previously-fixed bug. If road grooves go missing or look oversized again, this is the first thing to check.

## Data you won't find in this repo

`data/`, `cache/`, and the intermediate `output/` subfolders (`grid/`, `colored/`, `hybrid/`, `terrain_test/`) are gitignored — they're large (the raw Microsoft Building Footprints download alone is ~1.2GB) and fully regenerable from the pipeline. Don't assume they exist; regenerate via the scripts in README.md if you need them.

## Testing changes

There's no test suite — verification is visual/geometric:
- `render_assembly_diagrams.py` and `render_preview.py` produce PNG previews; use these to sanity-check terrain/building placement after a pipeline change, rather than trusting numbers alone.
- For geometry correctness (e.g. "are the road grooves actually cut in"), load the STL with `trimesh` and check `mesh.is_volume` / `mesh.is_watertight`, or ray-test known road centerlines against the mesh surface.
