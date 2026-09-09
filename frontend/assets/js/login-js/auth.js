const API = window.API_BASE || window.location.origin;

const TOKEN_SALT = "edunexus_salt_v1";
let refreshInProgress;

function encodeRefreshToken(token) {
  return btoa(TOKEN_SALT + token.split("").reverse().join(""));
}

function decodeRefreshToken(value) {
  if (!value) return "";
  try {
    const decoded = atob(value);
    if (decoded.startsWith(TOKEN_SALT)) {
      return decoded.slice(TOKEN_SALT.length).split("").reverse().join("");
    }
    return value;
  } catch {
    return value;
  }
}

function saveAuth(accessToken, refreshToken, user) {
  if (accessToken) localStorage.setItem("ed_access", accessToken);
  if (refreshToken) {
    localStorage.setItem("ed_refresh", encodeRefreshToken(refreshToken));
  }
  if (user) localStorage.setItem("ed_user", JSON.stringify(user));
}

function getAccessToken() {
  return localStorage.getItem("ed_access") || "";
}

function getRefreshToken() {
  return decodeRefreshToken(localStorage.getItem("ed_refresh"));
}

function getUser() {
  try {
    return JSON.parse(localStorage.getItem("ed_user") || "null");
  } catch {
    return null;
  }
}

function clearAuth() {
  localStorage.removeItem("ed_access");
  localStorage.removeItem("ed_refresh");
  localStorage.removeItem("ed_user");
}

async function refreshTokens() {
  if (refreshInProgress) return refreshInProgress;

  const refreshToken = getRefreshToken();
  if (!refreshToken) throw new Error("Your session has expired. Please sign in again.");

  refreshInProgress = (async () => {
    const response = await fetch(`${API}/auth/refresh`, {
      method: "POST",
      headers: { Authorization: `Bearer ${refreshToken}` },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.access_token || !data.refresh_token) {
      throw new Error(data.error || "Unable to refresh your session.");
    }
    saveAuth(data.access_token, data.refresh_token, getUser());
    return data.access_token;
  })();

  try {
    return await refreshInProgress;
  } finally {
    refreshInProgress = undefined;
  }
}

async function authFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const isFormData = options.body instanceof FormData;
  if (!isFormData && options.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!headers.has("Accept")) headers.set("Accept", "application/json");

  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const requestOptions = { ...options, headers };
  let response = await fetch(url, requestOptions);
  if (response.status !== 401 || url.includes("/auth/refresh")) return response;

  try {
    const newAccessToken = await refreshTokens();
    headers.set("Authorization", `Bearer ${newAccessToken}`);
    response = await fetch(url, requestOptions);
    if (response.status !== 401) return response;
  } catch (error) {
    clearAuth();
    if (window.location.pathname !== "/index.html" && window.location.pathname !== "/") {
      window.location.assign("/index.html");
    }
    throw error;
  }

  clearAuth();
  if (window.location.pathname !== "/index.html" && window.location.pathname !== "/") {
    window.location.assign("/index.html");
  }
  return response;
}

async function logoutUser() {
  try {
    if (getAccessToken()) {
      await authFetch(`${API}/auth/logout`, { method: "POST" });
    }
  } finally {
    clearAuth();
    window.location.assign("/index.html");
  }
}
