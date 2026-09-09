document.addEventListener("DOMContentLoaded", async () => {
  try {
    const [userResponse, dashboardResponse] = await Promise.all([
      authFetch(`${API}/auth/me`),
      authFetch(`${API}/admin/dashboard`),
    ]);
    const user = await userResponse.json();
    const dashboard = await dashboardResponse.json();
    if (!userResponse.ok) throw new Error(user.error || "Could not load profile.");
    if (!dashboardResponse.ok) throw new Error(dashboard.msg || "Could not load department details.");

    document.getElementById("profileFullName").textContent = user.full_name || user.name || "Not provided";
    document.getElementById("profileEmail").textContent = user.email || "Not provided";
    document.getElementById("profileRole").textContent = user.role || "Admin";
    document.getElementById("profileDepartment").textContent =
      dashboard.stats?.department_name || dashboard.stats?.department_key || "Not assigned";
  } catch (error) {
    showToast(error.message, "error");
  }

  document.getElementById("passwordForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const currentPassword = document.getElementById("currentPassword").value;
    const newPassword = document.getElementById("newPassword").value;
    const confirmPassword = document.getElementById("confirmPassword").value;
    if (newPassword !== confirmPassword) {
      showToast("New passwords do not match.", "error");
      return;
    }

    const button = event.currentTarget.querySelector('[type="submit"]');
    button.disabled = true;
    try {
      const response = await authFetch(`${API}/auth/change-password`, {
        method: "POST",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || data.message || "Could not change password.");
      showToast(data.message || "Password changed. Sign in again.", "success");
      clearAuth();
      setTimeout(() => window.location.assign("/index.html"), 900);
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  });
});
