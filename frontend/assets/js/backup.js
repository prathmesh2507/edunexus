const API_BASE = window.location.origin;

function safeToast(msg, type = "info") {
  if (typeof safeToast === "function") {
    safeToast(msg, type);
  } else {
    console.warn("Toast:", msg);
  }
}


/* BACKUP DOWNLOAD */
async function downloadBackup(format) {
  const loader = document.getElementById("backupLoader");

  try {
    // ⏳ show loader
    loader.classList.add("active");

    const res = await authFetch(
      `/manager/backup?format=${format}`,
      { method: "GET" }
    );

    if (!res.ok) {
      safeToast("Backup download failed", "error");
      return;
    }

    const blob = await res.blob();

    // 📁 timestamped filename
    const now = new Date();
    const date =
      now.getFullYear() + "-" +
      String(now.getMonth() + 1).padStart(2, "0") + "-" +
      String(now.getDate()).padStart(2, "0");

    const time =
      String(now.getHours()).padStart(2, "0") + "-" +
      String(now.getMinutes()).padStart(2, "0");

    const filename = `backup_${date}_${time}.${format}`;

    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;

    document.body.appendChild(a);
    a.click();
    a.remove();

    window.URL.revokeObjectURL(url);

    safeToast("Backup downloaded successfully", "success");

  } catch (err) {
    console.error(err);
    safeToast("Network error while downloading backup", "error");

  } finally {
    // ⏳ hide loader
    loader.classList.remove("active");
  }
}


/* SCHEDULE */
async function saveBackupSchedule() {
  const frequency = document.getElementById("backupFrequency").value;
  const time = document.getElementById("backupTime").value;

  const res = await authFetch("/manager/backup/schedule", {
    method: "POST",
    body: JSON.stringify({ frequency, time })
  });

  if (res.ok) {
    safeToast("Backup schedule saved", "success");
    loadSchedule();
  } else {
    safeToast("Failed to save schedule", "error");
  }
}

async function loadSchedule() {
  const res = await authFetch("/manager/backup/schedule");
  if (!res.ok) return;

  const data = await res.json();
  if (!data.settings) return;

  document.getElementById("backupFrequency").value = data.settings.frequency;
  document.getElementById("backupTime").value = data.settings.time;
  document.getElementById("nextBackupRun").textContent =
    `Scheduled ${data.settings.frequency} at ${data.settings.time}`;
}

/* RESTORE MODAL */
const modal = document.getElementById("restoreModal");
const confirmInput = document.getElementById("restoreConfirmInput");
const confirmBtn = document.getElementById("confirmRestoreBtn");

function openRestoreModal() {
  modal.classList.add("active");
  confirmInput.value = "";
  confirmBtn.disabled = true;
}

function closeRestoreModal() {
  modal.classList.remove("active");
}

confirmInput.addEventListener("input", () => {
  confirmBtn.disabled = confirmInput.value !== "RESTORE";
});

confirmBtn.addEventListener("click", async () => {
  const fileInput = document.getElementById("restoreFile");

  if (!fileInput.files.length) {
    safeToast("Select a JSON backup file", "error");
    return;
  }

  const formData = new FormData();
  formData.append("file", fileInput.files[0]);

  const res = await authFetch("/manager/restore-backup", {
    method: "POST",
    body: formData
  });

  const data = await res.json();

  if (res.ok) {
    safeToast("System restored successfully", "success");
    closeRestoreModal();
  } else {
    safeToast(data.error || "Restore failed", "error");
  }
});

document.addEventListener("DOMContentLoaded", async () => {
  loadProfile().catch(err => {
    console.warn("Profile load skipped:", err.message);
  });

  await loadSchedule();
  await loadProfile();
});
