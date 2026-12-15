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
          `<button type="button" class="dropdown-item text-start" data-search-target="students.html">${item.first_name} ${item.last_name} · Student</button>`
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

  refreshBtn.addEventListener("click", () => { loadSummary(); loadHealth(); });
  buildCards();
  loadSummary();
  loadHealth();
  setInterval(() => { if (!document.hidden) loadSummary(); }, cfg.dashboardRefreshMs);
})();
