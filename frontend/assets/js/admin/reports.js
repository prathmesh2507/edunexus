document.addEventListener("DOMContentLoaded", async () => {
  const status = document.getElementById("reportStatus");
  try {
    const response = await authFetch(`${API}/admin/dashboard`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.msg || data.error || "Could not load report summary.");
    document.getElementById("reportStudents").textContent = data.stats.total_students ?? 0;
    document.getElementById("reportTeachers").textContent = data.stats.total_teachers ?? 0;
    document.getElementById("reportCourses").textContent = data.stats.total_courses ?? 0;
    document.getElementById("reportPeriods").textContent = data.stats.years_sems?.length ?? 0;
    status.textContent = `Department: ${data.stats.department_name || data.stats.department_key}`;
  } catch (error) {
    status.textContent = error.message;
    status.classList.add("module-error");
    showToast(error.message, "error");
  }

  document.getElementById("downloadReport").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    status.textContent = "Generating report...";
    try {
      const response = await authFetch(`${API}/admin/reports/export`);
      const type = response.headers.get("content-type") || "";
      if (!response.ok || !type.includes("application/pdf")) {
        const data = type.includes("application/json") ? await response.json() : {};
        throw new Error(data.msg || data.error || "PDF report generation is unavailable.");
      }

      const blob = await response.blob();
      const disposition = response.headers.get("content-disposition") || "";
      const filename = disposition.match(/filename="?([^";]+)"?/i)?.[1] || "department-report.pdf";
      const downloadUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = downloadUrl;
      link.download = filename;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(downloadUrl);
      status.textContent = "The department PDF report was generated and downloaded.";
      showToast("Report downloaded.", "success");
    } catch (error) {
      status.textContent = error.message;
      status.classList.add("module-error");
      showToast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  });
});
