"""Multi-Scale Global Land Cover Embedding Analysis (Python / Earth Engine API).

Reproduces the Google Earth Engine multi-scale temporal land-cover similarity
and area analysis (2017-2024) using Google DeepMind's AlphaEarth Foundations
annual semantic embeddings (``GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL``).
Supports multiple spatial boundary levels (Manual / Local Study Box, a custom
bounding box or polygon, Country, State/Province, or HydroSHEDS Level-4 Basin),
mirroring the GEE app's Draw Box / Draw Polygon regions. Reference similarity is
computed over the full 64-D embedding (the A01/A16/A63 RGB is display-only). Exports results to CSV, and
generates publication-ready figures.

Example:
    python python/global_lulc_analysis.py --lon 14.15 --lat 13.52 --region-level "Basin (Level 4)" --render-maps
    python python/global_lulc_analysis.py --lon 14.15 --lat 13.52 --bbox 13.04 12.44 15.26 14.39
    python python/global_lulc_analysis.py --lon 14.15 --lat 13.52 --polygon-file my_region.geojson
"""

from __future__ import annotations

import argparse
import json
from io import BytesIO
from pathlib import Path
from typing import Iterable

import ee
import matplotlib.pyplot as plt
import pandas as pd
import requests
from PIL import Image

DATASET_ID = "GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL"
BOUNDARY_DATASETS = {
    "Country": ("USDOS/LSIB_SIMPLE/2017", "country_na"),
    "State/Province": ("FAO/GAUL/2015/level1", "ADM1_NAME"),
    "Basin (Level 4)": ("WWF/HydroSHEDS/v1/Basins/hybas_lev04", "HYBAS_ID"),
}
REGION_LEVELS = ["Manual Drawing", "Country", "State/Province", "Basin (Level 4)"]

DEFAULT_BOUNDS = [
    [13.04163428981659, 14.394625579237691],
    [13.04163428981659, 12.440263628461715],
    [15.26087257106659, 12.440263628461715],
    [15.26087257106659, 14.394625579237691],
]
DEFAULT_MIN_LON, DEFAULT_MAX_LON = 13.04163428981659, 15.26087257106659
DEFAULT_MIN_LAT, DEFAULT_MAX_LAT = 12.440263628461715, 14.394625579237691
LOCAL_BOX_RADIUS_M = 50_000
VIS_PARAMS = {"min": -0.3, "max": 0.3, "bands": ["A01", "A16", "A63"]}


def format_coords(lat: float, lon: float) -> str:
    """Formats decimal coordinates with N/S and E/W hemisphere indicators."""
    lat_hem = "N" if lat >= 0 else "S"
    lon_hem = "E" if lon >= 0 else "W"
    return f"{abs(lat):.3f}\u00b0{lat_hem}, {abs(lon):.3f}\u00b0{lon_hem}"


def initialize_ee(project: str | None = None) -> None:
    """Initializes Google Earth Engine, triggering interactive auth if needed."""
    try:
        if project:
            ee.Initialize(project=project)
        else:
            ee.Initialize()
    except Exception:
        ee.Authenticate()
        if project:
            ee.Initialize(project=project)
        else:
            ee.Initialize()


def build_default_geometry() -> ee.Geometry:
    """Returns the default Lake Chad bounding polygon geometry."""
    return ee.Geometry.Polygon([DEFAULT_BOUNDS], proj=None, geodesic=False)


def resolve_region_geometry(
    point: ee.Geometry,
    region_level: str = "Manual Drawing",
    lon: float | None = None,
    lat: float | None = None,
) -> tuple[ee.Geometry, str]:
    """Resolves the enclosing boundary geometry and label for a reference point."""
    fallback = build_default_geometry()
    if region_level not in BOUNDARY_DATASETS:
        if lon is None or lat is None:
            coords = point.coordinates().getInfo()
            lon, lat = float(coords[0]), float(coords[1])
        in_default_box = (
            DEFAULT_MIN_LON <= lon <= DEFAULT_MAX_LON
            and DEFAULT_MIN_LAT <= lat <= DEFAULT_MAX_LAT
        )
        if in_default_box:
            return fallback, "Lake Chad Study Box"
        local_box = point.buffer(LOCAL_BOX_RADIUS_M).bounds(1)
        return local_box, f"Local Study Box ({format_coords(lat, lon)})"

    collection_id, name_prop = BOUNDARY_DATASETS[region_level]
    fc = ee.FeatureCollection(collection_id)
    selected = fc.filterBounds(point).first()
    resolved = ee.Feature(ee.Algorithms.If(selected, selected, ee.Feature(fallback)))

    label = region_level
    try:
        props = resolved.getInfo().get("properties", {})
        if name_prop in props and props[name_prop] is not None:
            label = f"{region_level}: {props[name_prop]}"
    except Exception:
        pass

    return resolved.geometry(), label


