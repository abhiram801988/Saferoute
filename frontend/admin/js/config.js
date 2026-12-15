// Runtime configuration. The API is served from the same origin as this dashboard by default;
// set <meta name="saferoute-api-base" content="https://..."> to point at a different backend.
(function () {
  const meta = document.querySelector('meta[name="saferoute-api-base"]');
  const googleKeyMeta = document.querySelector('meta[name="google-maps-api-key"]');
  const apiBase = meta && meta.content ? metaApiBase(meta) : window.location.origin;
  function metaApiBase(element) {
    return element.content.replace(/\/$/, "");
  }
  window.SAFEROUTE_CONFIG = Object.freeze({
    apiBaseUrl: apiBase + "/api/v1",
    dashboardRefreshMs: 60000,
    loginPage: "login.html",
    homePage: "index.html",
    googleMapsApiKey: (googleKeyMeta && googleKeyMeta.content) || localStorage.getItem("sr_google_maps_api_key") || "",
  });
})();
