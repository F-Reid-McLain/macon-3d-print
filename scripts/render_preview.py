import geopandas as gpd
import matplotlib.pyplot as plt

TILES = ["downtown_core", "college_hill", "mercer"]

fig, axes = plt.subplots(1, 3, figsize=(21, 8))
for ax, tile in zip(axes, TILES):
    b = gpd.read_file(f"output/{tile}_buildings.geojson")
    b.plot(ax=ax, column="height_mm", cmap="OrRd", edgecolor="black", linewidth=0.1, legend=False)
    try:
        r = gpd.read_file(f"output/{tile}_roads.geojson")
        r.plot(ax=ax, color="steelblue", linewidth=0.5)
    except Exception:
        pass
    ax.set_title(f"{tile} ({len(b)} buildings)")
    ax.set_axis_off()
    ax.set_aspect("equal")

fig.tight_layout()
fig.savefig("previews/tiles_top_down.png", dpi=150, facecolor="white")
print("saved previews/tiles_top_down.png")
