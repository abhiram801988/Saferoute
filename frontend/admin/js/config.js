// Runtime configuration. The API is served from the same origin as this dashboard by default;
// set <meta name="saferoute-api-base" content="https://..."> to point at a different backend.
(function () {
  const meta = document.querySelector('meta[name="saferoute-api-base"]');
  const apiBase = meta && meta.content ? meta.content.replace(/\/$/, "") : window.location.origin;
  window.SAFEROUTE_CONFIG = Object.freeze({
    apiBaseUrl: apiBase + "/api/v1",
    dashboardRefreshMs: 60000,
    loginPage: "login.html",
    homePage: "index.html",
  });
})();
