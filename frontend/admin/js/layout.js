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
