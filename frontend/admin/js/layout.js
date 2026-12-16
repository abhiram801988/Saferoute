// Shared shell behaviour: auth guard, profile, sidebar collapse and logout.
(function () {
  const api = window.SafeRouteApi;
  if (!api.session.accessToken()) {
    api.redirectToLogin();
    return;
  }

  const shell = document.getElementById("app-shell");
  const toggle = document.getElementById("sidebar-toggle");
  const COLLAPSE_KEY = "sr_sidebar_collapsed";
  const mobile = window.matchMedia("(max-width: 767.98px)");

  const sidebarNav = document.getElementById("sidebar-nav");
  if (sidebarNav) {
    const remainingLinks = [
      { href: "../parent/", label: "Parent app", icon: "bi-phone", external: true },
      { href: "operations.html?page=live", label: "Live Tracking", icon: "bi-geo-alt" },
      { href: "operations.html?page=attendance", label: "Attendance", icon: "bi-clipboard-check" },
      { href: "operations.html?page=alerts", label: "Alerts", icon: "bi-exclamation-triangle" },
      { href: "operations.html?page=reports", label: "Reports", icon: "bi-bar-chart" },
      { href: "operations.html?page=settings", label: "Settings", icon: "bi-gear" },
    ];

    remainingLinks.forEach((item) => {
      const exists = Array.from(sidebarNav.querySelectorAll("a")).some((link) => link.getAttribute("href") === item.href);
      if (exists) return;
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.className = "nav-link";
      link.href = item.href;
      if (item.external) {
        link.target = "_blank";
        link.rel = "noopener";
      }
      link.innerHTML = `<i class="bi ${item.icon}"></i><span class="label">${item.label}</span>`;
      li.appendChild(link);
      sidebarNav.appendChild(li);
    });

    const studentsItem = Array.from(sidebarNav.querySelectorAll("a"))
      .find((link) => link.getAttribute("href") === "students.html")?.closest("li");
    if (!sidebarNav.querySelector('a[href="monitoring.html"]')) {
      const li = document.createElement("li");
      const active = location.pathname.endsWith("monitoring.html");
      li.innerHTML = `<a class="nav-link${active ? " active" : ""}" href="monitoring.html"${active ? ' aria-current="page"' : ""}><i class="bi bi-cpu"></i><span class="label">Transport Monitoring</span></a>`;
      const liveItem = sidebarNav.querySelector('a[href="operations.html?page=live"]')?.closest("li");
      if (liveItem) liveItem.after(li); else sidebarNav.appendChild(li);
    }
    if (studentsItem && !sidebarNav.querySelector('a[href="students.html?view=search"]')) {
      const li = document.createElement("li");
      const onSearch = location.pathname.endsWith("students.html") && new URLSearchParams(location.search).get("view") === "search";
      li.innerHTML = `<a class="nav-link ps-4${onSearch ? " active" : ""}" href="students.html?view=search"><i class="bi bi-search"></i><span class="label">Student Search</span></a>`;
      studentsItem.after(li);
      if (onSearch) studentsItem.querySelector("a").classList.remove("active");
    }
  }

  if (localStorage.getItem(COLLAPSE_KEY) === "1" && !mobile.matches) shell.classList.add("collapsed");
  toggle.addEventListener("click", () => {
    if (mobile.matches) {
      shell.classList.toggle("mobile-open");
      toggle.setAttribute("aria-expanded", String(shell.classList.contains("mobile-open")));
    } else {
      const collapsed = shell.classList.toggle("collapsed");
      localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0");
      toggle.setAttribute("aria-expanded", String(!collapsed));
    }
  });

  document.getElementById("sidebar-logout").addEventListener("click", () => api.logout());
  document.getElementById("profile-logout").addEventListener("click", () => api.logout());
  document.getElementById("profile-create-account").addEventListener("click", () => {
    api.redirectToLogin(null, "register");
  });
  document.getElementById("profile-forgot-password").addEventListener("click", () => {
    api.redirectToLogin(null, "forgot");
  });

  function renderProfile(user) {
    document.getElementById("school-name").textContent = user.school.name;
    document.getElementById("profile-name").textContent = user.full_name.split(" ")[0];
    document.getElementById("profile-full-name").textContent = user.full_name;
    document.getElementById("profile-email").textContent = user.email;
    document.getElementById("profile-roles").textContent = user.roles.join(", ").replaceAll("_", " ");
    const syntheticBanner = document.getElementById("synthetic-banner");
    if (syntheticBanner) syntheticBanner.hidden = !user.school.is_synthetic;
  }

  const cached = api.session.user();
  if (cached) renderProfile(cached);
  api.request("/auth/me").then((payload) => {
    api.session.setUser(payload.data);
    renderProfile(payload.data);
  }).catch(() => { /* api.request already redirects on auth failure */ });
})();
