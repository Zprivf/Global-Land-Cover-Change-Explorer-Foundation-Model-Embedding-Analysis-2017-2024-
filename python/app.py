"""Interactive Streamlit app replicating the Multi-Scale Land Cover Explorer.

Provides a swipeable split-map comparison between two selected years of
``GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`` embeddings, multi-scale ROI selection
(Manual Drawing, Country, State/Province, HydroSHEDS Level-4 Basin), custom
Draw Box / Draw Polygon analysis regions (as in the GEE app), and live temporal
similarity and area (km^2) charts for any clicked map location. Similarity is
computed over the full 64-D embedding; the A01/A16/A63 RGB is display-only.

Run:
    streamlit run python/app.py
"""

from __future__ import annotations

import json

import ee
import folium
from folium.plugins import Draw, SideBySideLayers
import streamlit as st
from streamlit_folium import st_folium

from global_lulc_analysis import (
    DATASET_ID,
    REGION_LEVELS,
    VIS_PARAMS,
    format_coords,
    geojson_center,
    get_annual_mosaic,
    initialize_ee,
    run_temporal_analysis,
)

YEARS = list(range(2017, 2025))
DEFAULT_CENTER = (13.42, 14.15)
DEFAULT_POINT = (13.52, 14.15)  # (lat, lon)


@st.cache_resource
def init_earth_engine(project: str | None = None) -> bool:
    """Initializes Earth Engine once per Streamlit server session."""
    initialize_ee(project=project or None)
    return True


@st.cache_data(show_spinner=False)
def get_ee_tile_url(year: int) -> str:
    """Returns a global map tile URL template for the annual embedding RGB mosaic."""
    dataset = ee.ImageCollection(DATASET_ID)
    image = get_annual_mosaic(dataset, year)
    map_id_dict = image.getMapId(VIS_PARAMS)
    return map_id_dict["tile_fetcher"].url_format


@st.cache_data(show_spinner=True)
def compute_point_timeseries(
    lon: float,
    lat: float,
    region_level: str,
    threshold: float,
    custom_roi_json: str | None = None,
):
    """Cached wrapper around the multi-scale Earth Engine temporal analysis."""
    df, current_roi, region_label = run_temporal_analysis(
        lon=lon,
        lat=lat,
        region_level=region_level,
        start_year=YEARS[0],
        end_year=YEARS[-1],
        similarity_threshold=threshold,
        custom_geojson=json.loads(custom_roi_json) if custom_roi_json else None,
    )
    roi_geojson = current_roi.getInfo()
    return df, roi_geojson, region_label


