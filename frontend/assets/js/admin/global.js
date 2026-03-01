// ==========================
// global.js (FINAL UPDATED)
// Common Layout / Sidebar / Theme / Logout for ALL pages
// Requires: auth.js (authFetch + clearAuth)
// ==========================

(function () {

  // ==========================================================
  // 1) APPLY INITIAL THEME
  // ==========================================================
  function applyInitialTheme() {
    const stored = localStorage.getItem("theme");

    const isLight =
      stored === "true" ||
      stored === "light"; // backward support for old system

    if (isLight) {
      document.documentElement.classList.add("light");
    } else {
      document.documentElement.classList.remove("light");
    }
  }

  // ==========================================================
  // 2) SETUP SIDEBAR THEME SWITCH  (NEW 3D SWITCH)
  // ==========================================================
  function setupSidebarThemeSwitch(onThemeChange) {
    const switchTrack = document.getElementById("themeSwitch");
    if (!switchTrack) return; // If not present, skip

    switchTrack.addEventListener("click", () => {
      const root = document.documentElement;
      root.classList.toggle("light");

      const isLight = root.classList.contains("light");
      localStorage.setItem("theme", isLight ? "true" : "false");

      // Notify any page-level components like dashboard charts
      window.dispatchEvent(
        new CustomEvent("themechange", { detail: { isLight } })
      );

      if (typeof onThemeChange === "function") {
        onThemeChange(isLight);
      }
    });

    const miniThemeBtn = document.getElementById("miniThemeBtn");
if (miniThemeBtn) {
  miniThemeBtn.addEventListener("click", () => {
    const root = document.documentElement;
    root.classList.toggle("light");
    const isLight = root.classList.contains("light");
    localStorage.setItem("theme", isLight);
    miniThemeBtn.innerHTML = isLight ? "☀️" : "🌙";
  });
}
  }

  // ==========================================================
  // 3) BACKUP: OLD HEADER BUTTON SUPPORT (OPTIONAL)
  // ==========================================================
  function setupHeaderThemeButton(onThemeChange) {
    const btn = document.getElementById("themeToggle");
    if (!btn) return; // No header toggle → skip

    btn.addEventListener("click", () => {
      const root = document.documentElement;
      root.classList.toggle("light");

      const isLight = root.classList.contains("light");
      localStorage.setItem("theme", isLight ? "true" : "false");

      window.dispatchEvent(
        new CustomEvent("themechange", { detail: { isLight } })
      );

      if (typeof onThemeChange === "function") {
        onThemeChange(isLight);
      }
    });
  }

  // ==========================================================
  // 4) SIDEBAR TOGGLE (DESKTOP COLLAPSE + MOBILE SLIDE)
  // ==========================================================
  function setupSidebar() {
    const hamburger = document.getElementById("hamburgerBtn");
    const sidebar = document.getElementById("sidebar");

    if (!hamburger || !sidebar) return;

    hamburger.addEventListener("click", () => {
      hamburger.classList.toggle("active");

      if (window.innerWidth < 900) {
        // Mobile → slide open/close
        sidebar.classList.toggle("open");
      } else {
        // Desktop → collapse
    sidebar.classList.toggle("collapsed");
    document.body.classList.toggle("sidebar-collapsed")
      }
    });
  }

  // ==========================================================
  // 5) AUTO-HIGHLIGHT ACTIVE PAGE IN SIDEBAR
  // ==========================================================
  function highlightActiveNav() {
    const path = window.location.pathname.split("/").pop() || "index.html";

    document.querySelectorAll(".sidebar-link").forEach((link) => {
      const href = link.getAttribute("href");
      if (!href || href === "#") return;

      if (href.endsWith(path)) {
        link.classList.add("active");
      } else {
        link.classList.remove("active");
      }
    });
  }

  // ==========================================================
  // 6) LOGOUT HANDLER
  // ==========================================================
  function setupLogout() {
    const btn = document.getElementById("logoutBtn");
    if (!btn) return;

    btn.addEventListener("click", async (e) => {
      e.preventDefault();

      try {
        await authFetch(`${API}/auth/logout`, { method: "POST" });
      } catch (err) {
        console.warn("Logout failed:", err);
      }

      if (typeof clearAuth === "function") {
        clearAuth();
      }

      // Send user back to landing page
      window.location.href = "/index.html";
    });
  }

  // ==========================================================
  // 7) MAIN INIT FUNCTION (CALLED FROM ALL PAGES)
  // ==========================================================
  function initLayout(options = {}) {
    const { onThemeChange } = options;

    applyInitialTheme();              // Load theme from storage
    setupSidebarThemeSwitch(onThemeChange);  // NEW sidebar 3D switch
    setupHeaderThemeButton(onThemeChange);   // (optional compat)
    setupSidebar();                   // Hamburger behavior
    setupLogout();                    // Logout system
    highlightActiveNav();             // Active link highlight
  }

  // Export globally
  window.AppLayout = {
    initLayout,
  };
})();


