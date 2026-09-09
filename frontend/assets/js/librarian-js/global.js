// ==========================
// Librarian Global JS
// Layout, Sidebar, Theme, Logout
// ==========================

(function () {

  function applyInitialTheme() {
    const stored = localStorage.getItem("theme");
    const isLight = stored === "true" || stored === "light";

    if (isLight) {
      document.documentElement.classList.add("light");
    } else {
      document.documentElement.classList.remove("light");
    }
  }

  function setupSidebarThemeSwitch() {
    const switchTrack = document.getElementById("themeSwitch");
    if (!switchTrack) return;

    switchTrack.addEventListener("click", () => {
      const root = document.documentElement;
      root.classList.toggle("light");

      const isLight = root.classList.contains("light");
      localStorage.setItem("theme", isLight ? "true" : "false");

      window.dispatchEvent(
        new CustomEvent("themechange", { detail: { isLight } })
      );
    });

    const miniThemeBtn = document.getElementById("miniThemeBtn");
    if (miniThemeBtn) {
      miniThemeBtn.addEventListener("click", () => {
        const root = document.documentElement;
        root.classList.toggle("light");
        const isLight = root.classList.contains("light");
        localStorage.setItem("theme", isLight ? "true" : "false");
        miniThemeBtn.innerHTML = isLight ? "☀️" : "🌙";
      });
    }
  }

  function setupSidebar() {
    const hamburger = document.getElementById("hamburgerBtn");
    const sidebar = document.getElementById("sidebar");

    if (!hamburger || !sidebar) return;

    hamburger.addEventListener("click", () => {
      hamburger.classList.toggle("active");

      if (window.innerWidth < 900) {
        sidebar.classList.toggle("open");
      } else {
        sidebar.classList.toggle("collapsed");
        document.body.classList.toggle("sidebar-collapsed");
      }
    });
  }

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

      clearAuth();
      window.location.href = "/index.html";
    });
  }

  function initLayout() {
    applyInitialTheme();
    setupSidebarThemeSwitch();
    setupSidebar();
    setupLogout();
    highlightActiveNav();
  }

  window.LibrarianLayout = {
    initLayout,
  };
})();

async function loadProfile() {
  try {
    const res = await authFetch(`${API}/auth/me`);
    if (!res.ok) throw new Error();

    const user = await res.json();

    const profileNameEl = document.getElementById("profileName");
    const avatarEl = document.querySelector(".profile-avatar");

    if (profileNameEl) {
      profileNameEl.innerText = user.full_name;
    }

    if (avatarEl) {
      avatarEl.textContent = user.full_name?.[0]?.toUpperCase() || "L";
    }
  } catch (err) {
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

async function loadLibrarianLayout() {
  const res = await fetch("/assets/layout/librarian-layout.html");
  const html = await res.text();

  document.body.insertAdjacentHTML("afterbegin", html);

  applyPageHeader();

  if (window.LibrarianLayout) {
    LibrarianLayout.initLayout();
  }

  loadProfile();
}

function showLoader() {
  let loader = document.getElementById("globalLoader");

  if (!loader) {
    loader = document.createElement("div");
    loader.id = "globalLoader";

    loader.innerHTML = `
      <div class="loader-backdrop">
        <div class="loader-spinner"></div>
      </div>
    `;

    document.body.appendChild(loader);
  }

  loader.style.display = "flex";
}

function hideLoader() {
  const loader = document.getElementById("globalLoader");
  if (loader) loader.style.display = "none";
}
