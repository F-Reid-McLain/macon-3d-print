import geopandas as gpd
import matplotlib.pyplot as plt

VARIANTS = ["osm", "ms", "hybrid"]
TILES = ["downtown_core", "college_hill", "mercer"]

fig, axes = plt.subplots(len(VARIANTS), len(TILES), figsize=(21, 21))
for i, variant in enumerate(VARIANTS):
    for j, tile in enumerate(TILES):
        ax = axes[i][j]
        b = gpd.read_file(f"output/{variant}/{tile}_buildings.geojson")
        b.plot(ax=ax, column="height_mm", cmap="OrRd", edgecolor="black", linewidth=0.1, legend=False)
        ax.set_title(f"{variant} / {tile} ({len(b)})", fontsize=10)
        ax.set_axis_off()
        ax.set_aspect("equal")

fig.tight_layout()
fig.savefig("previews/variant_comparison.png", dpi=140, facecolor="white")
print("saved previews/variant_comparison.png")
