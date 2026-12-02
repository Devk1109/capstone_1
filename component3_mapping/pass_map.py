"""Export the composite in Web Mercator as a single offline HTML document."""

import base64
from html import escape
import json
import math
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
COASTLINE = PROJECT_ROOT / "UI/nocapp-add-on-work/data/ne_50m_coastline.geojson"
COLORS = ("#f0b44b", "#38c8de", "#b09aff", "#79cf85")


def _mercator_y(latitude):
    """SVG screen ordinate in degrees of projected arc, increasing southward."""
    angle = math.radians(max(-85.05112878, min(85.05112878, latitude)))
    return -math.degrees(math.asinh(math.tan(angle)))


def _coast_paths(extent):
    """Draw coastline features intersecting the map, keeping dateline segments local."""
    west, north_y, east, south_y = extent
    center = (west + east) / 2
    features = json.loads(COASTLINE.read_text(encoding="utf-8"))["features"]
    paths = []
    for feature in features:
        geometry = feature["geometry"]
        parts = geometry["coordinates"]
        if geometry["type"] == "LineString":
            parts = [parts]
        for part in parts:
            coordinates = np.asarray(part)
            longitude = np.degrees(np.unwrap(np.radians(coordinates[:, 0])))
            longitude += 360 * round((center - longitude.mean()) / 360)
            latitude = coordinates[:, 1]
            if _mercator_y(latitude.max()) > south_y or _mercator_y(latitude.min()) < north_y:
                continue
            for offset in (-360, 0, 360):
                x = longitude + offset
                if x.max() < west or x.min() > east:
                    continue
                points = " ".join(f"{lon:.5f},{_mercator_y(lat):.5f}" for lon, lat in zip(x, latitude))
                paths.append(f'<polyline points="{points}"/>')
    return "".join(paths)


def _image_path(record, directory):
    if record.get("overlay_path"):
        path = Path(record["overlay_path"])
        if path.is_file():
            return path
    url_path = unquote(urlsplit(record["overlay_url"]).path)
    for path in (PROJECT_ROOT / url_path.lstrip("/"), directory / url_path.lstrip("/"), directory / Path(url_path).name):
        if path.is_file():
            return path
    raise FileNotFoundError(f"Missing map raster {url_path}")


def write_map(records, output_path):
    """Embed separate chronological pass layers, controls and coastline reference."""
    output_path = Path(output_path)
    passes = sorted(records, key=lambda record: record["start_time_utc"])
    if not passes:
        raise ValueError("A map needs at least one georeferenced pass.")
    layers, controls, labels = [], [], []
    boxes = []
    first = passes[0]["bounds"]
    reference = (first["west"] + first["east"]) / 2
    for i, record in enumerate(passes):
        bounds = record["bounds"]
        center = (bounds["west"] + bounds["east"]) / 2
        shift = 360 * round((reference - center) / 360)
        left, right = bounds["west"] + shift, bounds["east"] + shift
        top, bottom = _mercator_y(bounds["north"]), _mercator_y(bounds["south"])
        boxes.append((left, top, right, bottom))
        points = [(lon + shift, _mercator_y(lat)) for lat, lon in record["footprint"]]
        outline = " ".join(f"{x:.6f},{y:.6f}" for x, y in points)
        color = COLORS[i % len(COLORS)]
        stamp = escape(record["start_time_utc"].replace("T", " ").replace("+00:00", " UTC"))
        name = escape(record["name"])
        data = base64.b64encode(_image_path(record, output_path.parent).read_bytes()).decode("ascii")
        layers.append(
            f'<g id="raster-{i}"><title>{name}</title><image x="{left}" y="{top}" '
            f'width="{right-left}" height="{bottom-top}" preserveAspectRatio="none" '
            f'href="data:image/png;base64,{data}"/></g>'
        )
        x, y = min(points, key=lambda p: p[1])
        labels.append(
            f'<g id="outline-{i}"><polygon fill="none" stroke="{color}" points="{outline}"/>'
            f'<text fill="{color}" x="{x}" y="{y}">{stamp}</text></g>'
        )
        controls.append(
            f'<label title="{name}"><input type="checkbox" data-pass="{i}" checked>'
            f'<i style="background:{color}"></i>{stamp}</label>'
        )
    west = min(b[0] for b in boxes)
    north_y = min(b[1] for b in boxes)
    east = max(b[2] for b in boxes)
    south_y = max(b[3] for b in boxes)
    pad = max(east - west, south_y - north_y) * 0.10 or 1.0
    extent = west - pad, north_y - pad, east + pad, south_y + pad
    width, height = extent[2] - extent[0], extent[3] - extent[1]
    view_box = f"{extent[0]} {extent[1]} {width} {height}"
    coast = _coast_paths(extent)
    document = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>NOAA-19 pass map</title>
