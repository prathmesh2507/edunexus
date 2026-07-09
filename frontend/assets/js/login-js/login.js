/* ===============================
   login.js – FINAL (LIVE BRANDING)
   =============================== */

const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const loginBtn = document.getElementById("loginBtn");
const errorMsg = document.getElementById("errorMsg");
const loader = document.getElementById("loaderOverlay");

// Eye icon elements
const toggleEye = document.getElementById("toggleEye");
const eyeOpen = document.getElementById("eyeOpen");
const eyeWink = document.getElementById("eyeWink");

/* ===============================
   PASSWORD EYE TOGGLE
   =============================== */
toggleEye?.addEventListener("click", () => {
  const isHidden = passwordInput.type === "password";
  passwordInput.type = isHidden ? "text" : "password";

  eyeOpen.style.opacity = isHidden ? "0" : "1";
  eyeWink.style.opacity = isHidden ? "1" : "0";
});

/* ===============================
   LOGIN HANDLER
   =============================== */
loginBtn?.addEventListener("click", async () => {
  if (loginBtn.disabled) return;
  const email = emailInput.value.trim();
  const password = passwordInput.value;
  errorMsg.textContent = "";

  if (!email || !password) {
    errorMsg.textContent = "Please enter both email and password.";
    return;
  }

  loader.style.display = "flex";
  loginBtn.disabled = true;

  try {
    const res = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });

    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      errorMsg.textContent = data.error || "Login failed.";
      return;
    }

    const { access_token, refresh_token, user } = data;
    saveAuth(access_token, refresh_token, user);

    const role = (user.role || "").toLowerCase();
    const redirectMap = {
      admin: "/admin/index.html",
      teacher: "/teacher/index.html",
      manager: "/manager/index.html",
      student: "/student/index.html",
      librarian: "/librarian/index.html",
    };

    window.location.href = redirectMap[role] || "/index.html";

  } catch (err) {
    console.error("Login error:", err);
    errorMsg.textContent = "Network error. Please try again.";
  } finally {
    loginBtn.disabled = false;
    loader.style.display = "none";
  }
});

/* ===============================
   APPLY BRANDING TO UI
   =============================== */
function applyBranding(settings) {
  if (!settings) return;

  // System Name
  if (settings.system_name) {
    document.title = `${settings.system_name} Login`;
    const brandText = document.querySelector(".brand-text");
    if (brandText) brandText.textContent = settings.system_name;
  }

  // Logo
  if (settings.system_logo) {
    const logo = document.querySelector(".brand-logo");
    if (logo) {
      logo.src = `${settings.system_logo}?t=${Date.now()}`;
    }
  }

  // Background
  if (settings.background_image) {
    const bg = document.querySelector(".bg-img");
    if (bg) {
      bg.style.backgroundImage =
        `url('${settings.background_image}?t=${Date.now()}')`;
    }
  }
}

/* ===============================
   LOAD SYSTEM BRANDING
   =============================== */
async function loadSystemBranding() {
  try {
    const res = await fetch(`${API}/settings`);
    if (!res.ok) return;

    const data = await res.json();
    applyBranding(data.settings);
  } catch {
    console.warn("Branding load failed, using defaults.");
  }
}

/* ===============================
   LIVE UPDATE LISTENER (🔥 MAGIC)
   =============================== */
window.addEventListener("storage", (e) => {
  if (e.key === "system_branding_updated") {
    loadSystemBranding(); // 🔥 instant update
  }
});

/* ===============================
   INIT
   =============================== */
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter") loginBtn?.click();
});

document.addEventListener("DOMContentLoaded", () => {
  loadSystemBranding();
});
