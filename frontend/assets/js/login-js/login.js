/* ===============================
   login.js – FINAL (LIVE BRANDING)
   =============================== */

const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const loginBtn = document.getElementById("loginBtn");
const errorMsg = document.getElementById("errorMsg");
const loader = document.getElementById("loaderOverlay");
const totpInput = document.getElementById("totpCode");
const mfaInputGroup = document.getElementById("mfaInputGroup");
const mfaSetupLink = document.getElementById("mfaSetupLink");
const recoveryMsg = document.getElementById("recoveryMsg");

async function requestAccountEmail(path) {
  const email = emailInput.value.trim();
  if (!email) {
    recoveryMsg.textContent = "Enter your email address first.";
    emailInput.focus();
    return;
  }
  recoveryMsg.textContent = "If the account is eligible, an email will be sent.";
  try {
    await fetch(`${API}/auth/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ email }),
    });
  } catch {
    recoveryMsg.textContent = "Unable to submit the request right now. Please try again later.";
  }
}

document.getElementById("passwordResetRequest")?.addEventListener("click", () => {
  requestAccountEmail("password-reset/request");
});
document.getElementById("activationRequest")?.addEventListener("click", () => {
  requestAccountEmail("activation/request");
});
document.getElementById("emailVerificationRequest")?.addEventListener("click", () => {
  requestAccountEmail("email-verification/request");
});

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
      body: JSON.stringify({
        email,
        password,
        totp_code: totpInput?.value.trim() || "",
      }),
    });

    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      errorMsg.textContent = data.error || "Login failed.";
      if (data.mfa_required) {
        mfaInputGroup.hidden = false;
        totpInput.focus();
      }
      if (data.mfa_setup_required) {
        mfaSetupLink.hidden = false;
      }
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
