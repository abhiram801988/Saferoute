(function () {
  const api = window.SafeRouteApi;
  const page = new URLSearchParams(window.location.search).get("page") || "live";
  const content = document.getElementById("operations-content");
  const alertBox = document.getElementById("operations-alert");
  const refresh = document.getElementById("operations-refresh");
  const title = document.getElementById("operations-title");

  document.querySelectorAll("[data-section]").forEach((link) => {
    link.classList.toggle("active", link.dataset.section === page);
  });

  const titles = {
    live: "Live Tracking",
    attendance: "Student Attendance",
    alerts: "Safety Alerts",
    reports: "Reports",
    settings: "Settings",
  };
  title.textContent = titles[page] || "Operations";

  async function load() {
    refresh.disabled = true;
    alertBox.hidden = true;
    try {
      const { data } = await api.request("/operations");
      if (page === "live") renderLive(data);
      if (page === "attendance") renderAttendance(data);
      if (page === "alerts") renderAlerts(data);
      if (page === "reports") renderReports(data);
      if (page === "settings") renderSettings(data);
    } catch (error) {
      alertBox.textContent = error.message;
      alertBox.hidden = false;
    } finally {
      refresh.disabled = false;
    }
  }

  function renderLive(data) {
    content.innerHTML = `
      <div class="row g-3">
        <div class="col-lg-9"><div class="card"><div class="card-body p-2"><div id="fleet-map" style="height:560px;border-radius:.5rem;background:#e9eef5"></div></div></div></div>
        <div class="col-lg-3">
          <div class="card mb-3"><div class="card-body"><div class="text-muted small">Active buses</div><div class="fs-3 fw-bold">${data.summary.active_buses}</div></div></div>
          <div class="card"><div class="card-body"><h2 class="h6">Fleet</h2><div id="fleet-list"></div></div></div>
        </div>
      </div>`;
    const fleetList = document.getElementById("fleet-list");
    fleetList.innerHTML = data.live_buses.length
      ? data.live_buses.map((bus) => `
        <div class="border-bottom py-2">
          <strong>Bus ${bus.bus_code}</strong>
          <div class="small text-muted">${bus.students} students · ${bus.location ? `${bus.location.speed_kmh || 0} km/h` : "No GPS"}</div>
        </div>`).join("")
      : '<div class="text-muted small">No buses registered.</div>';

    if (!window.L) return;
    const map = L.map("fleet-map").setView([12.9716, 77.5946], 11);
    L.tileLayer("/api/v1/parent/map-tile/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);
    data.live_buses.forEach((bus) => {
      if (!bus.location) return;
      const icon = L.divIcon({
        className: "",
        html: `<div style="width:38px;height:38px;border-radius:50%;background:#FFC107;color:#17213a;border:3px solid white;box-shadow:0 3px 10px rgba(23,33,58,.25);display:grid;place-items:center;font-size:10px;font-weight:800;">B-${bus.bus_code.replace("B-", "")}</div>`,
        iconSize: [38, 38],
        iconAnchor: [19, 19],
      });
      L.marker([bus.location.latitude, bus.location.longitude], { icon })
        .addTo(map)
        .bindPopup(`<strong>Bus ${bus.bus_code}</strong><br>${bus.students} students`);
    });
  }

  function renderAttendance(data) {
    content.innerHTML = `
      <div class="row g-3 mb-3">
        <div class="col-md-4"><div class="card metric-card"><div class="card-body"><div class="metric-value">${data.summary.on_board}</div><div class="metric-label">On board</div></div></div></div>
        <div class="col-md-4"><div class="card metric-card"><div class="card-body"><div class="metric-value">${data.summary.waiting}</div><div class="metric-label">Waiting for pickup</div></div></div></div>
        <div class="col-md-4"><div class="card metric-card"><div class="card-body"><div class="metric-value">${data.summary.completed}</div><div class="metric-label">Completed</div></div></div></div>
      </div>
      <div class="card"><div class="table-responsive"><table class="table table-hover align-middle mb-0">
        <thead><tr><th>Student</th><th>Class</th><th>Journey status</th><th>Boarded</th></tr></thead>
        <tbody>${data.attendance.map((item) => `
          <tr><td class="fw-semibold">${item.name}</td><td>${item.class_name} · ${item.section}</td>
          <td><span class="badge ${item.completed ? "text-bg-success" : item.boarded ? "text-bg-primary" : "text-bg-secondary"}">${item.status.replaceAll("_", " ")}</span></td>
          <td>${item.boarded ? "Yes" : "No"}</td></tr>`).join("")}</tbody>
      </table></div></div>`;
  }

  function renderAlerts(data) {
    content.innerHTML = data.alerts.length
      ? data.alerts.map((alert) => `
        <div class="card mb-3"><div class="card-body d-flex align-items-start gap-3">
          <i class="bi bi-info-circle-fill text-primary fs-4"></i>
          <div><div class="fw-semibold">${alert.title}</div><div class="text-muted small">${alert.message}</div></div>
        </div></div>`).join("")
      : '<div class="alert alert-success">No active safety alerts.</div>';
  }

  function renderReports(data) {
    const report = data.reports.today;
    content.innerHTML = `
      <div class="row g-3">
        ${[
          ["Students", report.students],
          ["Boarded", report.boarded],
          ["Completed", report.completed],
          ["Waiting", report.waiting],
        ].map(([label, value]) => `
          <div class="col-md-3"><div class="card metric-card"><div class="card-body"><div class="metric-value">${value}</div><div class="metric-label">${label}</div></div></div></div>`).join("")}
      </div>
      <div class="card mt-3"><div class="card-body">
        <h2 class="h6">Today’s journey report</h2>
        <div class="small text-muted">Generated from active synthetic student journeys and GPS events.</div>
      </div></div>`;
  }

  function renderSettings(data) {
    content.innerHTML = `
      <div class="card"><div class="card-body">
        <h2 class="h6">Operation settings</h2>
        <div class="form-check form-switch mb-3"><input class="form-check-input" type="checkbox" id="setting-simulator" checked><label class="form-check-label" for="setting-simulator">Enable GPS/RFID simulator</label></div>
        <div class="form-check form-switch mb-3"><input class="form-check-input" type="checkbox" id="setting-refresh" checked><label class="form-check-label" for="setting-refresh">Auto-refresh live data</label></div>
        <button type="button" class="btn btn-primary" id="save-settings">Save settings</button>
      </div></div>`;
    const saved = JSON.parse(localStorage.getItem("sr_operation_settings") || "{}");
    document.getElementById("setting-simulator").checked = saved.simulator !== false;
    document.getElementById("setting-refresh").checked = saved.refresh !== false;
    document.getElementById("save-settings").addEventListener("click", () => {
      localStorage.setItem("sr_operation_settings", JSON.stringify({
        simulator: document.getElementById("setting-simulator").checked,
        refresh: document.getElementById("setting-refresh").checked,
      }));
      alertBox.className = "alert alert-success";
      alertBox.textContent = "Operation settings saved.";
      alertBox.hidden = false;
    });
  }

  refresh.addEventListener("click", load);
  load();
  setInterval(() => {
    if (!document.hidden) load();
  }, 10000);
})();
