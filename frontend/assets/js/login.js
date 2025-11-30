/* login.js
 * Login page logic only
 */

const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const loginBtn = document.getElementById("loginBtn");
const errorMsg = document.getElementById("errorMsg");
const loader = document.getElementById("loaderOverlay");

// Eye icon elements
const toggleEye = document.getElementById("toggleEye");
const eyeOpen = document.getElementById("eyeOpen");
const eyeWink = document.getElementById("eyeWink");

// Eye toggle
toggleEye.addEventListener("click", () => {
  const isHidden = passwordInput.type === "password";
  passwordInput.type = isHidden ? "text" : "password";

  if (isHidden) {
    eyeOpen.style.opacity = "0";
    eyeWink.style.opacity = "1";
  } else {
    eyeOpen.style.opacity = "1";
    eyeWink.style.opacity = "0";
  }
});

loginBtn.addEventListener("click", async () => {
  const email = emailInput.value.trim();
  const password = passwordInput.value.trim();
  errorMsg.textContent = "";

  if (!email || !password) {
    errorMsg.textContent = "Please enter both email and password.";
    return;
  }

  loader.style.display = "flex";

  try {
    const res = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });

    let data;
    try {
      data = await res.json();
    } catch {
      throw new Error("Invalid server response. Please try again.");
    }

    if (!res.ok) {
      errorMsg.textContent = data.error || "Login failed.";
      return;
    }

    const { access_token, refresh_token, user } = data;

    // ✅ Use central auth utilities
    saveAuth(access_token, refresh_token, user);

    const role = (user.role || "").toLowerCase();
    let redirect = "/dashboard.html";

    if (role === "admin") redirect = "/admin/dashboard.html";
    else if (role === "teacher") redirect = "/teacher/dashboard.html";
    else if (role === "manager") redirect = "/manager/index.html";
    else if (role === "student") redirect = "/student/dashboard.html";

    setTimeout(() => {
      window.location.href = redirect;
    }, 800);

  } catch (err) {
    console.error("Login error:", err);
    errorMsg.textContent = "Network error. Please try again.";
  } finally {
    setTimeout(() => {
      loader.style.display = "none";
    }, 500);
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Enter") loginBtn.click();
});
