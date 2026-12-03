document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) window.lucide.createIcons();
  initCommon();
  initContactForm();
  const page = document.querySelector(".main-map") ? "student"
    : document.querySelector(".tracking-map") ? "tracking"
    : document.querySelector(".routes-map") ? "routes"
    : document.querySelector(".trip-map") ? "driver"
    : document.querySelector(".admin-map") ? "admin"
    : document.querySelector(".map-preview") ? "home" : null;
  const handlers = { home: initHome, student: initStudent, tracking: initTracking,
    routes: initRoutes, driver: initDriver, admin: initAdmin };
  if (page) Promise.resolve(handlers[page]()).catch((error) => showToast(error.message || "Unable to load this page.", "error"));
});

function escapeHTML(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (char) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}
function showToast(message, type = "info") {
  let region = document.querySelector("#toastRegion");
  if (!region) {
    region = document.createElement("div");
    region.id = "toastRegion";
    region.className = "toast-region";
    region.setAttribute("role", "status");
    region.setAttribute("aria-live", "polite");
    document.body.appendChild(region);
  }
  const item = document.createElement("div");
  item.className = "toast toast-" + type;
  item.textContent = message;
  region.appendChild(item);
  window.setTimeout(() => item.remove(), 5000);
}
function initCommon() {
  document.querySelectorAll(".password-toggle").forEach((button) => button.addEventListener("click", () => {
    const input = button.closest(".field")?.querySelector("input");
    if (input) input.type = input.type === "password" ? "text" : "password";
  }));
  const menu = document.querySelector(".menu-btn"), nav = document.querySelector(".landing-nav nav");
  if (menu && nav) menu.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    menu.setAttribute("aria-expanded", String(open));
  });
}
function initContactForm() {
  const form = document.querySelector("#contactForm");
  if (!form) return;
  const status = document.querySelector("#contactFormStatus");
  const submitButton = form.querySelector('button[type="submit"]');
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!form.elements.namedItem("access_key").value.trim()) {
      status.textContent = "Contact form is not configured. Add WEB3FORMS_ACCESS_KEY to your .env file.";
      status.className = "contact-status error";
      return;
    }
    submitButton.disabled = true;
    status.textContent = "Sending your message…";
    status.className = "contact-status";
    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        headers: { Accept: "application/json" },
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.success) {
        throw new Error(result.message || "Unable to send your message.");
      }
      form.reset();
      status.textContent = "Your message has been sent. Thank you!";
      status.className = "contact-status success";
    } catch (error) {
      status.textContent = error.message || "Unable to send your message. Please try again.";
      status.className = "contact-status error";
    } finally {
      submitButton.disabled = false;
    }
  });
}
function mapIcon(type = "bus") {
  const bus = type === "bus";
  return L.divIcon({ className: bus ? "leaflet-div-icon bus-marker" : "",
    html: bus ? '<div class="marker-bus"><i data-lucide="bus-front"></i></div>' : '<div class="marker-stop"></div>',
    iconSize: bus ? [38, 38] : [18, 18], iconAnchor: bus ? [19, 38] : [9, 9] });
}
function baseMap(id, center = [25.2878, 82.996]) {
  if (typeof L === "undefined") throw new Error("The map library could not load. Check your internet connection.");
  const container = document.getElementById(id);
  const map = L.map(id, { zoomControl: true, preferCanvas: true }).setView(center, 13);
  const sources = [
    { url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", attribution: "&copy; OpenStreetMap contributors" },
    { url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", attribution: "&copy; Esri, OpenStreetMap contributors" }
  ];
  let sourceIndex = 0, errors = 0;
  let tiles = L.tileLayer(sources[0].url, { maxZoom: 19, attribution: sources[0].attribution }).addTo(map);
  tiles.on("load", () => container?.classList.remove("map-loading-fallback"));
  tiles.on("tileerror", () => {
    errors += 1;
    if (errors >= 3 && sourceIndex < sources.length - 1) {
      sourceIndex += 1; errors = 0; map.removeLayer(tiles);
      tiles = L.tileLayer(sources[sourceIndex].url, { maxZoom: 19, attribution: sources[sourceIndex].attribution }).addTo(map);
    }
  });
  if (container) container.classList.add("map-loading-fallback");
  window.setTimeout(() => map.invalidateSize(true), 150);
  window.addEventListener("resize", () => map.invalidateSize(false), { passive: true });
  return map;
}
async function getJSON(url, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const token = document.querySelector('meta[name="csrf-token"]')?.content;
  if (token && !headers.has("X-CSRFToken")) headers.set("X-CSRFToken", token);
  const response = await fetch(url, { ...options, headers, credentials: "same-origin" });
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : {};
  if (!response.ok) throw new Error(data.message || ("Request failed (" + response.status + ")"));
  return data;
}
async function loadBuses() { return getJSON("/api/buses"); }
async function loadRoutes() { return getJSON("/api/routes"); }
function addBusMarker(map, bus, markers) {
  if (bus.latitude == null || bus.longitude == null) return;
  const point = [bus.latitude, bus.longitude];
  const popup = "<b>" + escapeHTML(bus.number) + "</b><br>" + escapeHTML(bus.status);
  if (markers[bus.id]) {
    markers[bus.id].setLatLng(point).setPopupContent(popup);
  } else {
    markers[bus.id] = L.marker(point, { icon: mapIcon("bus"), title: bus.number, alt: "Bus " + bus.number })
      .addTo(map).bindPopup(popup);
  }
}
function removeMissingMarkers(map, markers, buses) {
  const ids = new Set(buses.map((bus) => String(bus.id)));
  Object.keys(markers).forEach((id) => {
    if (!ids.has(id)) { map.removeLayer(markers[id]); delete markers[id]; }
  });
}
function addRouteToLayer(route, layer) {
  layer.clearLayers();
  if (!route || !Array.isArray(route.stops) || route.stops.length === 0) return;
  const points = route.stops.map((stop) => [stop.latitude, stop.longitude]);
  route.stops.forEach((stop) => L.marker([stop.latitude, stop.longitude], {
    icon: mapIcon("stop"), title: stop.name, alt: "Stop " + stop.name
  }).bindPopup(escapeHTML(stop.name)).addTo(layer));
  if (points.length > 1) L.polyline(points, { color: "#2588e8", weight: 5, opacity: .8 }).addTo(layer);
}
function initHome() {
  const map = baseMap("homeMap", [25.2878, 82.996]);
  map.scrollWheelZoom.disable();
  loadBuses().then((buses) => {
    const bus = buses.find((item) => item.latitude != null && item.longitude != null);
    if (bus) {
      L.marker([bus.latitude, bus.longitude], { icon: mapIcon("bus"), title: bus.number }).addTo(map);
      map.setView([bus.latitude, bus.longitude], 14);
      const preview = document.querySelector("#previewBus");
      if (preview) preview.textContent = bus.number;
    }
  }).catch(() => showToast("Live bus preview is temporarily unavailable."));
  document.querySelector("#heroSearch")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const query = document.querySelector("#heroBusNumber")?.value.trim();
    window.location.href = "/tracking" + (query ? "?bus=" + encodeURIComponent(query) : "");
  });
}
async function initStudent() {
  const map = baseMap("studentMap"), markers = {}, routeLayer = L.layerGroup().addTo(map);
  let buses = [], selected = null, routes = [];
  const list = document.querySelector("#busList"), search = document.querySelector("#studentBusSearch");
  async function refresh() {
    buses = await loadBuses();
    const filtered = buses.filter((bus) => (bus.number || "").toUpperCase().includes((search?.value || "").trim().toUpperCase())
      || (bus.name || "").toUpperCase().includes((search?.value || "").trim().toUpperCase()));
    document.querySelector("#busCount").textContent = filtered.length + " bus" + (filtered.length === 1 ? "" : "es");
    list.innerHTML = filtered.map((bus) =>
      '<button type="button" class="bus-item ' + (selected === bus.id ? "active" : "") + '" data-id="' + Number(bus.id) + '">' +
      '<span class="bus-item-icon"><i data-lucide="bus-front"></i></span><span class="bus-item-info"><b>' + escapeHTML(bus.number) +
      '</b><small>' + escapeHTML(bus.route_name) + '</small></span><span class="bus-item-status ' + (bus.location_fresh ? "fresh" : "stale") + '">' +
      (bus.location_fresh ? "LIVE" : "STALE") + '</span></button>').join("") || '<p class="muted">No buses match your search.</p>';
    window.lucide?.createIcons();
    list.querySelectorAll(".bus-item").forEach((element) => element.addEventListener("click", () => selectBus(Number(element.dataset.id))));
    buses.forEach((bus) => addBusMarker(map, bus, markers));
    removeMissingMarkers(map, markers, buses);
  }
  async function selectBus(id) {
    selected = id;
    const bus = buses.find((item) => item.id === id);
    if (!bus) return;
    await refresh();
    if (bus.latitude != null && bus.longitude != null) map.flyTo([bus.latitude, bus.longitude], 15);
    routes = routes.length ? routes : await loadRoutes();
    const route = routes.find((item) => item.id === bus.route_id);
    addRouteToLayer(route, routeLayer);
    const eta = await getJSON("/api/buses/" + id + "/eta").catch((error) => ({ unavailable: true, message: error.message }));
    const detail = document.querySelector("#busDetail");
    const status = bus.location_fresh ? "Live tracking" : "Location is stale or unavailable";
    detail.innerHTML = '<div class="detail-top"><div><span class="status-chip ' + (bus.location_fresh ? "running" : "offline") + '">' + status +
      '</span><h3>' + escapeHTML(bus.number) + '</h3><small class="muted">' + escapeHTML(bus.route_name) + '</small></div></div>' +
      '<div class="detail-grid"><div><span>Next stop</span><strong>' + escapeHTML(eta.next_stop?.name || "Unavailable") +
      '</strong></div><div><span>Distance</span><strong>' + (eta.distance_to_next_stop_km != null ? escapeHTML(eta.distance_to_next_stop_km) + " km" : "—") +
      '</strong></div><div><span>Est. arrival</span><strong>' + (eta.eta_minutes != null ? escapeHTML(eta.eta_minutes) + " min" : "—") + '</strong></div></div>' +
      '<p class="muted detail-note">' + escapeHTML(eta.message || (bus.last_seen ? "Last update: " + bus.last_seen : "No GPS update received yet.")) + '</p>';
  }
  search?.addEventListener("input", refresh);
  document.querySelector("#clearSearch")?.addEventListener("click", () => { search.value = ""; refresh(); });
  document.querySelector("#locateMe")?.addEventListener("click", () => {
    if (!navigator.geolocation) return showToast("Location is not supported by this browser.", "error");
    navigator.geolocation.getCurrentPosition((position) => map.flyTo([position.coords.latitude, position.coords.longitude], 15),
      () => showToast("Your location could not be accessed. Check browser permission and HTTPS.", "error"),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 });
  });
  await refresh();
  if (buses[0]) await selectBus(buses.find((bus) => bus.number === new URLSearchParams(location.search).get("bus"))?.id || buses[0].id);
  const socket = window.io ? io() : null;
  socket?.on("bus_location", async (payload) => {
    await refresh();
    if (selected && payload?.bus_id === selected) await selectBus(selected);
  });
  window.setInterval(() => refresh().catch(() => showToast("Bus list refresh failed. Retrying automatically.")), 15000);
}
async function initTracking() {
  const map = baseMap("trackingMap"), markers = {}, routeLayer = L.layerGroup().addTo(map);
  let buses = await loadBuses(), routes = await loadRoutes(), selected = null;
  const list = document.querySelector("#trackingBusList");
  function drawList() {
    list.innerHTML = buses.map((bus) => '<button type="button" class="bus-item ' + (selected === bus.id ? "active" : "") +
      '" data-id="' + Number(bus.id) + '"><span class="bus-item-icon"><i data-lucide="bus-front"></i></span><span class="bus-item-info"><b>' +
      escapeHTML(bus.number) + '</b><small>' + (bus.location_fresh ? "Live location" : "Last location unavailable") + '</small></span></button>').join("") ||
      '<p class="muted">No buses are registered yet.</p>';
    window.lucide?.createIcons();
    list.querySelectorAll(".bus-item").forEach((element) => element.addEventListener("click", () => selectBus(Number(element.dataset.id))));
    buses.forEach((bus) => addBusMarker(map, bus, markers));
    removeMissingMarkers(map, markers, buses);
  }
  async function selectBus(id) {
    selected = id; drawList();
    const bus = buses.find((item) => item.id === id);
    if (!bus) return;
    if (bus.latitude != null && bus.longitude != null) map.flyTo([bus.latitude, bus.longitude], 15);
    addRouteToLayer(routes.find((route) => route.id === bus.route_id), routeLayer);
  }
  async function refresh() { buses = await loadBuses(); drawList(); }
  drawList();
  const requested = new URLSearchParams(location.search).get("bus");
  const initial = buses.find((bus) => bus.number.toUpperCase() === (requested || "").toUpperCase()) || buses[0];
  if (initial) await selectBus(initial.id);
  const socket = window.io ? io() : null;
  socket?.on("bus_location", async (payload) => {
    await refresh();
    if (selected && payload?.bus_id === selected) await selectBus(selected);
  });
  window.setInterval(() => refresh().catch(() => showToast("Live bus list could not refresh.", "error")), 15000);
}
async function initRoutes() {
  const map = baseMap("routesMap"), routes = await loadRoutes(), cards = document.querySelector("#routeCards");
  const layer = L.layerGroup().addTo(map);
  function select(route) {
    cards.querySelectorAll(".route-card").forEach((card) => card.classList.toggle("active", Number(card.dataset.id) === route.id));
    addRouteToLayer(route, layer);
    if (route.stops.length) map.fitBounds(route.stops.map((stop) => [stop.latitude, stop.longitude]), { padding: [30, 30] });
  }
  cards.innerHTML = routes.map((route) => '<button type="button" class="route-card" data-id="' + Number(route.id) + '"><span class="muted">ROUTE ' +
    Number(route.id) + '</span><h3>' + escapeHTML(route.name) + '</h3><p>' + escapeHTML(route.start) + ' → ' + escapeHTML(route.destination) +
    '</p><p>' + escapeHTML(route.distance_km) + ' km · ' + escapeHTML(route.estimated_minutes) + ' min</p></button>').join("") ||
    '<p class="muted">No routes are available yet.</p>';
  cards.querySelectorAll(".route-card").forEach((card) => card.addEventListener("click", () => {
    const route = routes.find((item) => item.id === Number(card.dataset.id));
    if (route) select(route);
  }));
  if (routes[0]) select(routes[0]);
}
function initDriver() {
  const map = baseMap("driverMap"), busId = window.assignedBusId;
  let watchId = null, tripRunning = document.querySelector("#tripStatusBadge")?.textContent.trim().toLowerCase() === "running";
  const start = document.querySelector("#startTracking"), stop = document.querySelector("#stopTracking");
  function setStatus(top, connection, message) {
    document.querySelector("#gpsTopStatus").textContent = top;
    document.querySelector("#gpsConnection").textContent = connection;
    document.querySelector("#gpsMessage").textContent = message;
  }
  function gpsError(error) {
    const messages = { 1: "Location permission was denied. Allow location access in browser settings.",
      2: "Your device could not determine its location. Move to an area with better GPS reception.",
      3: "The location request timed out. The browser will retry on the next update." };
    const message = typeof error === "string" ? error : messages[error.code] || error.message || "GPS location unavailable.";
    setStatus("GPS unavailable", "Location unavailable", message);
    showToast(message, "error");
  }
  async function sendLocation(position) {
    const coords = position.coords;
    const data = { bus_id: busId, latitude: coords.latitude, longitude: coords.longitude,
      accuracy: coords.accuracy, speed: coords.speed };
    document.querySelector("#latitude").textContent = data.latitude.toFixed(6);
    document.querySelector("#longitude").textContent = data.longitude.toFixed(6);
    document.querySelector("#accuracy").textContent = Math.round(data.accuracy) + " m";
    document.querySelector("#gpsTime").textContent = "Updated " + new Date(position.timestamp).toLocaleTimeString();
    if (!window.driverMarker) window.driverMarker = L.marker([data.latitude, data.longitude], { icon: mapIcon("bus") }).addTo(map);
    else window.driverMarker.setLatLng([data.latitude, data.longitude]);
    map.setView([data.latitude, data.longitude], Math.max(map.getZoom(), 15));
    try {
      await getJSON("/api/location", { method: "POST", body: JSON.stringify(data) });
      setStatus("GPS live", "Connected", "Location updates are being sent while this trip is active.");
    } catch (error) { setStatus("GPS sync error", "Device location available", error.message); showToast(error.message, "error"); }
  }
  async function startTrip() {
    if (!busId) return showToast("No bus is assigned to this driver account.", "error");
    if (!navigator.geolocation) return gpsError("This browser does not support GPS location.");
    if (!window.isSecureContext && location.hostname !== "localhost") return gpsError("GPS requires HTTPS, or localhost during development.");
    start.disabled = true;
    try {
      await getJSON("/api/trips/start", { method: "POST", body: JSON.stringify({ bus_id: busId }) });
      tripRunning = true;
      document.querySelector("#tripStatusBadge").textContent = "Running";
      watchId = navigator.geolocation.watchPosition(sendLocation, gpsError, { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 });
      setStatus("Waiting for GPS", "Requesting location", "Allow location access when your browser asks.");
      stop.disabled = false;
    } catch (error) { showToast(error.message, "error"); start.disabled = false; }
  }
  async function stopTrip() {
    if (watchId != null && navigator.geolocation) navigator.geolocation.clearWatch(watchId);
    watchId = null;
    try {
      if (busId && tripRunning) await getJSON("/api/trips/stop", { method: "POST", body: JSON.stringify({ bus_id: busId }) });
      tripRunning = false;
      document.querySelector("#tripStatusBadge").textContent = "Completed";
      setStatus("GPS stopped", "Disconnected", "Trip ended. No more location updates will be sent.");
      start.disabled = false; stop.disabled = true;
    } catch (error) { showToast(error.message, "error"); }
  }
  start.disabled = !busId || tripRunning;
  stop.disabled = !busId || !tripRunning;
  if (tripRunning && busId) {
    setStatus("Trip active", "Waiting for GPS", "This trip is already running. Stop it before starting another.");
  }
  start?.addEventListener("click", startTrip);
  stop?.addEventListener("click", stopTrip);
}
async function initAdmin() {
  const map = baseMap("adminMap"), buses = await loadBuses(), routes = await loadRoutes(), markers = {};
  buses.forEach((bus) => addBusMarker(map, bus, markers));
  routes.forEach((route) => {
    if (route.stops.length > 1) L.polyline(route.stops.map((stop) => [stop.latitude, stop.longitude]),
      { color: "#2588e8", weight: 3, opacity: .6 }).addTo(map);
  });
  const dialog = document.querySelector("#busDialog"), form = document.querySelector("#busForm");
  document.querySelector("#addBusBtn")?.addEventListener("click", () => {
    form.reset(); form.elements.id.value = ""; document.querySelector("#busDialogTitle").textContent = "Add bus"; dialog.showModal();
  });
  document.querySelectorAll(".bus-edit").forEach((button) => button.addEventListener("click", () => {
    form.elements.id.value = button.dataset.id; form.elements.number.value = button.dataset.number || "";
    form.elements.name.value = button.dataset.name || ""; form.elements.capacity.value = button.dataset.capacity || 40;
    form.elements.route_id.value = button.dataset.routeId || "";
    document.querySelector("#busDialogTitle").textContent = "Edit bus"; dialog.showModal();
  }));
  document.querySelectorAll(".bus-delete").forEach((button) => button.addEventListener("click", async () => {
    if (!window.confirm("Delete this bus? Related records may prevent deletion.")) return;
    try { await getJSON("/api/admin/buses", { method: "DELETE", body: JSON.stringify({ id: button.dataset.id }) }); location.reload(); }
    catch (error) { showToast(error.message, "error"); }
  }));
  document.querySelector("#saveBus")?.addEventListener("click", async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form)), method = data.id ? "PUT" : "POST";
    try { await getJSON("/api/admin/buses", { method, body: JSON.stringify(data) }); location.reload(); }
    catch (error) { showToast(error.message, "error"); }
  });
}
