// settings.js
// Manager → System Branding ONLY
// Requires: auth.js, global.js (AppLayout), toast utils, loadProfile()

const SETTINGS_API = `${API}/settings`;

document.addEventListener("DOMContentLoaded", () => {
  loadLoginBranding();
});

async function loadLoginBranding() {
  try {
    const res = await fetch(SETTINGS_API);
    if (!res.ok) return;

    const data = await res.json();
    const settings = data.settings || {};

    // System name
    const nameEl = document.getElementById("systemNameText");
    if (nameEl && settings.system_name) {
      nameEl.textContent = settings.system_name;
    }

    // Logo
    const logoEl = document.getElementById("loginLogo");
    if (logoEl && settings.system_logo) {
      logoEl.src = settings.system_logo + `?t=${Date.now()}`;
    }

    // Background
    const bgEl = document.getElementById("loginBackground");
    if (bgEl && settings.background_image) {
      bgEl.style.backgroundImage = `url(${settings.background_image}?t=${Date.now()})`;
    }
  } catch (err) {
    console.warn("Login branding load failed", err);
  }
}


// ===============================
// INIT
// ===============================
document.addEventListener("DOMContentLoaded", () => {
  AppLayout.initLayout();
  loadProfile();

  loadSystemSettings();
  setupSystemNameSave();
  setupLogoUpload();
  setupBackgroundUpload();
});

// ===============================
// LOAD CURRENT SETTINGS
// ===============================
async function loadSystemSettings() {
  try {
    const res = await authFetch(SETTINGS_API);
    if (!res.ok) throw new Error("Failed to fetch settings");

    const data = await res.json();
    const settings = data.settings || {};

    // System name
    const nameInput = document.getElementById("systemNameInput");
    if (nameInput && settings.system_name) {
      nameInput.value = settings.system_name;
      nameInput.dataset.original = settings.system_name;
    }

    // Logo preview
    const logoImg = document.getElementById("systemLogoPreview");
    if (logoImg && settings.system_logo) {
      logoImg.src = settings.system_logo + `?t=${Date.now()}`;
    }

    // Background preview
    const bgImg = document.getElementById("systemBgPreview");
    if (bgImg && settings.background_image) {
      bgImg.src = settings.background_image + `?t=${Date.now()}`;
    }
  } catch (err) {
    console.error(err);
    showToast("Unable to load system settings.", "error");
  }
}

// ===============================
// SYSTEM NAME UPDATE (CONFIRMED)
// ===============================
function setupSystemNameSave() {
  const input = document.getElementById("systemNameInput");
  const btn = document.getElementById("saveSystemNameBtn");

  if (!input || !btn) return;

  btn.addEventListener("click", async () => {
    const newName = input.value.trim();
    const original = input.dataset.original || "";

    if (newName.length < 2) {
      showToast("System name must be at least 2 characters.", "error");
      return;
    }

    if (newName === original) {
      showToast("No changes to save.");
      return;
    }

    const confirmed = confirm(
      `Change system name to "${newName}"?\n\nThis will reflect across the entire platform.`
    );

    if (!confirmed) return;

    btn.disabled = true;

    try {
      const res = await authFetch(`${SETTINGS_API}/system-name`, {
        method: "PUT",
        body: JSON.stringify({ system_name: newName }),
      });

      const data = await res.json().catch(() => ({}));

      if (!res.ok) {
        showToast(data.error || "Failed to update system name.", "error");
        return;
      }

      input.dataset.original = newName;
      showToast("System name updated successfully.");
      localStorage.setItem("system_branding_updated", Date.now());
    } catch (err) {
      console.error(err);
      showToast("Error updating system name.", "error");
    } finally {
      btn.disabled = false;
    }
  });
}

