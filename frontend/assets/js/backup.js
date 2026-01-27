const API_BASE = window.location.origin;

/* BACKUP DOWNLOAD */
function downloadBackup(format) {
  window.location.href = `${API_BASE}/manager/backup?format=${format}`;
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
    showToast("Backup schedule saved", "success");
    loadSchedule();
  } else {
    showToast("Failed to save schedule", "error");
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
    showToast("Select a JSON backup file", "error");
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
    showToast("System restored successfully", "success");
    closeRestoreModal();
  } else {
    showToast(data.error || "Restore failed", "error");
  }
});

document.addEventListener("DOMContentLoaded", async () => {
  loadProfile().catch(err => {
    console.warn("Profile load skipped:", err.message);
  });

  await loadSchedule();
  await loadProfile();
});