// profile.js (GLOBAL)
async function loadProfile() {

  try {

    const res = await authFetch(`${API}/auth/me`);

    if (!res.ok) throw new Error();

    const user = await res.json();

    // ✅ Store globally (FULL USER)
    window.currentUser = user;

    // ✅ Store globally (DEPARTMENT ONLY)
    window.currentDepartment = user.department_key;

    // Profile name
    const nameEl = document.getElementById("profileName");
    if (nameEl) nameEl.innerText = user.full_name;

    // Profile role
    const roleEl = document.getElementById("profileRole");
    if (roleEl) roleEl.innerText = user.role;

    // Department label (GLOBAL)
    const deptEl = document.getElementById("departmentLabel");
    if (deptEl && user.department_key) {
      deptEl.innerText = `Department: ${user.department_key}`;
    }

  }
  catch {

    clearAuth();
    window.location.href = "/index.html";

  }

}

function applyPageHeader() {
  const title = document.body.dataset.pageTitle;
  const description = document.body.dataset.pageDescription;

  if (title && document.getElementById("pageTitle")) {
    document.getElementById("pageTitle").innerText = title;
  }

  if (description && document.getElementById("pageDescription")) {
    document.getElementById("pageDescription").innerText = description;
  }
}

// ==========================
// PREMIUM MODAL SYSTEM
// ==========================

function openModal(id) {

  const modal = document.getElementById(id);
  if (!modal) return;

  modal.classList.add("open");

  document.body.style.overflow = "hidden"; // prevent scroll

}

function closeModal(id) {

  const modal = document.getElementById(id);
  if (!modal) return;

  modal.classList.remove("open");

  document.body.style.overflow = "";

}


// ESC key close
document.addEventListener("keydown", (e) => {

  if (e.key === "Escape") {

    document.querySelectorAll(".modal-backdrop.open")
      .forEach(modal => modal.classList.remove("open"));

    document.body.style.overflow = "";
  }

});


// Click outside close
document.addEventListener("click", (e) => {

  const backdrop = e.target.closest(".modal-backdrop");

  if (!backdrop) return;

  if (e.target === backdrop) {

    backdrop.classList.remove("open");

    document.body.style.overflow = "";

  }

});


// Button close handler
document.addEventListener("click", (e) => {

  if (e.target.dataset.closeModal) {

    closeModal(e.target.dataset.closeModal);

  }

});

// auto close handler
document.addEventListener("click", (e) => {
  if (e.target.dataset.closeModal) {
    closeModal(e.target.dataset.closeModal);
  }
});

async function authFetch(url, options = {}) {

  const token = localStorage.getItem("ed_access");

  options.headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };

  if (token) {
    options.headers["Authorization"] = `Bearer ${token}`;
  }

  return fetch(url, {
    ...options,
    cache: "no-store"
  });
}


async function loadAdminLayout(){

  const res = await fetch("/assets/layout/admin-layout.html");
  const html = await res.text();

  document.body.insertAdjacentHTML("afterbegin", html);

  applyPageHeader();      // 👈 THIS LINE

  if (window.AppLayout) {
    AppLayout.initLayout();
  }
}

function clearAuth() {
  localStorage.removeItem("ed_access");
  localStorage.removeItem("ed_refresh");
  localStorage.removeItem("ed_user");
}