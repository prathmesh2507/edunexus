/* auth.js
 * Central auth utilities:
 * - Secure-ish storage (simple obfuscation)
 * - Access + refresh token helpers
 * - authFetch() with auto-refresh
 */

const API =
  window.API_BASE ||
  window.location.origin;


// 🧠 Simple obfuscation (not hardcore crypto, but better than plain text)
const SECRET_SALT = "edunexus_salt_v1";

function obfuscate(str) {
  if (!str) return "";
  const mixed = SECRET_SALT + str.split("").reverse().join("");
  return btoa(mixed);
}

function deobfuscate(str) {
  if (!str) return "";
  try {
    const decoded = atob(str);
    if (!decoded.startsWith(SECRET_SALT)) return "";
    const raw = decoded.slice(SECRET_SALT.length);
    return raw.split("").reverse().join("");
  } catch (e) {
    console.warn("Failed to deobfuscate token", e);
    return "";
  }
}

// 🔐 Storage helpers
function saveAuth(accessToken, refreshToken, user) {
  if (accessToken) {
    localStorage.setItem("ed_access", accessToken);
  }
  if (refreshToken) {
    localStorage.setItem("ed_refresh", obfuscate(refreshToken));
  }
  if (user) {
    localStorage.setItem("ed_user", JSON.stringify(user));
  }
}

function getAccessToken() {
  return localStorage.getItem("ed_access") || "";
}

function getRefreshToken() {
  const raw = localStorage.getItem("ed_refresh");
  return deobfuscate(raw);
}

function getUser() {
  const raw = localStorage.getItem("ed_user");
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function clearAuth() {
  localStorage.removeItem("ed_access");
  localStorage.removeItem("ed_refresh");
  localStorage.removeItem("ed_user");
}

// 🚀 Call /auth/refresh using refresh token
async function refreshTokens() {
  const refresh = getRefreshToken();
  if (!refresh) throw new Error("No refresh token");

  const res = await fetch(`${API}/auth/refresh`, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${refresh}`,
      "Content-Type": "application/json"
    }
  });

  let data;
  try {
    data = await res.json();
  } catch {
    throw new Error("Invalid refresh response");
  }

  if (!res.ok) {
    throw new Error(data.error || "Refresh failed");
  }

  const { access_token, refresh_token } = data;
  saveAuth(access_token, refresh_token, getUser());

  return access_token;
}

// 🌐 Wrapper for authenticated API calls
async function authFetch(url, options = {}) {
  const finalOptions = { ...options };
  finalOptions.headers = {
  ...(options.headers || {}),
};

if (!(finalOptions.body instanceof FormData)) {
  finalOptions.headers["Content-Type"] =
    finalOptions.headers["Content-Type"] || "application/json";
}

  const token = getAccessToken();
  if (token) {
    finalOptions.headers["Authorization"] = `Bearer ${token}`;
  }

  let res = await fetch(url, finalOptions);

  // If unauthorized, try refresh once
  if (res.status === 401) {
    try {
      const newAccess = await refreshTokens();
      finalOptions.headers["Authorization"] = `Bearer ${newAccess}`;
      res = await fetch(url, finalOptions);
    } catch (e) {
      console.warn("Refresh failed, clearing auth", e);
      clearAuth();
      window.location.href = "/index.html";
      return;
    }
  }

  return res;
}

async function logoutUser() {
  try {
    await authFetch(`${API}/auth/logout`, { method: "POST" });
  } catch (e) {
    console.warn("Logout request failed", e);
  } finally {
    clearAuth();
    window.location.href = "/index.html";
  }
}
