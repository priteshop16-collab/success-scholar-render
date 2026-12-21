(() => {
  "use strict";
  const API_BASE = (window.SUCCESS_SCHOLAR_API_BASE || "http://127.0.0.1:8000").replace(/\/+$/, "");
  const TOKEN_KEY = "ss_access_token";
  const USER_KEY = "ss_authenticated_user";

  function getToken() {
    try { return sessionStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; }
  }
  function setSession(accessToken, user, isNewUser = false) {
    if (!accessToken) throw new Error("The API did not return an access token.");
    sessionStorage.setItem(TOKEN_KEY, accessToken);
    sessionStorage.setItem("ss_is_new_user", isNewUser ? "true" : "false");
    if (user) sessionStorage.setItem(USER_KEY, JSON.stringify(user));
    try {
      if (user) localStorage.setItem("ss_current_session", JSON.stringify({
        email: user.email || "",
        fullName: user.full_name || "Scholar",
        serverAuthenticated: true
      }));
    } catch {}
  }
  function isNewUser() {
    try { return sessionStorage.getItem("ss_is_new_user") === "true"; } catch { return false; }
  }
  function clearSession() {
    try {
      const hadSession = !!sessionStorage.getItem(TOKEN_KEY);
      sessionStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(USER_KEY);
      sessionStorage.removeItem("ss_is_new_user");
      localStorage.removeItem("ss_current_session");
      if (hadSession) localStorage.setItem("ss_logout_event", String(Date.now()));
    } catch {}
  }
  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
      headers.set("Content-Type", "application/json");
    }
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    let response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers,
        mode: "cors"
      });
    } catch (error) {
      throw new Error("Cannot reach the Python API at " + API_BASE + ". Keep the backend running and check CORS settings.");
    }

    const contentType = response.headers.get("content-type") || "";
    const data = contentType.includes("application/json")
      ? await response.json().catch(() => ({}))
      : { detail: await response.text().catch(() => "") };

    if (!response.ok) {
      const message = typeof data.detail === "string"
        ? data.detail
        : (data.message || `API request failed (${response.status})`);
      const error = new Error(message);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  window.SS_API = {
    baseUrl: API_BASE,
    token: getToken,
    setSession,
    isNewUser,
    clearSession,
    request
  };
})();
