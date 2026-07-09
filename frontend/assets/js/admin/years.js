document.addEventListener("DOMContentLoaded", () => {
  const tbody = document.getElementById("yearsTable");
  const formPanel = document.getElementById("yearFormPanel");
  const form = document.getElementById("yearForm");
  let periods = [];

  const setRows = (rows) => {
    tbody.replaceChildren();
    if (!rows.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 4;
      td.className = "empty-row";
      td.textContent = "No academic periods have been created yet.";
      tr.append(td);
      tbody.append(tr);
      return;
    }

    rows.forEach((period) => {
      const tr = document.createElement("tr");
      [period.name, period.type === "sem" ? "Semester" : "Academic year", period.start_month || "-", period.end_month || "-"]
        .forEach((value) => {
          const td = document.createElement("td");
          td.textContent = value;
          tr.append(td);
        });
      tbody.append(tr);
    });
  };

  const loadPeriods = async () => {
    tbody.innerHTML = '<tr><td class="empty-row" colspan="4">Loading periods...</td></tr>';
    try {
      const response = await authFetch(`${API}/admin/dashboard`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || data.error || "Failed to load academic periods.");
      periods = data.stats?.years_sems || [];
      document.getElementById("periodCount").textContent = periods.length;
      document.getElementById("yearCount").textContent = periods.filter((period) => period.type === "year").length;
      document.getElementById("semesterCount").textContent = periods.filter((period) => period.type === "sem").length;
      setRows(periods);
    } catch (error) {
      const row = tbody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 4;
      cell.className = "empty-row module-error";
      cell.textContent = error.message;
      showToast(error.message, "error");
    }
  };

  document.getElementById("openYearForm").addEventListener("click", () => {
    formPanel.hidden = false;
    document.getElementById("periodName").focus();
  });
  document.getElementById("cancelYearForm").addEventListener("click", () => {
    formPanel.hidden = true;
    form.reset();
  });
  document.getElementById("refreshYears").addEventListener("click", loadPeriods);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = form.querySelector('[type="submit"]');
    const name = document.getElementById("periodName").value.trim();
    const type = document.getElementById("periodType").value;
    if (periods.some((period) => period.name.toLowerCase() === name.toLowerCase() && period.type === type)) {
      showToast("A period with that name and type already exists.", "error");
      return;
    }

    submit.disabled = true;
    try {
      const response = await authFetch(`${API}/admin/create-year-sem`, {
        method: "POST",
        body: JSON.stringify({
          name,
          type,
          start_month: document.getElementById("startMonth").value.trim(),
          end_month: document.getElementById("endMonth").value.trim(),
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || data.error || "Could not create period.");
      showToast(data.msg || "Academic period created.", "success");
      form.reset();
      formPanel.hidden = true;
      await loadPeriods();
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      submit.disabled = false;
    }
  });

  loadPeriods();
});
