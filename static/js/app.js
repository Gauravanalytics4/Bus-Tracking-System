document.addEventListener("DOMContentLoaded", () => {
  lucide.createIcons();
  initCommon();
  const id = document.body.querySelector(".main-map")
    ? "student"
    : document.body.querySelector(".tracking-map")
      ? "tracking"
      : document.body.querySelector(".routes-map")
        ? "routes"
        : document.body.querySelector(".trip-map")
          ? "driver"
          : document.body.querySelector(".admin-map")
            ? "admin"
            : document.body.querySelector(".map-preview")
              ? "home"
              : null;
  if (id === "home") initHome();
  if (id === "student") initStudent();
  if (id === "tracking") initTracking();
  if (id === "routes") initRoutes();
  if (id === "driver") initDriver();
  if (id === "admin") initAdmin();
});
function initCommon() {
  document.querySelectorAll(".password-toggle").forEach((b) =>
    b.addEventListener("click", () => {
      const i = b.closest(".field").querySelector("input");
      i.type = i.type === "password" ? "text" : "password";
    }),
  );
  const menu = document.querySelector(".menu-btn"),
    nav = document.querySelector(".landing-nav nav");
  if (menu && nav)
    menu.addEventListener("click", () => nav.classList.toggle("open"));
}
function mapIcon(type = "bus") {
  const svg = type === "bus" ? '<i data-lucide="bus-front"></i>' : null;
  return L.divIcon({
    className: type === "bus" ? "leaflet-div-icon bus-marker" : "",
    html: svg
      ? `<div class="marker-bus">${svg}</div>`
      : '<div class="marker-stop"></div>',
    iconSize: type === "bus" ? [38, 38] : [18, 18],
    iconAnchor: type === "bus" ? [19, 38] : [9, 9],
  });
}
function baseMap(id, center = [25.2878, 82.996]) {
  if (typeof L === "undefined")
    throw new Error("Leaflet failed to load. Check your internet connection.");

  const container = document.getElementById(id);
  if (container) container.classList.add("map-loading-fallback");

  const m = L.map(id, {
    zoomControl: true,
    preferCanvas: true,
  }).setView(center, 13);

  const providers = [
    {
      url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
      attribution: "&copy; OpenStreetMap contributors",
    },
    {
      url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
      attribution: "&copy; Esri, OpenStreetMap contributors",
    },
  ];

  let providerIndex = 0;
  let tileErrors = 0;
  let tiles = L.tileLayer(providers[0].url, {
    maxZoom: 20,
    attribution: providers[0].attribution,
  }).addTo(m);

  tiles.on("load", () => {
    if (container) container.classList.remove("map-loading-fallback");
  });

  tiles.on("tileerror", () => {
    tileErrors += 1;
    if (tileErrors >= 3 && providerIndex < providers.length - 1) {
      providerIndex += 1;
      tileErrors = 0;
      m.removeLayer(tiles);
      tiles = L.tileLayer(providers[providerIndex].url, {
        maxZoom: 20,
        attribution: providers[providerIndex].attribution,
      }).addTo(m);
    }
  });

  window.setTimeout(() => m.invalidateSize(true), 100);
  window.setTimeout(() => m.invalidateSize(true), 500);
  window.addEventListener("resize", () => m.invalidateSize(false));
  return m;
}
async function getJSON(url, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  if (!["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
    const token = document.querySelector('meta[name="csrf-token"]')?.content;
    if (token) headers.set("X-CSRFToken", token);
  }
  const r = await fetch(url, { ...options, method, headers });
  const d = await r.json();
  if (!r.ok) throw new Error(d.message || "Request failed");
  return d;
}
async function loadBuses() {
  return getJSON("/api/buses");
}
async function loadRoutes() {
  return getJSON("/api/routes");
}
function initHome() {
  const m = baseMap("homeMap", [25.2878, 82.996]);
  m.scrollWheelZoom.disable();
  fetch("/api/buses")
    .then((r) => r.json())
    .then((buses) => {
      const b = buses.find((x) => x.latitude && x.longitude) || {
        latitude: 25.2878,
        longitude: 82.996,
        number: "BUS-101",
      };
      L.marker([b.latitude, b.longitude], { icon: mapIcon("bus") }).addTo(m);
      m.setView([b.latitude, b.longitude], 14);
    });
  const form = document.querySelector("#heroSearch");
  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = document.querySelector("#heroBusNumber").value.trim();
    location.href = q.includes("BUS") ? "/tracking" : "/tracking";
  });
}
async function initStudent() {
  const m = baseMap("studentMap");
  let buses = [],
    selected = null,
    markers = {};
  const list = document.querySelector("#busList"),
    search = document.querySelector("#studentBusSearch");
  async function refresh() {
    buses = await loadBuses();
    render();
  }
  function render() {
    const q = (search?.value || "").toUpperCase();
    const filtered = buses.filter(
      (b) => b.number.includes(q) || b.name?.toUpper.includes(q),
    );
    document.querySelector("#busCount").textContent =
      `${filtered.length} bus${filtered.length === 1 ? "" : "es"}`;
    list.innerHTML =
      filtered
        .map(
          (b) =>
            `<div class="bus-item ${selected === b.id ? "active" : ""}" data-id="${b.id}"><div class="bus-item-icon"><i data-lucide="bus-front"></i></div><div class="bus-item-info"><b>${b.number}</b><small>${b.route_name}</small></div><span class="bus-item-status">${b.status === "running" ? "LIVE" : "OFFLINE"}</span></div>`,
        )
        .join("") || '<p class="muted">No buses found</p>';
    lucide.createIcons();
    list
      .querySelectorAll(".bus-item")
      .forEach((el) =>
        el.addEventListener("click", () => selectBus(Number(el.dataset.id))),
      );
    Object.values(markers).forEach((x) => m.removeLayer(x));
    markers = {};
    buses.forEach((b) => {
      if (b.latitude && b.longitude) {
        markers[b.id] = L.marker([b.latitude, b.longitude], {
          icon: mapIcon("bus"),
        })
          .addTo(m)
          .bindPopup(`<b>${b.number}</b><br>${b.status}`);
      }
    });
  }
  async function selectBus(id) {
    selected = id;
    const b = buses.find((x) => x.id === id);
    if (!b) return;
    render();
    if (b.latitude && b.longitude) m.flyTo([b.latitude, b.longitude], 15);
    const eta = await getJSON(`/api/buses/${id}/eta`).catch(() => ({
      unavailable: true,
    }));
    const detail = document.querySelector("#busDetail");
    detail.innerHTML = `<div class="detail-top"><div><span class="status-chip ${b.status}">${b.status === "running" ? "Live tracking" : "Location unavailable"}</span><h3>${b.number}</h3><small class="muted">${b.route_name}</small></div></div><div class="detail-grid"><div><span>Next stop</span><strong>${eta.next_stop?.name || "Unavailable"}</strong></div><div><span>Distance</span><strong>${eta.next_stop ? eta.next_stop.distance_km + " km" : "—"}</strong></div><div><span>Est. arrival</span><strong>${eta.eta_minutes != null ? eta.eta_minutes + " min" : "—"}</strong></div></div>`;
    if (b.route_id) drawSelectedRoute(b.route_id, m);
  }
  async function drawSelectedRoute(routeId, m) {
    const routes = await loadRoutes(),
      route = routes.find((r) => r.id === routeId);
    if (!route) return;
    route.stops.forEach((s) =>
      L.marker([s.latitude, s.longitude], {
        icon: mapIcon("stop"),
        title: s.name,
      })
        .addTo(m)
        .bindPopup(s.name),
    );
    if (route.stops.length > 1)
      L.polyline(
        route.stops.map((s) => [s.latitude, s.longitude]),
        { color: "#2588e8", weight: 5, opacity: 0.8 },
      ).addTo(m);
  }
  search?.addEventListener("input", render);
  document.querySelector("#clearSearch")?.addEventListener("click", () => {
    search.value = "";
    render();
  });
  document.querySelector("#locateMe")?.addEventListener("click", () =>
    navigator.geolocation?.getCurrentPosition(
      (p) => m.flyTo([p.coords.latitude, p.coords.longitude], 14),
      () => alert("Location unavailable"),
    ),
  );
  await refresh();
  if (buses[0]) selectBus(buses[0].id);
  const socket = io();
  socket.on("bus_location", async () => {
    await refresh();
    if (selected) selectBus(selected);
  });
  setInterval(refresh, 15000);
}
async function initTracking() {
  const m = baseMap("trackingMap");
  let buses = await loadBuses(),
    routes = await loadRoutes(),
    selected = null,
    markers = {};
  const list = document.querySelector("#trackingBusList");
  function draw() {
    list.innerHTML = buses
      .map(
        (b) =>
          `<div class="bus-item ${selected === b.id ? "active" : ""}" data-id="${b.id}"><div class="bus-item-icon"><i data-lucide="bus-front"></i></div><div class="bus-item-info"><b>${b.number}</b><small>${b.status === "running" ? "Live location" : "Location unavailable"}</small></div></div>`,
      )
      .join("");
    lucide.createIcons();
    list
      .querySelectorAll(".bus-item")
      .forEach((el) =>
        el.addEventListener("click", () => selectBus(Number(el.dataset.id))),
      );
    Object.values(markers).forEach((x) => m.removeLayer(x));
    markers = {};
    buses.forEach((b) => {
      if (b.latitude && b.longitude)
        markers[b.id] = L.marker([b.latitude, b.longitude], {
          icon: mapIcon("bus"),
        })
          .addTo(m)
          .bindPopup(`<b>${b.number}</b>`);
    });
  }
  async function selectBus(id) {
    selected = id;
    const b = buses.find((x) => x.id === id);
    draw();
    if (b?.latitude && b.longitude) m.flyTo([b.latitude, b.longitude], 15);
    const route = routes.find((r) => r.id === b.route_id);
    if (route) {
      route.stops.forEach((s) =>
        L.marker([s.latitude, s.longitude], { icon: mapIcon("stop") })
          .addTo(m)
          .bindPopup(s.name),
      );
      L.polyline(
        route.stops.map((s) => [s.latitude, s.longitude]),
        { color: "#2588e8", weight: 5 },
      ).addTo(m);
    }
  }
  draw();
  if (buses[0]) selectBus(buses[0].id);
  const socket = io();
  socket.on("bus_location", async (payload) => {
    buses = await loadBuses();
    draw();
    if (payload.bus_id === selected) {
      const b = buses.find((x) => x.id === selected);
      if (b?.latitude) m.flyTo([b.latitude, b.longitude], 15);
    }
  });
}
async function initRoutes() {
  const m = baseMap("routesMap"),
    routes = await loadRoutes(),
    cards = document.querySelector("#routeCards");
  let selected = null,
    routeLayer = L.layerGroup().addTo(m);
  function select(route) {
    selected = route.id;
    routeLayer.clearLayers();
    cards
      .querySelectorAll(".route-card")
      .forEach((x) =>
        x.classList.toggle("active", Number(x.dataset.id) === selected),
      );
    if (!route.stops.length) return;
    const points = route.stops.map((s) => [s.latitude, s.longitude]);
    route.stops.forEach((s) =>
      L.marker(points[route.stops.indexOf(s)], { icon: mapIcon("stop") })
        .bindPopup(s.name)
        .addTo(routeLayer),
    );
    L.polyline(points, { color: "#2588e8", weight: 6 }).addTo(routeLayer);
    m.fitBounds(points, { padding: [30, 30] });
  }
  cards.innerHTML =
    routes
      .map(
        (r) =>
          `<article class="route-card" data-id="${r.id}"><span class="muted">ROUTE ${r.id}</span><h3>${r.name}</h3><p>${r.start} → ${r.destination}</p><p>${r.distance_km} km · ${r.estimated_minutes} min</p></article>`,
      )
      .join("") || "<p>No routes available</p>";
  cards
    .querySelectorAll(".route-card")
    .forEach((el) =>
      el.addEventListener("click", () =>
        select(routes.find((r) => r.id === Number(el.dataset.id))),
      ),
    );
  if (routes[0]) select(routes[0]);
}
function initDriver() {
  const m = baseMap("driverMap");
  let watchId = null;
  const busId = window.assignedBusId,
    start = document.querySelector("#startTracking"),
    stop = document.querySelector("#stopTracking");
  async function startTrip() {
    if (!busId) return alert("No bus is assigned");
    if (!navigator.geolocation) {
      gpsError("Geolocation is not supported");
      return;
    }
    try {
      await getJSON("/api/trips/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bus_id: busId }),
      });
      document.querySelector("#tripStatusBadge").textContent = "Running";
      watchId = navigator.geolocation.watchPosition(sendLocation, gpsError, {
        enableHighAccuracy: true,
        maximumAge: 3000,
        timeout: 15000,
      });
    } catch (e) {
      gpsError(e.message);
    }
  }
  async function sendLocation(pos) {
    const data = {
      bus_id: busId,
      latitude: pos.coords.latitude,
      longitude: pos.coords.longitude,
      accuracy: pos.coords.accuracy,
      speed: pos.coords.speed,
    };
    document.querySelector("#latitude").textContent = data.latitude.toFixed(6);
    document.querySelector("#longitude").textContent =
      data.longitude.toFixed(6);
    document.querySelector("#accuracy").textContent =
      Math.round(data.accuracy) + " m";
    document.querySelector("#gpsConnection").textContent = "Connected";
    document.querySelector("#gpsTopStatus").textContent = "GPS Live";
    document.querySelector("#gpsTime").textContent =
      "Updated " + new Date().toLocaleTimeString();
    document.querySelector("#gpsMessage").textContent =
      "Location updates are being sent automatically.";
    m.flyTo([data.latitude, data.longitude], 15);
    if (!window.driverMarker)
      window.driverMarker = L.marker([data.latitude, data.longitude], {
        icon: mapIcon("bus"),
      }).addTo(m);
    else window.driverMarker.setLatLng([data.latitude, data.longitude]);
    try {
      await getJSON("/api/location", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
    } catch (e) {
      gpsError(e.message);
    }
  }
  function gpsError(error) {
    const msg =
      typeof error === "string"
        ? error
        : error.message || "GPS location unavailable";
    document.querySelector("#gpsConnection").textContent =
      "Location unavailable";
    document.querySelector("#gpsMessage").textContent = msg;
    document.querySelector("#gpsTopStatus").textContent = "GPS unavailable";
  }
  async function stopTrip() {
    if (watchId != null) navigator.geolocation.clearWatch(watchId);
    watchId = null;
    if (busId)
      await getJSON("/api/trips/stop", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ bus_id: busId }),
      }).catch(() => {});
    document.querySelector("#tripStatusBadge").textContent = "Completed";
    document.querySelector("#gpsConnection").textContent = "Disconnected";
    document.querySelector("#gpsTopStatus").textContent = "GPS stopped";
  }
  start?.addEventListener("click", startTrip);
  stop?.addEventListener("click", stopTrip);
}
async function initAdmin() {
  const m = baseMap("adminMap");
  const buses = await loadBuses(),
    routes = await loadRoutes();
  buses.forEach((b) => {
    if (b.latitude && b.longitude)
      L.marker([b.latitude, b.longitude], { icon: mapIcon("bus") })
        .addTo(m)
        .bindPopup(b.number);
  });
  routes.forEach((r) => {
    if (r.stops.length)
      L.polyline(
        r.stops.map((s) => [s.latitude, s.longitude]),
        { color: "#2588e8", weight: 3, opacity: 0.6 },
      ).addTo(m);
  });
  const dialog = document.querySelector("#busDialog"),
    form = document.querySelector("#busForm");
  document.querySelector("#addBusBtn")?.addEventListener("click", () => {
    form.reset();
    document.querySelector("#busDialogTitle").textContent = "Add bus";
    dialog.showModal();
  });
  document.querySelectorAll(".bus-edit").forEach((b) =>
    b.addEventListener("click", () => {
      document.querySelector("#busDialogTitle").textContent = "Edit bus";
      form.elements.id.value = b.dataset.id;
      dialog.showModal();
    }),
  );
  document.querySelectorAll(".bus-delete").forEach((b) =>
    b.addEventListener("click", async () => {
      if (confirm("Delete this bus?")) {
        await getJSON("/api/admin/buses", {
          method: "DELETE",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: b.dataset.id }),
        });
        location.reload();
      }
    }),
  );
  document.querySelector("#saveBus")?.addEventListener("click", async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    const method = data.id ? "PUT" : "POST";
    await getJSON("/api/admin/buses", {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    })
      .then(() => location.reload())
      .catch((err) => alert(err.message));
  });
}