// ===============================
// LOGO UPLOAD (CONFIRMED)
// ===============================
// ===============================
// LOGO PREVIEW BEFORE SAVE
// ===============================
function setupLogoUpload() {
  const fileInput = document.getElementById("systemLogoInput");
  const preview = document.getElementById("systemLogoPreview");
  const saveBtn = document.getElementById("saveLogoBtn");
  const cancelBtn = document.getElementById("cancelLogoBtn");

  if (!fileInput || !preview || !saveBtn || !cancelBtn) return;

  let pendingFile = null;
  let originalSrc = preview.src;

  fileInput.addEventListener("change", () => {
    const file = fileInput.files[0];
    if (!file) return;

    pendingFile = file;
    preview.src = URL.createObjectURL(file);
    URL.revokeObjectURL(preview.src);

    saveBtn.parentElement.classList.add("active");
    saveBtn.disabled = false;
    cancelBtn.disabled = false;
  });

  saveBtn.addEventListener("click", async () => {
    if (!pendingFile) return;

    const confirmed = confirm(
      "Save this logo?\n\nThis will be visible to all users."
    );
    if (!confirmed) return;

    const formData = new FormData();
    formData.append("logo", pendingFile);

    try {
      await authFetch(`${SETTINGS_API}/logo`, {
        method: "PUT",
        body: formData,
      });

      showToast("System logo updated successfully.");
      localStorage.setItem("system_branding_updated", Date.now());
      originalSrc = preview.src;
      reset();
    } catch {
      showToast("Failed to update logo.", "error");
    }
  });

  cancelBtn.addEventListener("click", () => {
    preview.src = originalSrc;
    reset();
  });

  function reset() {
    pendingFile = null;
    fileInput.value = "";
    saveBtn.disabled = true;
    cancelBtn.disabled = true;
    saveBtn.parentElement.classList.remove("active");
  }
}


// ===============================
// BACKGROUND IMAGE UPLOAD (CONFIRMED)
// ===============================
// ===============================
// BACKGROUND PREVIEW BEFORE SAVE
// ===============================
function setupBackgroundUpload() {
  const fileInput = document.getElementById("systemBgInput");
  const preview = document.getElementById("systemBgPreview");
  const saveBtn = document.getElementById("saveBgBtn");
  const cancelBtn = document.getElementById("cancelBgBtn");

  if (!fileInput || !preview || !saveBtn || !cancelBtn) return;

  let pendingFile = null;
  let originalSrc = preview.src;

  fileInput.addEventListener("change", () => {
    const file = fileInput.files[0];
    if (!file) return;

    pendingFile = file;
    preview.src = URL.createObjectURL(file);
    URL.revokeObjectURL(preview.src);

    saveBtn.parentElement.classList.add("active");
    saveBtn.disabled = false;
    cancelBtn.disabled = false;
  });

  saveBtn.addEventListener("click", async () => {
    if (!pendingFile) return;

    const confirmed = confirm(
      "Save this background image?\n\nThis affects login and dashboard visuals."
    );
    if (!confirmed) return;

    const formData = new FormData();
    formData.append("background", pendingFile);

    try {
      await authFetch(`${SETTINGS_API}/background`, {
        method: "PUT",
        body: formData,
      });

      showToast("Background image updated successfully.");
      localStorage.setItem("system_branding_updated", Date.now());
      originalSrc = preview.src;
      reset();
    } catch {
      showToast("Failed to update background.", "error");
    }
  });

  cancelBtn.addEventListener("click", () => {
    preview.src = originalSrc;
    reset();
  });

  function reset() {
    pendingFile = null;
    fileInput.value = "";
    saveBtn.disabled = true;
    cancelBtn.disabled = true;
    saveBtn.parentElement.classList.remove("active");
  }
}


// ===============================
// FILE NAME PREVIEWS
// ===============================
const logoInput = document.getElementById("systemLogoInput");
const logoName = document.getElementById("logoFileName");

logoInput?.addEventListener("change", () => {
  logoName.textContent = logoInput.files[0]?.name || "No file selected";
});

const bgInput = document.getElementById("systemBgInput");
const bgName = document.getElementById("bgFileName");

bgInput?.addEventListener("change", () => {
  bgName.textContent = bgInput.files[0]?.name || "No file selected";
});
