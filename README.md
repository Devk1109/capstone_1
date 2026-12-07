# NOAA-19 pass mapping

## Run the four dated passes

From the repository root, with Python 3.10 or later, run:

```powershell
python -m pip install -r requirements.txt
python image_map_app.py --batch --output-dir mapped_overlays/geometry
python image_map_app.py --batch --georeference-mode refined --output-dir mapped_overlays/refined
python image_map_app.py
```

Open `mapped_overlays/geometry/map.html` or `mapped_overlays/refined/map.html` directly in a browser. Both exports contain their rasters and Natural Earth coastline vectors and work offline. The live map at `http://127.0.0.1:8000/` uses Leaflet and online basemap tiles. Its mode selector recalculates the layers. The command `python image_map_app.py` in the root prints single-image navigation coordinates. The separate Flask dashboard keeps its existing installation and launch commands in `UI/nocapp-add-on-work/`.

## Inputs and placement

* The root app scans `images/` recursively for JPEG and PNG files. It opens each file, reads its time, and deduplicates identical content. The four undated `user_pass_*.jpg` Flask examples are outside this input folder and excluded from this analysis.
* The existing reader checks an XMP UTC timestamp first, the WXtoImg GMT creation comment second, and a filename such as `NOAA19 2023-10-06  10-07AM HVCT False color Elevaton 53.jpg` third. The filename fallback interprets the minute in Asia/Kolkata. Metadata has priority over the clock printed in the filename. Each selected image prints its UTC value. The pipeline assumes this value is the acquisition time of the first retained scanline. Recording start, AOS and LOS can refer to different events.
* The existing nearest-epoch selector searches the local `tle/TLE_archive.txt`; epochs on either side of capture are eligible. Each manifest records both original TLE lines and the signed epoch gap. An audit reports malformed pairs returned by the reader, checksum issues and unexpected catalog IDs without altering its selection. The reader itself skips non-pair lines. The supplied archive contains 239 pairs for NORAD 33591.
* Each image is processed independently at two APT lines per second. SGP4 yields the TEME state for each row. The existing GMST rotation transforms it to Earth-fixed coordinates. The sensor frame uses ellipsoidal local vertical and orbit velocity expressed on Earth-fixed axes. APT MIRP breakpoints convert each active word to an across-track angle. Each ray intersects WGS-84, and the intersection is converted to geodetic latitude and longitude. Earth distances in the navigation model use kilometres. The map projection uses metres.
* Supported decoded layouts are 1040 columns (inclusive Earth-view columns 48–956), 909 Earth-view words, and the documented 940-column crop. The latter omits the first two active words. A raw dual-channel transmission, HRPT image, resized JPEG, or another crop needs a matching decoder calibration. The geometry assumes a north-up WXtoImg export and reverses both axes on ascending passes before applying transmission-order navigation. The Python geometry interface also supports acquisition-order images. All four supplied passes are southbound.
* Web Mercator resampling uses inverse scan-plane lookup with bilinear interpolation and a transparent invalid-pixel mask. Continuous longitude handles dateline crossings; Web Mercator limits coverage to about 85.05° latitude. Each timestamped layer has an outline and can be toggled. Layers are ordered oldest to newest. The old `pixel-anchor` option remains a compatibility alias for sensor placement.
* The implementation uses the project's direct SGP4 and GMST functions. It does not load a Skyfield timescale, Earth orientation measurements, satellite attitude telemetry or a terrain model. Python datetime handles UTC but cannot encode a leap second such as 23:59:60. No sample crosses one.

## Coastline refinement and interpretation

The optional refined mode derives candidate land/water edges from the rendered HVCT image using blue-water masking, luminance and saturation gradients, and bright-cloud suppression. The colour composite is not a calibrated spectral channel. The local reference is Natural Earth 1:50m. The metric averages reference-coast to candidate-edge distances in kilometres, capped at 40 km. An independent check would require measured image-pixel/landmark pairs. The legacy catalog's model-projected pixel locations cannot supply that check.

SciPy bounded Powell optimization perturbs time (±3 s), along-track position (±6 km), scan-angle scale (0.991–1.009) and roll (±0.28°). The time and along-track parameters are correlated and regularized. No free image homography is applied. Fits use geographic training blocks and separate held-out blocks, with boundary buffers. The search stops at convergence or 12 iterations. Acceptance requires improvement of at least 3% and 0.25 km on each partition, held-out error at most 10 km, separation from displaced-reference controls and at most 25 km of displacement on the sampled swath grid and fitting edges. A failed or ambiguous fit retains the geometric pixels. Three or more consistently signed proposals of magnitude ≥2 s flag timing for review. Defaults remain unchanged.

