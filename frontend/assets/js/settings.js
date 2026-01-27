// settings.js
// Manager → System Branding ONLY
// Requires: auth.js, global.js (AppLayout), toast utils, loadProfile()

const SETTINGS_API = `${API}/settings`;

// ===============================
// INIT
// ===============================
document.addEventListener("DOMContentLoaded", () => {
  // Load common layout + profile (same as departments page)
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
// SYSTEM NAME UPDATE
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
    } catch (err) {
      console.error(err);
      showToast("Error updating system name.", "error");
    } finally {
      btn.disabled = false;
    }
  });
}

// ===============================
// LOGO UPLOAD
// ===============================
function setupLogoUpload() {
  const fileInput = document.getElementById("systemLogoInput");
  const preview = document.getElementById("systemLogoPreview");

  if (!fileInput || !preview) return;

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("logo", file);

    try {
      const res = await authFetch(`${SETTINGS_API}/logo`, {
        method: "PUT",
        body: formData,
      });

      const data = await res.json().catch(() => ({}));

      if (!res.ok) {
        showToast(data.error || "Failed to update logo.", "error");
        return;
      }

      preview.src = data.system_logo + `?t=${Date.now()}`;
      showToast("System logo updated successfully.");
    } catch (err) {
      console.error(err);
      showToast("Error uploading logo.", "error");
    } finally {
      fileInput.value = "";
    }
  });
}

// ===============================
// BACKGROUND IMAGE UPLOAD
// ===============================
function setupBackgroundUpload() {
  const fileInput = document.getElementById("systemBgInput");
  const preview = document.getElementById("systemBgPreview");

  if (!fileInput || !preview) return;

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("background", file);

    try {
      const res = await authFetch(`${SETTINGS_API}/background`, {
        method: "PUT",
        body: formData,
      });

      const data = await res.json().catch(() => ({}));

      if (!res.ok) {
        showToast(data.error || "Failed to update background image.", "error");
        return;
      }

      preview.src = data.background_image + `?t=${Date.now()}`;
      showToast("Background image updated successfully.");
    } catch (err) {
      console.error(err);
      showToast("Error uploading background image.", "error");
    } finally {
      fileInput.value = "";
    }
  });
}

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