def geometry_from_bbox(
    min_lon: float, min_lat: float, max_lon: float, max_lat: float
) -> dict:
    """Returns a GeoJSON polygon dict for a bounding box (equivalent to Draw Box)."""
    return {
        "type": "Polygon",
        "coordinates": [[
            [min_lon, max_lat],
            [min_lon, min_lat],
            [max_lon, min_lat],
            [max_lon, max_lat],
            [min_lon, max_lat],
        ]],
    }


def load_polygon_geojson(path: Path) -> dict:
    """Loads a Polygon/MultiPolygon geometry from a GeoJSON file (equivalent to Draw Polygon)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("type") == "FeatureCollection":
        data = data["features"][0]
    if data.get("type") == "Feature":
        data = data["geometry"]
    if data.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("GeoJSON must contain a Polygon or MultiPolygon geometry.")
    return data


def geojson_center(geojson: dict) -> tuple[float, float]:
    """Returns the (lon, lat) center of a GeoJSON geometry's bounding box."""

    def _flatten(coords):
        if coords and isinstance(coords[0], (int, float)):
            yield coords
        else:
            for c in coords:
                yield from _flatten(c)

    pts = list(_flatten(geojson["coordinates"]))
    lons = [p[0] for p in pts]
    lats = [p[1] for p in pts]
    return (min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2


def get_annual_mosaic(
    dataset: ee.ImageCollection,
    year: int,
    geometry: ee.Geometry | None = None,
) -> ee.Image:
    """Returns the annual embedding mosaic for a given calendar year."""
    start = ee.Date.fromYMD(year, 1, 1)
    end = start.advance(1, "year")
    filtered = dataset.filterDate(start, end)
    if geometry is not None:
        filtered = filtered.filterBounds(geometry)
    return filtered.mosaic()


def run_temporal_analysis(
    lon: float,
    lat: float,
    region_level: str = "Manual Drawing",
    start_year: int = 2017,
    end_year: int = 2024,
    similarity_threshold: float = 0.9,
    point_scale_m: int = 10,
    area_scale_m: int = 100,
    custom_geojson: dict | None = None,
) -> tuple[pd.DataFrame, ee.Geometry, str]:
    """Computes annual cosine similarity and matching area (km^2) within an ROI.

    Args:
        lon: Longitude of the reference point in decimal degrees.
        lat: Latitude of the reference point in decimal degrees.
        region_level: One of ``Manual Drawing``, ``Country``, ``State/Province``,
            or ``Basin (Level 4)``.
        start_year: First year (also used as the reference embedding year).
        end_year: Final year (inclusive).
        similarity_threshold: Cosine similarity threshold defining matching pixels.
        point_scale_m: Sampling scale (meters) at the reference point.
        area_scale_m: Reduction scale (meters) for ROI area summation.
        custom_geojson: Optional user-drawn box/polygon (GeoJSON geometry dict).
            When given it overrides ``region_level``.

    Returns:
        Tuple of ``(dataframe, current_roi_geometry, region_label)``.
    """
    point = ee.Geometry.Point([lon, lat])
    if custom_geojson is not None:
        current_roi = ee.Geometry(custom_geojson, None, False)
        try:
            km2 = current_roi.area(10).divide(1e6).getInfo()
            region_label = f"Custom Region (~{round(km2):,} km\u00b2)"
        except Exception:
            region_label = "Custom Region"
    else:
        current_roi, region_label = resolve_region_geometry(
            point, region_level, lon=lon, lat=lat
        )
    analysis_bounds = current_roi.union(point, 1)
    dataset = ee.ImageCollection(DATASET_ID)

    ref_image = get_annual_mosaic(dataset, start_year, analysis_bounds)
    band_names = ref_image.bandNames()
    ref_embedding = ref_image.reduceRegion(
        reducer=ee.Reducer.first(),
        geometry=point,
        scale=point_scale_m,
    )
    ref_vector_img = ee.Image.constant(ref_embedding.values(band_names))

    year_list = ee.List.sequence(start_year, end_year)

    def _per_year(year_num: ee.ComputedObject) -> ee.Feature:
        year = ee.Number(year_num)
        date_start = ee.Date.fromYMD(year, 1, 1)
        date_end = date_start.advance(1, "year")

        current_img = (
            dataset.filterDate(date_start, date_end)
            .filterBounds(analysis_bounds)
            .mosaic()
        )
        # Full 64-D dot product; unit-length embeddings, so this equals cosine similarity.
        class_similarity = current_img.multiply(ref_vector_img).reduce(
            ee.Reducer.sum()
        )

        point_stats = class_similarity.reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=point_scale_m,
        )
        point_val = ee.Algorithms.If(
            point_stats.get("sum"), point_stats.getNumber("sum"), None
        )

        class_mask = class_similarity.gt(similarity_threshold).clip(current_roi)
        area_stats = (
            ee.Image.pixelArea()
            .updateMask(class_mask)
            .reduceRegion(
                reducer=ee.Reducer.sum(),
                geometry=current_roi,
                scale=area_scale_m,
                maxPixels=1e13,
            )
        )
        area_km2 = ee.Number(
            ee.Algorithms.If(area_stats.get("area"), area_stats.get("area"), 0)
        ).divide(1e6)

        return ee.Feature(
            None,
            {
                "year": year,
                "similarity": point_val,
                "area_km2": area_km2,
            },
        )

    fc = ee.FeatureCollection(year_list.map(_per_year))
    features = fc.getInfo()["features"]
    rows = [feat["properties"] for feat in features]
    df = pd.DataFrame(rows).sort_values("year").reset_index(drop=True)
    df["year"] = df["year"].astype(int)
    return df, current_roi, region_label


