// ===============================
// settings.js (FINAL & STABLE)
// Manager → System Branding
// ===============================

const SETTINGS_API = `${API}/settings`;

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
    if (!res.ok) throw new Error();

    const { settings } = await res.json();

    // Name
    const nameInput = document.getElementById("systemNameInput");
    if (nameInput && settings.system_name) {
      nameInput.value = settings.system_name;
      nameInput.dataset.original = settings.system_name;
    }

    // Logo
    const logoImg = document.getElementById("systemLogoPreview");
    if (logoImg && settings.system_logo) {
      logoImg.src = `${settings.system_logo}?t=${Date.now()}`;
    }

    // Background
    const bgImg = document.getElementById("systemBgPreview");
    if (bgImg && settings.background_image) {
      bgImg.src = `${settings.background_image}?t=${Date.now()}`;
    }
  } catch {
    showToast("Failed to load system settings", "error");
  }
}

// ===============================
// SYSTEM NAME SAVE
// ===============================
function setupSystemNameSave() {
  const input = document.getElementById("systemNameInput");
  const btn = document.getElementById("saveSystemNameBtn");
  if (!input || !btn) return;

  btn.onclick = async () => {
    const value = input.value.trim();
    if (value.length < 2) {
      showToast("System name too short", "error");
      return;
    }

    if (value === input.dataset.original) {
      showToast("No changes to save");
      return;
    }

    if (!confirm(`Change system name to "${value}"?`)) return;

    btn.disabled = true;

    try {
      const res = await authFetch(`${SETTINGS_API}/system-name`, {
        method: "PUT",
        body: JSON.stringify({ system_name: value }),
      });

      if (!res.ok) throw new Error();
      input.dataset.original = value;

      showToast("System name updated");
      localStorage.setItem("system_branding_updated", Date.now());
    } catch {
      showToast("Failed to update name", "error");
    } finally {
      btn.disabled = false;
    }
  };
}

// ===============================
// LOGO UPLOAD
// ===============================
function setupLogoUpload() {
  setupImageUpload({
    inputId: "systemLogoInput",
    previewId: "systemLogoPreview",
    saveBtnId: "saveLogoBtn",
    cancelBtnId: "cancelLogoBtn",
    endpoint: `${SETTINGS_API}/logo`,
    formKey: "logo",
    successKey: "system_logo",
    successMsg: "Logo updated successfully",
  });
}

// ===============================
// BACKGROUND UPLOAD
// ===============================
function setupBackgroundUpload() {
  setupImageUpload({
    inputId: "systemBgInput",
    previewId: "systemBgPreview",
    saveBtnId: "saveBgBtn",
    cancelBtnId: "cancelBgBtn",
    endpoint: `${SETTINGS_API}/background`,
    formKey: "background",
    successKey: "background_image",
    successMsg: "Background updated successfully",
  });
}

// ===============================
// GENERIC IMAGE UPLOAD HANDLER
// ===============================
function setupImageUpload({
  inputId,
  previewId,
  saveBtnId,
  cancelBtnId,
  endpoint,
  formKey,
  successKey,
  successMsg,
}) {
  const input = document.getElementById(inputId);
  const preview = document.getElementById(previewId);
  const saveBtn = document.getElementById(saveBtnId);
  const cancelBtn = document.getElementById(cancelBtnId);

  if (!input || !preview || !saveBtn || !cancelBtn) return;

  let blobUrl = null;
  let pendingFile = null;
  let originalSrc = preview.src;

  input.onchange = () => {
    const file = input.files[0];
    if (!file) return;

    if (!["image/png", "image/jpeg"].includes(file.type)) {
      showToast("Only PNG or JPG allowed", "error");
      input.value = "";
      return;
    }

    pendingFile = file;
    blobUrl = URL.createObjectURL(file);
    preview.src = blobUrl;

    saveBtn.disabled = false;
    cancelBtn.disabled = false;
    saveBtn.parentElement.classList.add("active");
  };

  saveBtn.onclick = async () => {
    if (!pendingFile) return;

    const fd = new FormData();
    fd.append(formKey, pendingFile);

    try {
      const res = await authFetch(endpoint, { method: "PUT", body: fd });
      if (!res.ok) throw new Error();

      const data = await res.json();
      preview.src = `${data[successKey]}?t=${Date.now()}`;
      originalSrc = preview.src;

      showToast(successMsg);
      localStorage.setItem("system_branding_updated", Date.now());
      reset();
    } catch {
      showToast("Upload failed", "error");
    }
  };

  cancelBtn.onclick = reset;

  function reset() {
    if (blobUrl) URL.revokeObjectURL(blobUrl);
    blobUrl = null;
    pendingFile = null;
    input.value = "";
    preview.src = originalSrc;
    saveBtn.disabled = true;
    cancelBtn.disabled = true;
    saveBtn.parentElement.classList.remove("active");
  }
}
