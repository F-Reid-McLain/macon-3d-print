# Macon 3D Print

A physically 3D-printable relief map of downtown Macon, Georgia — real USGS terrain (2.5x vertically exaggerated), building footprints hybridized from OpenStreetMap and Microsoft's US Building Footprints dataset, and road/water grooves cut into the terrain. Output is a fixed-scale (1:12,500) 21-tile grid sized to fit within Bibb County's real boundary, small enough that several tiles print together on a standard bed (designed around an Elegoo Centauri Carbon's 256×256×256mm build volume).

## What's here

- **`output/print_ready/*.stl`** — the 21 individual print-ready tiles. Each tile is a square (or, at the disk's circular edge, a curved partial-square) clipped to the overall circle, at real terrain height, with roads and water grooved in.
- **`previews/*.png`** — assembly diagrams (assembled + exploded views), a color-coded rendering of the whole area, terrain/footprint QA renders, and a few pipeline comparison images from development.
- **`scripts/`** — the full data pipeline, from raw OSM/Microsoft footprints through to the final tile STLs.

## Pipeline (run from the project root)

```
python3 scripts/fetch_osm.py            # Overpass query -> data/osm_raw.json
python3 scripts/parse_osm.py             # -> data/buildings_raw.geojson, roads_raw.geojson, water_raw.geojson, parking_raw.geojson
python3 scripts/filter_ms_footprints.py  # clips Microsoft's US Building Footprints to our extent -> data/ms_footprints_macon.geojson
python3 scripts/merge_footprints.py      # OSM + Microsoft hybrid match -> data/buildings_hybrid.geojson
python3 scripts/assign_zones.py          # neighborhood height-zone correction -> data/buildings_hybrid_zoned.geojson
python3 scripts/build_grid.py            # the main tile-grid builder -> output/grid/tile_*.stl
python3 scripts/build_assembly.py        # combines tiles into assembled/exploded preview models
python3 scripts/render_assembly_diagrams.py
```

`filter_ms_footprints.py` needs Microsoft's [US Building Footprints](https://github.com/microsoft/USBuildingFootprints) GeoJSON for Georgia downloaded locally first (not included here — it's ~1.2GB raw). `fetch_osm.py` also needs real USGS elevation data fetched via `py3dep` into `data/dem_10m.tif` (see `scripts/build_grid.py` for the exact path expected).

None of `data/`, `cache/`, or the intermediate `output/` subfolders (`grid/`, `colored/`, `hybrid/`, `terrain_test/`) are checked in — they're all regenerable from the pipeline above and mostly large (the full raw dataset is multiple GB).

## Scale & key facts

- **Scale**: fixed 1:12,500 across every tile (`MM_PER_M = 0.08`), so all 21 tiles share one consistent real-world scale and physically assemble into one composite city model.
- **Terrain exaggeration**: 2.5x vertical (real USGS elevation data, not flat).
- **Extent**: a circle of radius ~5.6km centered on downtown Macon, sized to fit within Bibb County's real boundary.
- **Building heights**: real tagged heights where OSM has them (~0.36% of buildings); otherwise neighborhood-zone-corrected estimates based on footprint area percentile tiers.

## Related project

The interactive, color-coded, browser-based version of this same map lives in a separate repo: **macon-3d-map**. That project shares the same data pipeline (as a set of copied, independently-evolving scripts) but is heading in a very different direction — full free-roam navigation, eventually a much larger area, and live data overlays — rather than physical printing.
