"""Interactive Streamlit app replicating the Multi-Scale Land Cover Explorer.

Provides a swipeable split-map comparison between two selected years of
``GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`` embeddings, multi-scale ROI selection
(Manual Drawing, Country, State/Province, HydroSHEDS Level-4 Basin), and live
temporal similarity and area (km^2) charts for any clicked map location.

Run:
    streamlit run python/app.py
"""

from __future__ import annotations

import ee
import folium
from folium.plugins import SideBySideLayers
import streamlit as st
from streamlit_folium import st_folium

from global_lulc_analysis import (
    DATASET_ID,
    REGION_LEVELS,
    VIS_PARAMS,
    format_coords,
    get_annual_mosaic,
    initialize_ee,
    run_temporal_analysis,
)

YEARS = list(range(2017, 2026))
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
):
    """Cached wrapper around the multi-scale Earth Engine temporal analysis."""
    df, current_roi, region_label = run_temporal_analysis(
        lon=lon,
        lat=lat,
        region_level=region_level,
        start_year=YEARS[0],
        end_year=YEARS[-1],
        similarity_threshold=threshold,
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

    with st.sidebar:
        st.title("Multi-Scale Land Cover Explorer")
        st.markdown(
            "1. Choose a **Region Level**.\n"
            "2. Click the map to select a region and land-cover type.\n\n"
            "Calculates annual km\u00b2 change for that class within the boundary."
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

        if st.button("Reset to Lake Chad Example", use_container_width=True):
            st.session_state["selected_point"] = DEFAULT_POINT
            st.session_state["map_center"] = DEFAULT_CENTER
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
        with st.spinner("Processing region and temporal signature..."):
            df, roi_geojson, region_label = compute_point_timeseries(
                sel_lon, sel_lat, region_level, threshold
            )
        st.caption(f"Current ROI: {region_label}")

        st.subheader("Class Consistency (Similarity)")
        st.line_chart(df.set_index("year")[["similarity"]], color="#d63000")

        st.subheader("Area in km\u00b2 within Region")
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

    folium.GeoJson(
        roi_geojson,
        name="Current ROI",
        style_function=lambda _: {
            "color": "#FF0000",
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

    map_state = st_folium(m, width="100%", height=700, returned_objects=["last_clicked"])

    if map_state and map_state.get("last_clicked"):
        clicked = map_state["last_clicked"]
        new_point = (round(clicked["lat"], 5), round(clicked["lng"], 5))
        if new_point != st.session_state["selected_point"]:
            st.session_state["selected_point"] = new_point
            st.session_state["map_center"] = new_point
            st.rerun()


if __name__ == "__main__":
    main()
