# NOAA Mission Control dashboard

The Flask dashboard contains the benchmark NOAA-18/19 simulator, saved pass catalog, telemetry, image inspection, and WAV metadata tools. The **[current NOAA-19 mapping workflow](../../../../README.md)** processes the four dated root images on independent scanline geometry and optionally applies bounded coastline refinement.

## 1. Geometry and validation

The benchmark and root mapper are separate implementations. Both use SGP4, WGS-84 and Web Mercator. The full dashboard engine has an APT MIRP angle model. The NOAA-19 batch uses the existing root image metadata reader and root nearest-epoch archive selector. The benchmark dashboard also has legacy filename/audio and TLE fallback rules. Do not infer first-scan timing from another recording in the same directory. WAV metadata inspection does not decode a swath image.

The October benchmark's embedded timestamp is 2023-10-06 04:21:28 UTC. Coordinates generated from the model, including its inverse-projected landmark pixels, cannot independently measure absolute accuracy. The four-pass exporter reports held-out coastline residuals, acceptance decisions and the applied parameters in its manifest. Claims of exact coincidence across the entire swath or sub-kilometre absolute accuracy require independently measured control points.

## 2. Using the four-pass results

Run the geometry and refined batch commands in the linked root guide first. From this dashboard use `/noaa19` for the geometric composite and `/noaa19/refined` for the refinement decisions. The source PNGs, footprints, times and individual layer toggles remain available in the offline HTML exports.

## 3. Project Directory Structure

```text
noaa_satellite_georeferencing_project/
├── app.py                             # Interactive Flask Web Dashboard & REST API
├── main.py                            # Standalone CLI processing pipeline
├── requirements.txt                   # Python library dependencies
├── README.md                          # This documentation file
├── Capstone_Project_Summary.pdf       # 2-Page Executive Summary Report
├── Capstone_Project_Summary.html      # Styled HTML report source
│
├── component1_tle/                    # SGP4 TLE ephemeris loading & selection
│   ├── __init__.py
│   └── tle_selector.py               # Historical TLE parsing & nearest-epoch matching
│
├── component2_calculation/            # Orbital mechanics & coordinate geometry
│   ├── __init__.py
│   ├── sgp4_propagation.py           # SGP4 satellite trajectory propagation (ECI)
│   ├── coordinate_conversion.py       # ECI <-> ECEF (GMST rotation) & ECEF <-> Geodetic
│   ├── sensor_geometry.py             # LVLH sensor framing & NOAA MIRP 5-zone angles
│   ├── earth_intersection.py          # WGS-84 ray-ellipsoid quadratic intersection
│   └── calculate_scan.py              # Full scanline geolocation engine
│
├── component3_mapping/                # Conformal cartography & georeferencing
│   ├── __init__.py
│   ├── image_reader.py               # Image ingestion and metadata inspection
│   └── georeference_engine.py         # Conformal Web Mercator grid & generic pass pipeline
│
├── component4_audio/                  # Audio parsing & frequency inspection
│   ├── __init__.py
│   └── audio_parser.py               # .WAV audio header and SDR sampling metadata
│
├── data/                              # Natural Earth GeoJSON vector data
│   ├── ne_50m_coastline.geojson       # High-resolution world coastline vectors
│   ├── ne_50m_admin_0_boundaries.geojson # Country boundaries
│   ├── coastlines_swath.geojson       # Cropped regional coastlines
│   └── boundaries_swath.geojson       # Cropped regional borders
│
├── images/                            # Raw satellite passes & test imagery
│   └── NOAA19 2023-10-06  10-07AM HVCT False color Elevaton 53.jpg
│
├── tle/                               # Historical NORAD TLE archives
│   └── TLE_archive.txt               # Space-Track historical TLE sets for NOAA-18/19
│
├── static/                            # Web frontend assets
│   ├── css/                          # Stylesheets
│   ├── js/                           # JavaScript libraries
│   ├── style.css                     # Mission Control custom styling
│   ├── dashboard.js                  # Leaflet map logic, HUD updater, visualizer
│   ├── noaa19_georeferenced_overlay.png # Active high-res georeferenced swath overlay
│   ├── overlays/                     # Pre-computed pass overlays and metadata JSONs
│   └── uploads/                      # User-uploaded passes
│
└── templates/
    └── index.html                    # Mission Control HTML5 dashboard
```

---

## 4. Installation & Quickstart

### Prerequisites
* Python 3.9, 3.10, 3.11, or 3.12
* Windows, Linux, or macOS

### Step 1: Install Dependencies
Open your terminal in the project directory and install the required dependencies:
```bash
pip install -r requirements.txt
```

### Step 2: Run the Web Dashboard
Launch the Mission Control web application:
```bash
python app.py
```
Open your browser and navigate to:
```
http://127.0.0.1:5001
```

### Step 3: Run the Standalone CLI Georeferencing Pipeline
To run the automated calculations directly from the command line:
```bash
python main.py
```
This will:
1. Load the benchmark imagery and parse its acquisition timestamp.
2. Select the optimal TLE from `tle/TLE_archive.txt`.
3. Compute the Six Coordinate Pairs.
4. Ray-trace the dense WGS-84 coordinate grid.
5. Generate the conformal Web Mercator georeferenced swath overlay PNG.

---

## 5. Dashboard tools and routes

The benchmark dashboard can load archived overlays, inspect footprint points, navigate between a ground coordinate and a pixel, and inspect or upload pass metadata. Its six coordinate pairs are included in the overlay metadata.

| Request | Purpose |
|---|---|
| GET / | Dashboard |
| GET /api/overlay/metadata | Selected pass and coordinate metadata |
| GET /api/passes/list | Available pass catalog |
| GET /api/pass/<pass_id> | Select and inspect a saved pass |
| POST /api/upload/pass | Upload a supported pass |
| GET /api/verification/data | Model-projected landmarks |
| GET /noaa19 | Four-pass geometric composite |
| GET /noaa19/refined | Four-pass composite after refinement decisions |

The live dashboard uses online map resources. The generated four-pass HTML can be opened directly for an offline presentation. NOAA, NASA, NORAD/Space-Track and Natural Earth supply the underlying public reference data.
