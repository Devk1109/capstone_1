"use strict";

document.addEventListener("DOMContentLoaded", () => {
  const byId = (id) => document.getElementById(id);
  const status = byId("status");
  if (!window.L) {
    status.textContent = "Leaflet could not be loaded. Open the batch HTML map for offline viewing.";
    return;
  }

  const map = L.map("map", { center: [32, 65], zoom: 4, minZoom: 2, maxZoom: 18 });
  const imagery = L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    { attribution: "Tiles &copy; Esri", maxZoom: 18 }
  ).addTo(map);
  const streets = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors", maxZoom: 19
  });
  const controls = L.control.layers({ "Satellite imagery": imagery, "Street map": streets }, {},
    { collapsed: false, autoZIndex: false }).addTo(map);
  const entries = new Map();
  const select = byId("pass-select");
  const mode = byId("georeference-mode");
  mode.value = document.documentElement.dataset.defaultMode === "refined" ? "refined" : "sensor";
  const opacity = byId("opacity-slider");
  const toggle = byId("overlay-toggle");
  const colors = ["#f0b44b", "#38c8de", "#b09aff", "#79cf85"];
  let requestNumber = 0;

  function utc(value) {
    return new Date(value).toISOString().replace("T", " ").replace(/(?:\.000)?Z$/, " UTC");
  }

  function visibility() {
    const visible = [...entries.values()].filter((e) => map.hasLayer(e.group)).length;
    toggle.checked = visible > 0 && visible === entries.size;
    toggle.indeterminate = visible > 0 && visible < entries.size;
  }

  function focusPass(zoom) {
    const item = entries.get(select.value);
    if (!item) return;
    const { pass, bounds } = item;
    const center = pass.center_point;
    const coords = center.latitude.toFixed(5) + "°, " + center.longitude.toFixed(5) + "°";
    byId("capture-time").textContent = byId("header-time").textContent = utc(pass.start_time_utc);
    byId("image-size").textContent = pass.source_resolution.join(" × ");
    byId("tle-count").textContent = pass.tle_line1.slice(2, 7);
    byId("center-coordinate").textContent = byId("header-center").textContent = coords;
    byId("center-pixel").textContent = "Row " + center.row + ", column " + center.column;
    byId("center-time").textContent = utc(center.timestamp_utc);
    byId("tle-epoch").textContent = utc(pass.tle_epoch_utc);
    byId("overlay-resolution").textContent = pass.overlay_resolution.join(" × ");
    byId("map-readout").textContent = pass.name;
    if (zoom) map.fitBounds(bounds, { padding: [30, 30], maxZoom: 9 });
  }

  function fitAll() {
    const extent = L.latLngBounds([]);
    for (const item of entries.values()) extent.extend(item.bounds);
    if (extent.isValid()) map.fitBounds(extent, { padding: [30, 30], maxZoom: 9 });
  }

  async function load() {
    const request = ++requestNumber;
    byId("loading-mask").classList.add("visible");
    status.textContent = "Calculating each pass independently.";
    try {
      const response = await fetch("/api/maps?mode=" + encodeURIComponent(mode.value));
      const result = await response.json();
      if (request !== requestNumber) return;
      if (!response.ok || !result.ok) throw new Error(result.error || response.statusText);
      if (!result.maps.length) throw new Error("No pass could be mapped.");
      const previous = select.value;
      for (const { group } of entries.values()) {
        controls.removeLayer(group);
        map.removeLayer(group);
      }
      entries.clear();
      select.replaceChildren();
      const passes = result.maps.sort((a, b) => a.start_time_utc.localeCompare(b.start_time_utc));
      const first = passes[0].bounds;
      const reference = (first.west + first.east) / 2;
      passes.forEach((pass, i) => {
        const b = pass.bounds;
        const shift = 360 * Math.round((reference - (b.west + b.east) / 2) / 360);
        const bounds = L.latLngBounds([b.south, b.west + shift], [b.north, b.east + shift]);
        const stamp = utc(pass.start_time_utc);
        const image = L.imageOverlay(pass.overlay_url, bounds, {
          opacity: Number(opacity.value) / 100, zIndex: i + 1, alt: pass.name
        });
        const group = L.layerGroup([image]);
        const line = pass.footprint.map(([lat, lon]) => [lat, lon + shift]);
        const edge = L.polygon(line, { fill: false, weight: 1.6, color: colors[i % colors.length] });
        edge.bindTooltip(stamp, { permanent: true, direction: "center" });
        group.addLayer(edge);
        entries.set(pass.id, { pass, bounds, image, group });
        group.addTo(map);
        controls.addOverlay(group, stamp);
        select.add(new Option(pass.name, pass.id));
      });
      visibility();
      select.value = entries.has(previous) ? previous : passes[passes.length - 1].id;
      focusPass(false);
      fitAll();
      const skipped = (result.skipped || []).map((s) => s.name + " (" + s.reason + ")");
      status.textContent = passes.length + " passes loaded." + (skipped.length ? " Skipped: " + skipped.join(", ") : "");
    } catch (error) {
      if (request === requestNumber) status.textContent = "Unable to load map: " + error.message;
    } finally {
      if (request === requestNumber) byId("loading-mask").classList.remove("visible");
    }
  }

  map.on("overlayadd overlayremove", visibility);
  map.on("mousemove", (event) => {
    const point = event.latlng.wrap();
    byId("cursor-position").textContent = point.lat.toFixed(4) + "°, " + point.lng.toFixed(4) + "°";
  });
  byId("fit-map").onclick = fitAll;
  byId("fit-swath").onclick = () => focusPass(true);
  select.onchange = () => focusPass(true);
  mode.onchange = load;
  opacity.oninput = () => {
    byId("opacity-value").textContent = opacity.value + "%";
    for (const { image } of entries.values()) image.setOpacity(Number(opacity.value) / 100);
  };
  toggle.onchange = () => {
    const show = toggle.checked;
    for (const { group } of entries.values()) {
      if (show) group.addTo(map);
      else map.removeLayer(group);
    }
    visibility();
  };
  load();
});