The batch writes `passes.json` (times, TLEs, footprints, modes, and decisions), an offline `map.html`, and PNG layers. Refined runs add per-pass iteration JSONs, geometry/decision comparison PNGs on identical axes, and `timing.json`. The UTC label always refers to the extracted timestamp. Optimized time shift is stored separately. Previously created exports can remain on disk; use the manifest from the run to identify its files.

## Visual checks

1. Toggle one pass at a time. Check the western India and Arabian Sea coasts at the center and near both scan edges.
2. Compare the same ground region in the paired PNG. Check the cyan coastline against visible land/water boundaries; clouds and inland edges can resemble a coast.
3. Verify the pass direction against the decoder metadata. Look for mirrored shorelines, telemetry stripes, broken edges, or a footprint crossing the long way around the map.
4. Use independent measured landmarks and first-scan timing to assess absolute accuracy before making a precision claim.

Instrument references: [NOAA KLM Users Guide, chapter 4](https://www.star.nesdis.noaa.gov/mirs/documents/0.0_NOAA_KLM_Users_Guide.pdf) and [EUMETSAT AVHRR/3](https://nwp-saf.eumetsat.int/site/software/aapp/aapp-overview/avhrr-3/).

## Reproduced results for the supplied images

All four images have an XMP UTC value also recorded in the WXtoImg comment. Holdout means geographically separate coastline blocks. The score is a capped coastline-to-detected-edge distance and is sensitive to clouds and image contrast.

| Date (2023) | First line UTC | Selected epoch UTC | Baseline km | Final km | Applied decision |
|---|---|---|---:|---:|---|
| July 5 | 04:42:04 | 00:41:13.921 | 15.94 | 15.94 | Geometry retained |
| July 18 | 05:25:08 | 03:08:04.664 | 19.81 | 19.81 | Geometry retained |
| July 26 | 05:29:40 | 13:23:59.618 | 10.81 | 10.81 | Geometry retained |
| October 6 | 04:21:28 | 03:46:27.444 | 5.89 | 5.06 | Bounded correction accepted |

October applied +1.529 s, +1.075 km along track, 1.001372 scan-angle scale and +0.01975° roll. Maximum sampled movement was 13.80 km. July candidates had weak held-out improvement and large residuals. The first-line-time assumption is still unverified. To validate it, compare the metadata time with a time-stamped recording and the first decoded synchronization line. To measure absolute placement, independently pick visible landmark pixels, reserve checkpoints across both edges and the center, and report along- and cross-track residuals against surveyed positions.

## Implementation files

| Area | Files |
|---|---|
| Entry points and time/TLE diagnostics | `image_map_app.py`, `main.py`, `component1_tle/tle_selector.py` |
| Scalar navigation and calibration | `component2_calculation/geolocation_service.py`, `component3_mapping/image_scan_calibration.py`, `component4_application/image_geolocation.py` |
| Dense navigation, optimization and exports | `component3_mapping/pass_geometry.py`, `component3_mapping/coast_refinement.py`, `component3_mapping/pass_map.py`, `component3_mapping/pass_comparison.py` |
| Live image mapper | `image_map_ui/index.html`, `image_map_ui/app.js` |
| Flask compatibility and docs | `app.py`, `main.py`, `templates/index.html`, and `README.md` in both `UI/nocapp-add-on-work/` and its `capstone_1-main/capstone_1-main/` copy |
| Root installation and instructions | `requirements.txt`, `README.md` |

## July timing investigation

Run `python timing_review.py` after producing the geometry batch to generate `mapped_overlays/timing_review/map.html`. This diagnostic uses the original per-image UTC and selected TLE. It tests propagation offsets from −100 to +100 seconds at two-second intervals without applying the usual 25 km refinement gate. The live mapper continues to use its normal bounded refinement. The diagnostic uses four geographically interleaved sets of 4° blocks. It fits the timing hypothesis on three sets and scores the fourth, repeating for all four. It measures equally weighted block-set mean coast-to-edge distance with a 90 km cap; these values use a different sampling and cap than the normal refinement metrics. Open the per-date comparison PNGs for the Gulf coast and diagnostics.json for the individual block scores. A timing-equivalent fit alone does not establish recording clock error.