def main() -> None:
    st.set_page_config(
        page_title="Multi-Scale Land Cover Explorer",
        layout="wide",
    )

    if "selected_point" not in st.session_state:
        st.session_state["selected_point"] = DEFAULT_POINT
    if "map_center" not in st.session_state:
        st.session_state["map_center"] = DEFAULT_CENTER
    if "map_key" not in st.session_state:
        st.session_state["map_key"] = 0
    if "custom_roi" not in st.session_state:
        st.session_state["custom_roi"] = None  # GeoJSON geometry dict from Draw Box/Polygon

    with st.sidebar:
        st.title("Multi-Scale Land Cover Explorer")
        st.markdown(
            "**How to Use:**\n"
            "- To plot a box, use the **rectangle** tool on the map and drag.\n"
            "- To plot a polygon, use the **polygon** tool, click vertices, and "
            "click the first vertex to finish.\n"
            "- To set a reference point, click anywhere on the map to compare "
            "similarity against.\n"
            "- To change comparison years, use **Left Year** / **Right Year**.\n"
            "- Or choose a Country / State / Basin **Region Level** instead of a "
            "drawn region.\n\n"
            "Calculates annual km\u00b2 change for that class within the region."
        )
        st.caption(
            "Note: background maps use 3 dimensions (A01, A16, A63) for RGB "
            "visualization, but analysis calculations use the full 64-dimensional "
            "embedding space."
        )
        st.divider()

        gcp_project = st.text_input(
            "Earth Engine Project ID (optional)",
            value="",
            help="Leave blank to use default Earth Engine credentials.",
        )

        region_level = st.selectbox("Region Level", REGION_LEVELS, index=0)

        col1, col2 = st.columns(2)
        with col1:
            left_year = st.selectbox("Left Year", YEARS, index=0)
        with col2:
            right_year = st.selectbox("Right Year", YEARS, index=len(YEARS) - 1)

        threshold = st.slider(
            "Cosine Similarity Threshold",
            min_value=0.70,
            max_value=0.99,
            value=0.90,
            step=0.01,
        )

        if st.button("Reset Box (Lake Chad Example)", use_container_width=True):
            st.session_state["selected_point"] = DEFAULT_POINT
            st.session_state["map_center"] = DEFAULT_CENTER
            st.session_state["custom_roi"] = None
            st.session_state["map_key"] += 1
            st.rerun()

    try:
        init_earth_engine(gcp_project.strip() or None)
    except Exception as exc:
        st.error(
            f"Earth Engine initialization failed: {exc}\n\n"
            "Run `earthengine authenticate` or provide a valid GEE Project ID."
        )
        st.stop()

    sel_lat, sel_lon = st.session_state["selected_point"]

    with st.sidebar:
        st.caption(f"Target Point: {format_coords(sel_lat, sel_lon)}")
        custom_roi = st.session_state["custom_roi"]
        with st.spinner("Processing region and temporal signature..."):
            df, roi_geojson, region_label = compute_point_timeseries(
                sel_lon,
                sel_lat,
                region_level,
                threshold,
                json.dumps(custom_roi) if custom_roi else None,
            )
        st.caption(f"Current ROI: {region_label}")

        st.subheader(f"POI Consistency (vs {YEARS[0]} Ref)")
        st.line_chart(df.set_index("year")[["similarity"]], color="#d63000")

        st.subheader(f"Land Cover Area (Similarity > {threshold:g}, km\u00b2)")
        st.line_chart(df.set_index("year")[["area_km2"]], color="#1a73e8")

    # Build swipeable Folium split map with ROI outline
    m = folium.Map(
        location=st.session_state["map_center"],
        zoom_start=9,
        tiles="Esri.WorldImagery",
    )

    left_layer = folium.TileLayer(
        tiles=get_ee_tile_url(left_year),
        attr="Google Earth Engine",
        name=f"{left_year} Embeddings",
        overlay=True,
        control=True,
    ).add_to(m)

    right_layer = folium.TileLayer(
        tiles=get_ee_tile_url(right_year),
        attr="Google Earth Engine",
        name=f"{right_year} Embeddings",
        overlay=True,
        control=True,
    ).add_to(m)

    SideBySideLayers(layer_left=left_layer, layer_right=right_layer).add_to(m)

    Draw(
        export=False,
        draw_options={
            "rectangle": True,
            "polygon": True,
            "polyline": False,
            "circle": False,
            "marker": False,
            "circlemarker": False,
        },
        edit_options={"edit": False, "remove": False},
    ).add_to(m)

    folium.GeoJson(
        roi_geojson,
        name="Current ROI",
        style_function=lambda _: {
            "color": "#ffd700",
            "weight": 2,
            "fillOpacity": 0.0,
        },
    ).add_to(m)

    folium.CircleMarker(
        location=[sel_lat, sel_lon],
        radius=6,
        color="#1a73e8",
        fill=True,
        fill_color="#1a73e8",
        popup=f"Target Class Reference ({sel_lat:.4f}, {sel_lon:.4f})",
    ).add_to(m)

    map_state = st_folium(
        m,
        width="100%",
        height=700,
        returned_objects=["last_clicked", "last_active_drawing"],
        key=f"map_{st.session_state['map_key']}",  # new key on reset clears drawn shapes
    )

    drawing = (map_state or {}).get("last_active_drawing")
    if drawing and drawing.get("geometry") and drawing["geometry"] != st.session_state["custom_roi"]:
        # New Draw Box / Draw Polygon region: move the reference point to the
        # region center so it always lies within the new analysis region.
        geometry = drawing["geometry"]
        lon_c, lat_c = geojson_center(geometry)
        st.session_state["custom_roi"] = geometry
        st.session_state["selected_point"] = (round(lat_c, 5), round(lon_c, 5))
        st.session_state["map_center"] = (lat_c, lon_c)
        st.rerun()

    if map_state and map_state.get("last_clicked"):
        clicked = map_state["last_clicked"]
        new_point = (round(clicked["lat"], 5), round(clicked["lng"], 5))
        if new_point != st.session_state["selected_point"]:
            st.session_state["selected_point"] = new_point
            st.session_state["map_center"] = new_point
            st.rerun()


if __name__ == "__main__":
    main()
