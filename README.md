# Global Land Cover Change Explorer — AlphaEarth Foundations Semantic Embedding Analysis (2017–2025)

**Live App:** [Launch the Interactive Google Earth Engine Explorer](https://ee-fitsumeteshome.projects.earthengine.app/view/alphaearth-foundation-model-embedding--box-explorer)

An interactive geospatial analysis toolkit and Google Earth Engine application for tracking annual land cover dynamics (**2017–2025**) **anywhere on Earth** using Google DeepMind's **AlphaEarth Foundations** semantic embeddings (`GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL`).

The app opens on the **Lake Chad basin** as a built-in example, and lets you pan anywhere globally, draw your own bounding box, and click any known land-cover feature to map semantically similar pixels and quantify temporal differences from **2017 to 2025**.

---

## Example Case Study: Lake Chad Basin

![Lake Chad Land Cover Explorer](figures/lake_chad_explorer_app.jpg)

*Example output over Lake Chad: interactive split-panel comparison (2017 vs. 2024) rendered with embedding bands `A01`, `A16`, `A63`, alongside point-level cosine similarity and within-box matching area (km²) time series.*

---

## Overview

Traditional supervised land-cover classification requires labeled training samples for every class, region, and year. Because `GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL` encodes each 10 m pixel's annual multi-sensor Earth observation record (optical, radar, climate, elevation, and seasonal phenology) into a unit-length **64-dimensional AlphaEarth Foundations semantic representation**, this workflow works **anywhere in the world** with zero training labels:

1. **Interactive Region Selection (Global)**:
   - **GEE App (`gee/global_lulc_explorer.js`)**: Pan or zoom anywhere on Earth and click **Draw Box** to draw a custom bounding box (or use the default **Lake Chad** example box via **Reset Box**).
   - **Python CLI & Streamlit (`python/`)**: Query any global `--lon` / `--lat` coordinate and aggregate within the default/local study box (`Manual Drawing`: Lake Chad example box inside Lake Chad, or an automatic ~100 km × 100 km box around any global coordinate), **Country** (`USDOS/LSIB_SIMPLE/2017`), **State/Province** (`FAO/GAUL/2015/level1`), or **Basin (Level 4)** (`WWF/HydroSHEDS/v1/Basins/hybas_lev04`).
2. **One-Click Known LULC Reference Sampling**: Click any known land-cover feature (e.g., open water, wetland, irrigated cropland, forest, or urban built-up) to extract its 2017 64-D semantic embedding vector at `10 m` scale.
3. **Semantic Similarity Mapping (2017–2025)**: For each year from `2017` to `2025`, compute the pixel-wise dot product between that year's embedding mosaic and the 2017 reference vector (equivalent to cosine similarity since AlphaEarth embeddings are unit-normalized), identifying all pixels sharing the same semantic land-cover representation.
4. **Temporal Difference & Area Quantification**: Threshold similarity (`> 0.90` by default) within the active region and sum matching pixel areas at `100 m` scale to measure both **point-level persistence/transition** and **regional land-cover expansion or contraction (km²)** across `2017–2025`.

---

## Example Workflow: Click a Known LULC Feature to Map Similar Pixels & Temporal Change (2017–2025)

Because AlphaEarth embeddings capture semantic land-surface properties rather than raw single-date reflectance, **one click on a known land-cover pixel acts as a zero-shot classifier across space and time**:

1. **Pan to your region of interest & draw a box** (e.g., Lake Chad, the Amazon arc of deforestation, Nile Delta croplands, or an expanding coastal city).
2. **Click on a known LULC feature** in the map — for example, click an open-water pixel in Lake Chad (`14.15°E, 13.52°N`), or click a dense forest, paddy rice, or urban pixel anywhere on Earth.
3. **Map semantically similar pixels**: The tool retrieves that pixel's 2017 AlphaEarth 64-D semantic vector and computes pixel-wise cosine similarity against every pixel in your bounding box/region for each year (`2017–2025`), matching pixels whose similarity exceeds the threshold (`> 0.90`).
4. **Inspect temporal differences (2017–2025)**:
   - **Swipe comparison (`2017` vs. `2025`)**: Visually compare semantic embedding shifts (`A01`, `A16`, `A63`) between the start and end years.
   - **POI Consistency chart**: A cosine similarity drop at the clicked pixel (e.g., from `1.00` toward `< 0.85`) signals a local land-cover transition (such as forest clearing, wetland drying, or urbanization).
   - **Land Cover Area (km²) chart**: Tracks year-by-year expansion or shrinkage of all semantically matching pixels within your study boundary from `2017` to `2025`.

You can reproduce the exact same workflow programmatically for any global coordinate — for instance, tracking open water in the Lake Chad Basin (`2017–2025`) or urban/forest change anywhere else:

```bash
# Lake Chad open-water example (2017–2025) at Basin Level 4
python python/global_lulc_analysis.py --lon 14.15 --lat 13.52 --region-level "Basin (Level 4)" --start-year 2017 --end-year 2025 --render-maps

# Custom global example (e.g., forest pixel in the Amazon, automatic ~100 km local box)
python python/global_lulc_analysis.py --lon -60.02 --lat -3.11 --start-year 2017 --end-year 2025 --threshold 0.90 --render-maps
```

---

## Repository Structure

```text
global-land-cover-change-explorer/
├── gee/
│   └── global_lulc_explorer.js     # Google Earth Engine Code Editor / App script (global + Draw Box)
├── python/
│   ├── global_lulc_analysis.py     # Python CLI for EE temporal analysis, CSV export & figures
│   └── app.py                      # Interactive Streamlit + Folium split-map web app
├── figures/
│   └── lake_chad_explorer_app.jpg  # Example figure (Lake Chad split-panel explorer & charts)
├── requirements.txt                # Python dependencies
├── .gitattributes
├── .gitignore
├── LICENSE
└── README.md
```

---

## Quick Start

### 1. Google Earth Engine (Live GEE App or Code Editor — Works Globally)

**Option A — Launch Directly in Browser:**
Open the [AlphaEarth Foundation Model Embedding Box Explorer](https://ee-fitsumeteshome.projects.earthengine.app/view/alphaearth-foundation-model-embedding--box-explorer) (no Earth Engine setup required).

**Option B — Run in the GEE Code Editor:**
1. Open the [Google Earth Engine Code Editor](https://code.earthengine.google.com/).
2. Copy the contents of [`gee/global_lulc_explorer.js`](gee/global_lulc_explorer.js) into the editor and click **Run** (starts on the Lake Chad example).

**Using the App:**
1. Use the **Left Year** and **Right Year** dropdowns with the horizontal wipe slider to compare annual embedding composites (`A01`, `A16`, `A63`) anywhere on the globe.
2. Click **Draw Box**, then click and drag a rectangle over any region in the world to set your custom analysis area (or click **Reset Box** to return to the Lake Chad example).
3. Click anywhere on the left map to pick a reference land-cover point and update the **POI Consistency (vs 2017 Ref)** and **Land Cover Area (Similarity > 0.9)** charts.

---

### 2. Python Setup

Install dependencies in a virtual environment:

```bash
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows (PowerShell):
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
earthengine authenticate
```

#### Option A: Run CLI Analysis & Generate Figures

Pass any global coordinates (`--lon`, `--lat`), or run with the Lake Chad example coordinates below:

```bash
python python/global_lulc_analysis.py --lon 14.15 --lat 13.52 --region-level "Basin (Level 4)" --render-maps
```

Optional flags:
- `--lon`, `--lat`: Reference point coordinates anywhere globally (defaults to Lake Chad example `14.15, 13.52`)
- `--region-level`: `Manual Drawing` (default), `Country`, `State/Province`, or `Basin (Level 4)`
- `--start-year 2017 --end-year 2025`: Analysis window
- `--threshold 0.9`: Cosine similarity threshold for area summation
- `--project YOUR_GCP_PROJECT`: Google Cloud project ID for Earth Engine initialization
- `--render-maps`: Also downloads and saves a side-by-side start vs. end embedding composite figure (`figures/lulc_comparison.png`)

Outputs:
- `outputs/lulc_embedding_timeseries.csv`
- `figures/lulc_timeseries.png`
- `figures/lulc_comparison.png` (when `--render-maps` is passed)

#### Option B: Launch the Interactive Streamlit Explorer

```bash
streamlit run python/app.py
```

Provides a swipeable global split-map comparison (`folium.plugins.SideBySideLayers`), multi-scale **Region Level** selector, ROI boundary overlay, adjustable similarity threshold slider, and click-to-analyze charts starting from the Lake Chad example.

---

## Data Attribution

- **Satellite Embeddings**: **AlphaEarth Foundations** `GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL` (global annual semantic embeddings, 2017–2025) via Google Earth Engine.
- **Administrative & Basin Boundaries** (used in Python tools): `USDOS/LSIB_SIMPLE/2017`, `FAO/GAUL/2015/level1`, and `WWF/HydroSHEDS/v1/Basins/hybas_lev04`.
- **Default Example Bounds**: Lake Chad basin polygon (`[13.0416, 12.4403]` to `[15.2609, 14.3946]`).

## License

This project is released under the [MIT License](LICENSE).
