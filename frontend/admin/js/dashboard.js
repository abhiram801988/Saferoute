// Main dashboard: summary cards and system status.
(function () {
  const api = window.SafeRouteApi;
  const cfg = window.SAFEROUTE_CONFIG;
  if (!api.session.accessToken()) return;

  const METRICS = [
    { key: "total_students", label: "Registered students", icon: "bi-mortarboard" },
    { key: "total_parents", label: "Registered parents", icon: "bi-people" },
    { key: "total_buses", label: "Total buses", icon: "bi-bus-front" },
    { key: "active_buses", label: "Active buses (on trip)", icon: "bi-broadcast", week: 2 },
    { key: "available_drivers", label: "Available drivers", icon: "bi-person-check" },
    { key: "students_on_board", label: "Students on board", icon: "bi-person-walking", week: 3 },
    { key: "students_awaiting_pickup", label: "Awaiting pickup", icon: "bi-hourglass-split", week: 3 },
    { key: "students_journey_completed", label: "Journeys completed", icon: "bi-check2-circle", week: 3 },
    { key: "delayed_buses", label: "Delayed buses", icon: "bi-clock-history", week: 3 },
    { key: "active_safety_alerts", label: "Active safety alerts", icon: "bi-shield-exclamation", week: 4 },
  ];

  const grid = document.getElementById("metric-grid");
  const errorBox = document.getElementById("dashboard-error");
  const lastUpdated = document.getElementById("last-updated");
  const refreshBtn = document.getElementById("refresh-button");
  const spinner = document.getElementById("refresh-spinner");
  const refreshIcon = document.getElementById("refresh-icon");
  const searchInput = document.getElementById("global-search");
  const searchResults = document.getElementById("global-search-results");

  function openMetric(metricKey) {
    const targets = {
      total_students: "students.html",
      total_parents: "parents.html",
      total_buses: "buses.html",
      active_buses: "operations.html?page=live",
      available_drivers: "drivers.html",
      students_on_board: "operations.html?page=attendance",
      students_awaiting_pickup: "operations.html?page=attendance",
      students_journey_completed: "operations.html?page=reports",
      delayed_buses: "operations.html?page=alerts",
      active_safety_alerts: "operations.html?page=alerts",
    };
    if (targets[metricKey]) window.location.href = targets[metricKey];
  }

  if (grid) {
    grid.addEventListener("click", (event) => {
      const card = event.target.closest("[data-metric]");
      if (card) openMetric(card.dataset.metric);
    });
  }

  if (searchInput) {
    searchInput.addEventListener("input", async () => {
      const query = searchInput.value.trim().toLowerCase();
      if (!query) {
        searchResults.classList.remove("show");
        searchResults.replaceChildren();
        return;
      }
      try {
        const [studentsResult, parentsResult] = await Promise.all([
          api.request("/students"),
          api.request("/parents"),
        ]);
        const students = (studentsResult.data.items || []).filter((item) =>
          `${item.first_name} ${item.last_name} ${item.student_code}`.toLowerCase().includes(query)
        ).slice(0, 5).map((item) =>
          `<button type="button" class="dropdown-item text-start" data-search-target="students.html?student=${encodeURIComponent(item.id)}">${item.first_name} ${item.last_name} · Student</button>`
        );
        const parents = (parentsResult.data.items || []).filter((item) =>
          `${item.full_name} ${item.email || ""}`.toLowerCase().includes(query)
        ).slice(0, 5).map((item) =>
          `<button type="button" class="dropdown-item text-start" data-search-target="parents.html">${item.full_name} · Parent</button>`
        );
        const matches = [...students, ...parents];
        searchResults.innerHTML = matches.length ? matches.join("") : '<div class="text-muted px-2 py-1">No matches</div>';
        searchResults.classList.add("show");
      } catch (error) {
        searchResults.textContent = error.message;
        searchResults.classList.add("show");
      }
    });
    searchResults.addEventListener("click", (event) => {
      const target = event.target.closest("[data-search-target]");
      if (target) window.location.href = target.dataset.searchTarget;
    });
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function buildCards() {
    grid.replaceChildren();
    for (const metric of METRICS) {
      const col = el("div", "col");
      const card = el("div", "card metric-card");
      card.dataset.metric = metric.key;
      const body = el("div", "card-body");
      const icon = el("span", "metric-icon mb-2");
      icon.appendChild(el("i", "bi " + metric.icon));
      const value = el("div", "metric-value placeholder-glow");
      value.appendChild(el("span", "placeholder col-6"));
      body.append(icon, value, el("div", "metric-label", metric.label), el("div", "metric-note", ""));
      card.appendChild(body);
      col.appendChild(card);
      grid.appendChild(col);
    }
  }

  function renderSummary(summary) {
    for (const metric of METRICS) {
      const card = grid.querySelector('[data-metric="' + metric.key + '"]');
      const value = card.querySelector(".metric-value");
      const note = card.querySelector(".metric-note");
      const raw = summary[metric.key];
      const unavailable = raw === null || raw === undefined;
      card.classList.toggle("unavailable", unavailable);
      value.replaceChildren(document.createTextNode(unavailable ? "—" : Number(raw).toLocaleString()));
      note.textContent = unavailable ? "Data available from Week " + (metric.week || "?") : "";
      if (metric.key === "total_buses" && !unavailable) note.textContent = summary.buses_in_service + " in service";
    }
    const at = new Date(summary.generated_at);
    lastUpdated.textContent = "Last updated " + at.toLocaleString();
    lastUpdated.title = summary.generated_at + " (UTC)";
  }

  function setStatus(id, ok, text) {
    const dd = document.getElementById(id);
    dd.replaceChildren(el("span", "status-dot " + (ok ? "status-up" : "status-down")), document.createTextNode(text));
  }

  // Today's attendance/transport counts; each card opens the matching filtered list in Student Search.
  const TRANSPORT_METRICS = [
    { key: "total_students", filter: "", label: "Total students", icon: "bi-mortarboard" },
    { key: "present", filter: "present", label: "Present today", icon: "bi-check2-circle" },
    { key: "absent", filter: "absent", label: "Absent today", icon: "bi-x-circle" },
    { key: "boarded", filter: "boarded", label: "Students boarded", icon: "bi-person-walking" },
    { key: "not_boarded", filter: "not_boarded", label: "Not yet boarded", icon: "bi-hourglass-split" },
    { key: "reached_school", filter: "reached_school", label: "Reached school", icon: "bi-building-check" },
    { key: "dropped_off", filter: "dropped_off", label: "Dropped off home", icon: "bi-house-check" },
    { key: "travelling", filter: "travelling", label: "Currently travelling", icon: "bi-bus-front" },
  ];
  const transportGrid = document.getElementById("transport-grid");

  function buildTransportCards() {
    if (!transportGrid) return;
    transportGrid.replaceChildren();
    for (const metric of TRANSPORT_METRICS) {
      const col = el("div", "col");
      const link = el("a", "card metric-card text-decoration-none");
      link.href = "students.html?view=search" + (metric.filter ? "&filter=" + metric.filter : "");
      link.dataset.transportMetric = metric.key;
      link.setAttribute("aria-label", metric.label + " - open filtered student list");
      const body = el("div", "card-body");
      const icon = el("span", "metric-icon mb-2");
      icon.appendChild(el("i", "bi " + metric.icon));
      const value = el("div", "metric-value placeholder-glow");
      value.appendChild(el("span", "placeholder col-6"));
      body.append(icon, value, el("div", "metric-label", metric.label));
      link.appendChild(body);
      col.appendChild(link);
      transportGrid.appendChild(col);
    }
  }

  // RFID + IR verification counts; each card opens the matching list in Transport Monitoring.
  const SENSOR_METRICS = [
    ["students_detected", "Students detected today", "bi-upc-scan", "tab=students&filter=detected"],
    ["confirmed_boardings", "Confirmed boardings", "bi-check2-circle", "tab=students&filter=confirmed"],
    ["pending_boarding", "Pending boarding verification", "bi-hourglass-split", "tab=students&filter=pending"],
    ["unexpected_bus", "Unexpected bus boardings", "bi-signpost-2", "tab=students&filter=unexpected"],
    ["cancelled_entries", "Cancelled parked-bus entries", "bi-x-circle", "tab=students&filter=cancelled"],
    ["travelling", "Students currently travelling", "bi-bus-front", "tab=students&filter=travelling"],
    ["confirmed_drops", "Confirmed student drops", "bi-house-check", "tab=students&filter=dropped"],
    ["pending_drop", "Pending drop verification", "bi-question-circle", "tab=students&filter=pending_drop"],
    ["unidentified_rfid", "Unidentified RFID events", "bi-person-x", "tab=events&event_type=UNKNOWN_STUDENT"],
    ["offline_devices", "Offline bus devices", "bi-wifi-off", "tab=devices"],
  ];
  const sensorGrid = document.getElementById("sensor-grid");

  function buildSensorCards() {
    if (!sensorGrid) return;
    sensorGrid.replaceChildren();
    for (const [key, text, iconName, target] of SENSOR_METRICS) {
      const col = el("div", "col");
      const link = el("a", "card metric-card text-decoration-none");
      link.href = "monitoring.html?" + target;
      link.dataset.sensorMetric = key;
      link.setAttribute("aria-label", text + " - open in Transport Monitoring");
      const body = el("div", "card-body");
      const icon = el("span", "metric-icon mb-2");
      icon.appendChild(el("i", "bi " + iconName));
      const value = el("div", "metric-value placeholder-glow");
      value.appendChild(el("span", "placeholder col-6"));
      body.append(icon, value, el("div", "metric-label", text));
      link.appendChild(body);
      col.appendChild(link);
      sensorGrid.appendChild(col);
    }
  }

  async function loadSensor() {
    if (!sensorGrid) return;
    const errorEl = document.getElementById("sensor-error");
    try {
      const { data } = await api.request("/monitoring/summary");
      errorEl.hidden = true;
      for (const [key] of SENSOR_METRICS) {
        sensorGrid.querySelector('[data-sensor-metric="' + key + '"] .metric-value')
          .replaceChildren(document.createTextNode(Number(data[key] || 0).toLocaleString()));
      }
      document.getElementById("sensor-sim-badge").hidden = !data.simulated_activity;
    } catch (err) {
      errorEl.textContent = "Sensor summary unavailable: " + err.message;
      errorEl.hidden = false;
    }
  }

  async function loadTransport() {
    if (!transportGrid) return;
    const errorEl = document.getElementById("transport-error");
    try {
      const { data } = await api.request("/students/transport-summary");
      errorEl.hidden = true;
      for (const metric of TRANSPORT_METRICS) {
        const value = transportGrid.querySelector('[data-transport-metric="' + metric.key + '"] .metric-value');
        value.replaceChildren(document.createTextNode(Number(data[metric.key] || 0).toLocaleString()));
      }
      const [y, m, d] = data.date.split("-").map(Number);
      document.getElementById("transport-date").textContent = "· " + new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
    } catch (err) {
      errorEl.textContent = "Transport summary unavailable: " + err.message;
      errorEl.hidden = false;
    }
  }

  async function loadHealth() {
    try {
      const { data } = await api.request("/health", { auth: false });
      setStatus("status-api", true, "Online");
      setStatus("status-db", data.database === "up", data.database === "up" ? "Connected" : "Unavailable");
      document.getElementById("status-version").textContent = data.version;
      document.getElementById("status-env").textContent = data.environment;
      document.getElementById("status-sim").textContent = data.simulator_enabled ? "Enabled (simulated data)" : "Disabled";
    } catch {
      setStatus("status-api", false, "Unreachable");
      setStatus("status-db", false, "Unknown");
    }
  }

  async function loadSummary() {
    refreshBtn.disabled = true;
    spinner.hidden = false;
    refreshIcon.hidden = true;
    try {
      const { data } = await api.request("/dashboard/summary");
      errorBox.hidden = true;
      renderSummary(data);
    } catch (err) {
      if (err.status === 403) {
        api.logout("forbidden");
        return;
      }
      errorBox.textContent = err.message + (err.requestId ? " (request " + err.requestId + ")" : "");
      errorBox.hidden = false;
      lastUpdated.textContent = "Showing last loaded values - refresh failed";
    } finally {
      refreshBtn.disabled = false;
      spinner.hidden = true;
      refreshIcon.hidden = false;
    }
  }

  refreshBtn.addEventListener("click", () => { loadSummary(); loadHealth(); loadTransport(); loadSensor(); });
  buildCards();
  buildTransportCards();
  buildSensorCards();
  loadSummary();
  loadHealth();
  loadTransport();
  loadSensor();
  setInterval(() => { if (!document.hidden) { loadSummary(); loadTransport(); loadSensor(); } }, cfg.dashboardRefreshMs);
})();
