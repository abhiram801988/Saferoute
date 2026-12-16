// Minimal API client: standard envelope handling, bearer auth and single-flight token refresh.
// Tokens live in sessionStorage (cleared when the tab closes). See docs/SECURITY.md for the planned
// move of the refresh token to an HttpOnly cookie.
(function () {
  const cfg = window.SAFEROUTE_CONFIG;
  const KEYS = { access: "sr_access_token", refresh: "sr_refresh_token", user: "sr_user" };

  class ApiError extends Error {
    constructor(status, code, message, requestId, details = null) {
      super(message);
      this.status = status;
      this.code = code;
      this.requestId = requestId;
      this.details = details;
    }
  }

  const session = {
    save(data) {
      sessionStorage.setItem(KEYS.access, data.access_token);
      sessionStorage.setItem(KEYS.refresh, data.refresh_token);
      if (data.user) sessionStorage.setItem(KEYS.user, JSON.stringify(data.user));
    },
    clear() { Object.values(KEYS).forEach((k) => sessionStorage.removeItem(k)); },
    accessToken() { return sessionStorage.getItem(KEYS.access); },
    refreshToken() { return sessionStorage.getItem(KEYS.refresh); },
    user() {
      try { return JSON.parse(sessionStorage.getItem(KEYS.user) || "null"); } catch { return null; }
    },
    setUser(user) { sessionStorage.setItem(KEYS.user, JSON.stringify(user)); },
  };

  async function rawRequest(path, { method = "GET", body, auth = true } = {}) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (auth && session.accessToken()) headers.Authorization = "Bearer " + session.accessToken();
    let response;
    try {
      response = await fetch(cfg.apiBaseUrl + path, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError(0, "NETWORK_ERROR", "Cannot reach the SafeRoute server. Check that the backend is running.");
    }
    let payload = null;
    try { payload = await response.json(); } catch { payload = null; }
    if (!response.ok || !payload || payload.success !== true) {
      const err = (payload && payload.error) || {};
      throw new ApiError(response.status, err.code || "HTTP_ERROR",
        err.message || "Request failed (" + response.status + ")", payload && payload.request_id, err.details || null);
    }
    return payload;
  }

  let refreshInFlight = null;
  function refreshTokens() {
    if (!refreshInFlight) {
      const token = session.refreshToken();
      refreshInFlight = (token
        ? rawRequest("/auth/refresh", { method: "POST", body: { refresh_token: token }, auth: false })
            .then((p) => { session.save(p.data); return true; })
        : Promise.resolve(false))
        .catch(() => false)
        .finally(() => { refreshInFlight = null; });
    }
    return refreshInFlight;
  }

  function redirectToLogin(reason, mode = null) {
    session.clear();
    const url = new URL(cfg.loginPage, window.location.href);
    if (reason) {
      url.searchParams.set("reason", reason);
    }
    if (mode) {
      url.searchParams.set("mode", mode);
    } else if (reason && ["register", "forgot"].includes(reason)) {
      url.searchParams.set("mode", reason);
    }
    window.location.replace(url.toString());
  }

  async function request(path, options = {}) {
    try {
      return await rawRequest(path, options);
    } catch (err) {
      if (err.status === 401 && options.auth !== false) {
        if (await refreshTokens()) return rawRequest(path, options);
        redirectToLogin("expired");
      }
      throw err;
    }
  }

  async function logout(reason = "logged_out") {
    const token = session.refreshToken();
    if (token) {
      try { await rawRequest("/auth/logout", { method: "POST", body: { refresh_token: token } }); } catch { /* ignore */ }
    }
    redirectToLogin(reason);
  }

  window.SafeRouteApi = { request, rawRequest, session, logout, redirectToLogin, ApiError };
})();
