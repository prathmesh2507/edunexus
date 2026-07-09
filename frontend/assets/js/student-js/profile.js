let profileData = {};

async function loadProfile() {
  try {
    showLoader();
    const response = await authFetch(`${API}/student/profile`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Failed to load profile.");
    profileData = data;
    renderProfile(profileData);
    await loadRequestHistory();
  } catch (error) {
    showToast(error.message || "Failed to load profile.", "error");
  } finally {
    hideLoader();
  }
}

function renderProfile(data) {
  document.getElementById("fullName").value = data.full_name || "";
  document.getElementById("rollNumber").value = data.roll_number || data.user_id || "";
  document.getElementById("email").value = data.email || "";
  document.getElementById("phoneDisplay").value = data.phone || "";
  document.getElementById("addressDisplay").value = data.address || "";
  document.getElementById("dateOfBirth").value = data.date_of_birth || "";
  document.getElementById("department").value = data.department || "";
  document.getElementById("semester").value = data.semester || "";
  document.getElementById("session").value = data.session || "";
}

async function requestProfileUpdate(event) {
  event.preventDefault();
  const updatedFields = {
    phone: document.getElementById("phone").value.trim(),
    address: document.getElementById("updateAddress").value.trim(),
  };
  const reason = document.getElementById("reason").value.trim();
  if (!updatedFields.phone && !updatedFields.address) {
    showToast("Enter at least one profile change.", "error");
    return;
  }

  const submit = event.currentTarget.querySelector('[type="submit"]');
  submit.disabled = true;
  showLoader();
  try {
    const response = await authFetch(`${API}/student/profile/request-update`, {
      method: "POST",
      body: JSON.stringify({ updated_fields: updatedFields, reason }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Failed to submit update request.");
    showToast(data.message || "Profile update request submitted.", "success");
    event.currentTarget.reset();
    document.getElementById("updateSection").style.display = "none";
    await loadRequestHistory();
  } catch (error) {
    showToast(error.message || "Failed to submit update request.", "error");
  } finally {
    submit.disabled = false;
    hideLoader();
  }
}

function showUpdateSection() {
  const section = document.getElementById("updateSection");
  const opening = section.style.display === "none";
  section.style.display = opening ? "block" : "none";
  if (opening) {
    document.getElementById("phone").value = profileData.phone || "";
    document.getElementById("updateAddress").value = profileData.address || "";
  }
}

async function loadRequestHistory() {
  const container = document.getElementById("requestHistory");
  try {
    const response = await authFetch(`${API}/student/profile/update-requests`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not load request history.");
    container.replaceChildren();
    const requests = data.requests || [];
    if (!requests.length) {
      container.textContent = "No profile update requests.";
      return;
    }

    requests.forEach((request) => {
      const item = document.createElement("article");
      item.className = "form-group";
      const title = document.createElement("strong");
      title.textContent = request.status || "Pending";
      const changes = document.createElement("p");
      changes.textContent = Object.entries(request.changes || {})
        .map(([key, value]) => `${key.replaceAll("_", " ")}: ${value}`)
        .join(" | ");
      const date = new Date(request.requested_at);
      const requested = document.createElement("small");
      requested.textContent = Number.isNaN(date.getTime()) ? "" : date.toLocaleString();
      item.append(title, changes, requested);
      if (request.rejected_reason) {
        const reason = document.createElement("p");
        reason.textContent = `Reason: ${request.rejected_reason}`;
        item.append(reason);
      }
      container.append(item);
    });
  } catch (error) {
    container.textContent = error.message || "Could not load request history.";
  }
}

async function changePassword(event) {
  event.preventDefault();
  const currentPassword = document.getElementById("currentPassword").value;
  const newPassword = document.getElementById("newPassword").value;
  const confirmPassword = document.getElementById("confirmPassword").value;
  if (newPassword !== confirmPassword) {
    showToast("New passwords do not match.", "error");
    return;
  }

  const submit = event.currentTarget.querySelector('[type="submit"]');
  submit.disabled = true;
  showLoader();
  try {
    const response = await authFetch(`${API}/auth/change-password`, {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || data.message || "Failed to change password.");
    showToast(data.message || "Password changed. Sign in again.", "success");
    clearAuth();
    setTimeout(() => window.location.assign("/index.html"), 900);
  } catch (error) {
    showToast(error.message || "Failed to change password.", "error");
  } finally {
    submit.disabled = false;
    hideLoader();
  }
}

async function downloadReportCard() {
  showLoader();
  try {
    const response = await authFetch(`${API}/student/report/download`);
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || "Failed to generate report card.");
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "edunexus-report-card.pdf";
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    showToast("Report card downloaded.", "success");
  } catch (error) {
    showToast(error.message || "Failed to download report card.", "error");
  } finally {
    hideLoader();
  }
}

document.addEventListener("DOMContentLoaded", loadProfile);