<style>
* {{box-sizing:border-box}} body {{margin:0;background:#101a23;color:#ecf1f5;font:15px system-ui}}
main {{display:grid;grid-template-columns:minmax(215px,22%) 1fr;min-height:100vh}}
aside {{padding:20px}} h1 {{font-size:22px;margin:0 0 16px}} label {{display:block;margin:10px 0}}
input {{vertical-align:middle}} i {{display:inline-block;width:9px;height:9px;border-radius:50%;margin:0 6px}}
svg {{width:100%;height:100vh;background:#233341;touch-action:none;cursor:grab}} svg:active {{cursor:grabbing}}
polyline,polygon {{vector-effect:non-scaling-stroke;stroke-width:1.2}} text {{paint-order:stroke;stroke:#15222c;stroke-width:.12px;font:bold {width / 82:.5f}px sans-serif}}
button {{padding:5px 9px;margin:3px}} small {{display:block;margin-top:18px;color:#c4d6df}}
@media (max-width:650px) {{main {{display:block}} svg {{height:68vh}}}}
</style>
<main><aside><h1>NOAA-19 pass map</h1>{''.join(controls)}
<label>Image opacity <input type="range" id="opacity" min="0" max="100" value="70"></label>
<label><input type="checkbox" id="coast-toggle" checked> Reference coastlines</label>
<button id="zoom-in" aria-label="Zoom in">+</button><button id="zoom-out" aria-label="Zoom out">−</button>
<button id="reset">Fit all passes</button><small>Web Mercator · Natural Earth coastlines, 1:50m. Drag to pan.</small>
</aside><svg id="map" aria-label="Georeferenced satellite passes" viewBox="{view_box}" xmlns="http://www.w3.org/2000/svg">
<g id="rasters">{''.join(layers)}</g>
<g id="coasts" fill="none" stroke="#e6eff4">{coast}</g>{''.join(labels)}</svg></main>"""
    # Apply opacity per raster so overlaps remain independent.
    document += """
<script>
const svg=document.querySelector("svg"), box=svg.viewBox.baseVal, original=svg.getAttribute("viewBox");
const byId=(id)=>document.getElementById(id);
for(const item of document.querySelectorAll("[data-pass]")) item.onchange=()=>{
  for(const kind of ["raster","outline"]) byId(kind+"-"+item.dataset.pass).style.display=item.checked?"":"none";
};
const applyOpacity=()=>{ for(const raster of byId("rasters").children) raster.style.opacity=byId("opacity").value/100; };
byId("opacity").oninput=applyOpacity; applyOpacity();
byId("coast-toggle").onchange=(e)=>{byId("coasts").style.display=e.target.checked?"":"none";};
function zoom(factor) {
  const w=box.width*factor,h=box.height*factor;
  if(w<0.03||w>720)return;
  svg.setAttribute("viewBox",[box.x+(box.width-w)/2,box.y+(box.height-h)/2,w,h].join(" "));
}
byId("zoom-in").onclick=()=>zoom(0.7); byId("zoom-out").onclick=()=>zoom(1.4);
byId("reset").onclick=()=>svg.setAttribute("viewBox",original);
svg.onwheel=(e)=>{e.preventDefault();zoom(e.deltaY<0?0.85:1/0.85);};
let drag=null;
svg.onpointerdown=e=>{svg.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,box.x,box.y,svg.getScreenCTM().a];};
svg.onpointermove=e=>{if(drag){box.x=drag[2]+(drag[0]-e.clientX)/drag[4];box.y=drag[3]+(drag[1]-e.clientY)/drag[4];}};
svg.onpointerup=svg.onpointercancel=()=>{drag=null;};
</script></html>"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(document, encoding="utf-8")
    return output_path
