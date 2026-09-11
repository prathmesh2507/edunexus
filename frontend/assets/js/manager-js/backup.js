/* ===============================
   backup.js (FINAL FIXED)
   =============================== */

const API_BASE = window.location.origin;

/* ===============================
   SAFE TOAST (NO RECURSION)
   =============================== */
function safeToast(msg, type = "info") {
  if (window.showToast && typeof window.showToast === "function") {
    window.showToast(msg, type);
  } else {
    console.log(`[${type.toUpperCase()}] ${msg}`);
  }
}

/* ===============================
   BACKUP DOWNLOAD (NO authFetch)
   =============================== */
async function downloadBackup(format) {
  const loader = document.getElementById("backupLoader");

  try {
    loader.classList.add("active");

    const token = getAccessToken();
    if (!token) {
      safeToast("Please login again", "error");
      window.location.href = "/index.html";
      return;
    }

    const res = await fetch(
      `/manager/backup?format=${format}`,
      {
        method: "GET",
        headers: {
          "Authorization": `Bearer ${token}`
        }
      }
    );

    if (res.status === 401) {
      safeToast("Session expired. Please login again.", "error");
      clearAuth();
      window.location.href = "/index.html";
      return;
    }

    if (!res.ok) {
      safeToast("Backup download failed", "error");
      return;
    }

    const blob = await res.blob();

    const now = new Date();
    const filename =
      `backup_${now.toISOString().replace(/[:.]/g, "-")}.${format}`;

    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;

    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);

    safeToast("Backup downloaded successfully", "success");

  } catch (err) {
    console.error(err);
    safeToast("Network error while downloading backup", "error");
  } finally {
    loader.classList.remove("active");
  }
}

/* ===============================
   SAVE BACKUP SCHEDULE
   =============================== */
async function saveBackupSchedule() {
  const frequency = document.getElementById("backupFrequency").value;
  const time = document.getElementById("backupTime").value;

  try {
    const res = await authFetch("/manager/backup/schedule", {
      method: "POST",
      body: JSON.stringify({ frequency, time })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "Failed to save schedule");
    safeToast("Backup schedule saved", "success");
    await loadSchedule();
  } catch (error) {
    safeToast(error.message || "Failed to save schedule", "error");
  }
}

/* ===============================
   LOAD BACKUP SCHEDULE
   =============================== */
async function loadSchedule() {
  const res = await authFetch("/manager/backup/schedule");
  if (!res || !res.ok) return;

  const data = await res.json();
  if (!data.settings?.enabled) {
    document.getElementById("nextBackupRun").textContent = "No schedule configured.";
    return;
  }

  async function loadBackupMode() {
    const res = await authFetch("/manager/backup/config");
    if (!res || !res.ok) return;
    const config = await res.json();
    if (config.backend !== "postgres") return;

    document.querySelectorAll(".mongo-backup-format").forEach((button) => {
      button.hidden = true;
    });
    document.getElementById("postgresBackupButton").hidden = false;
    document.getElementById("backupFormatHelp").textContent =
      "PostgreSQL dump is the restorable full-database backup.";
    document.getElementById("restoreFormatHelp").textContent =
      config.restore_enabled
        ? "Restores only to the separately configured staging database."
        : "Restore is disabled until a separate staging database is configured.";
    restoreEnabled = Boolean(config.restore_enabled);
    confirmBtn.disabled = !restoreEnabled;
    document.getElementById("restoreFile").accept = ".dump";
  }

  document.getElementById("backupFrequency").value = data.settings.frequency;
  document.getElementById("backupTime").value = data.settings.time;
  document.getElementById("nextBackupRun").textContent =
    `Scheduled ${data.settings.frequency} at ${data.settings.time}`;
}

/* ===============================
   RESTORE MODAL
   =============================== */
const modal = document.getElementById("restoreModal");
const confirmInput = document.getElementById("restoreConfirmInput");
const confirmBtn = document.getElementById("confirmRestoreBtn");
let restoreEnabled = true;

function openRestoreModal() {
  modal.classList.add("active");
  confirmInput.value = "";
  confirmBtn.disabled = true;
}

function closeRestoreModal() {
  modal.classList.remove("active");
}

confirmInput.addEventListener("input", () => {
  confirmBtn.disabled =
    !restoreEnabled || confirmInput.value !== "RESTORE_EDUNEXUS";
});

confirmBtn.addEventListener("click", async () => {
  const fileInput = document.getElementById("restoreFile");
  const confirmValue = confirmInput.value.trim();

  if (!fileInput.files.length) {
    safeToast("Select a backup file", "error");
    return;
  }

  const selectedFile = fileInput.files[0];

  const formData = new FormData();
  formData.append("file", selectedFile);
  formData.append("confirm_phrase", confirmValue);

  try {
    const res = await authFetch("/manager/restore-backup", {
      method: "POST",
      body: formData
    });

    if (!res) return;

    const data = await res.json();

    if (res.ok) {
      safeToast("System restored successfully", "success");
      closeRestoreModal();
    } else {
      safeToast(data.error || "Restore failed", "error");
    }

  } catch (err) {
    console.error(err);
    safeToast("Network error during restore", "error");
  }
});

/* ===============================
   PAGE INIT
   =============================== */
document.addEventListener("DOMContentLoaded", async () => {
  try {
    await loadProfile();
    await loadBackupMode();
    await loadSchedule();
  } catch (err) {
    console.warn("Init skipped:", err);
  }
});