def plot_timeseries(
    df: pd.DataFrame,
    lon: float,
    lat: float,
    region_label: str,
    output_path: Path,
    start_year: int | None = None,
    threshold: float = 0.9,
) -> None:
    """Saves a two-panel figure mirroring the GEE Explorer charts."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if start_year is None:
        start_year = int(df["year"].min())

    fig, axes = plt.subplots(2, 1, figsize=(8, 7), sharex=True, dpi=200)
    fig.patch.set_facecolor("white")

    # Panel 1: POI Consistency
    ax1 = axes[0]
    ax1.plot(
        df["year"],
        df["similarity"],
        color="#d63000",
        linewidth=2.2,
        marker="o",
        markersize=5,
        label="similarity",
    )
    ax1.set_title(f"POI Consistency (vs {start_year} Ref)", fontsize=12, fontweight="bold")
    ax1.set_ylabel("Cosine Similarity", fontsize=10)
    ax1.set_ylim(0.7, 1.02)
    ax1.grid(True, linestyle="-", linewidth=0.5, alpha=0.4)
    ax1.legend(frameon=False, loc="upper right")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Panel 2: Land Cover Area
    ax2 = axes[1]
    ax2.plot(
        df["year"],
        df["area_km2"],
        color="#1a73e8",
        linewidth=2.2,
        marker="o",
        markersize=5,
        label="area_km2",
    )
    ax2.set_title(f"Land Cover Area (Similarity > {threshold:g})", fontsize=12, fontweight="bold")
    ax2.set_xlabel("Year", fontsize=10)
    ax2.set_ylabel("Area km\u00b2", fontsize=10)
    ax2.set_xticks(df["year"])
    ax2.grid(True, linestyle="-", linewidth=0.5, alpha=0.4)
    ax2.legend(frameon=False, loc="upper left")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.suptitle(
        f"Multi-Scale Land Cover Analysis ({region_label} | Ref: {format_coords(lat, lon)})",
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def fetch_ee_thumbnail(
    image: ee.Image,
    vis_params: dict,
    region: ee.Geometry,
    dimensions: int = 800,
) -> Image.Image:
    """Downloads an Earth Engine RGB thumbnail as a PIL Image."""
    url = image.visualize(**vis_params).getThumbURL(
        {"region": region.bounds(), "dimensions": dimensions, "format": "png"}
    )
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return Image.open(BytesIO(response.content))


def plot_year_comparison(
    years: Iterable[int],
    region: ee.Geometry,
    region_label: str,
    output_path: Path,
    dimensions: int = 800,
) -> None:
    """Generates a side-by-side embedding composite comparison figure."""
    years = list(years)
    dataset = ee.ImageCollection(DATASET_ID)

    fig, axes = plt.subplots(1, len(years), figsize=(6 * len(years), 6), dpi=200)
    if len(years) == 1:
        axes = [axes]

    for ax, year in zip(axes, years):
        img = get_annual_mosaic(dataset, year, region).clip(region)
        thumb = fetch_ee_thumbnail(img, VIS_PARAMS, region, dimensions=dimensions)
        ax.imshow(thumb)
        ax.set_title(f"{year} Embeddings (A01 / A16 / A63)", fontsize=12, fontweight="bold")
        ax.axis("off")

    fig.suptitle(
        f"Annual Satellite Embeddings — {region_label}",
        fontsize=14,
        fontweight="bold",
    )
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, bbox_inches="tight")
    plt.close(fig)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Multi-scale land cover analysis using Google Satellite Embeddings."
    )
    parser.add_argument("--lon", type=float, default=14.15, help="Reference longitude")
    parser.add_argument("--lat", type=float, default=13.52, help="Reference latitude")
    parser.add_argument(
        "--region-level",
        type=str,
        choices=REGION_LEVELS,
        default="Manual Drawing",
        help="Spatial boundary level for area aggregation",
    )
    region_group = parser.add_mutually_exclusive_group()
    region_group.add_argument(
        "--bbox",
        type=float,
        nargs=4,
        metavar=("MIN_LON", "MIN_LAT", "MAX_LON", "MAX_LAT"),
        help="Custom bounding box (equivalent to Draw Box in the GEE app); overrides --region-level",
    )
    region_group.add_argument(
        "--polygon-file",
        type=Path,
        help="GeoJSON file with a custom polygon (equivalent to Draw Polygon); overrides --region-level",
    )
    parser.add_argument("--start-year", type=int, default=2017, help="Reference start year")
    parser.add_argument("--end-year", type=int, default=2024, help="Final analysis year")
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.9,
        help="Cosine similarity threshold for area calculation",
    )
    parser.add_argument(
        "--project",
        type=str,
        default=None,
        help="Optional Google Cloud project ID for Earth Engine initialization",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("outputs"),
        help="Directory for CSV output",
    )
    parser.add_argument(
        "--figures-dir",
        type=Path,
        default=Path("figures"),
        help="Directory for generated figures",
    )
    parser.add_argument(
        "--render-maps",
        action="store_true",
        help="Also download and save side-by-side start vs end embedding map figure",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    initialize_ee(project=args.project)

    custom_geojson = None
    if args.bbox:
        custom_geojson = geometry_from_bbox(*args.bbox)
    elif args.polygon_file:
        custom_geojson = load_polygon_geojson(args.polygon_file)

    print(
        f"Running {args.region_level} embedding analysis for ({args.lon}, {args.lat}) "
        f"from {args.start_year} to {args.end_year}..."
    )
    df, current_roi, region_label = run_temporal_analysis(
        lon=args.lon,
        lat=args.lat,
        region_level=args.region_level,
        start_year=args.start_year,
        end_year=args.end_year,
        similarity_threshold=args.threshold,
        custom_geojson=custom_geojson,
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "lulc_embedding_timeseries.csv"
    df.to_csv(csv_path, index=False)
    print(f"Region: {region_label}")
    print(df.to_string(index=False))
    print(f"\nSaved time-series table to: {csv_path}")

    ts_fig_path = args.figures_dir / "lulc_timeseries.png"
    plot_timeseries(
        df,
        lon=args.lon,
        lat=args.lat,
        region_label=region_label,
        output_path=ts_fig_path,
        start_year=args.start_year,
        threshold=args.threshold,
    )
    print(f"Saved time-series figure to: {ts_fig_path}")

    if args.render_maps:
        map_fig_path = args.figures_dir / "lulc_comparison.png"
        plot_year_comparison(
            [args.start_year, args.end_year],
            region=current_roi,
            region_label=region_label,
            output_path=map_fig_path,
        )
        print(f"Saved embedding map comparison to: {map_fig_path}")


if __name__ == "__main__":
    main()
