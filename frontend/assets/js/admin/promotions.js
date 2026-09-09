document.addEventListener("DOMContentLoaded", () => {
  const table = document.getElementById("promotionTable");
  const selectedIds = new Set();
  let students = [];
  let periods = [];

  const periodName = (id) => periods.find((period) => period._id === id)?.name || "Unassigned";

  const render = () => {
    const source = document.getElementById("sourcePeriod").value;
    const term = document.getElementById("promotionSearch").value.trim().toLowerCase();
    const visible = students.filter((student) => {
      const matchesPeriod = !source || student.year_sem_id === source;
      const matchesSearch = `${student.user_id} ${student.full_name} ${student.email}`.toLowerCase().includes(term);
      return matchesPeriod && matchesSearch;
    });

    table.replaceChildren();
    if (!visible.length) {
      const row = table.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 5;
      cell.className = "empty-row";
      cell.textContent = "No students match this period and search.";
    } else {
      visible.forEach((student) => {
        const row = table.insertRow();
        const selection = row.insertCell();
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.checked = selectedIds.has(student.user_id);
        checkbox.setAttribute("aria-label", `Select ${student.full_name}`);
        checkbox.addEventListener("change", () => {
          if (checkbox.checked) selectedIds.add(student.user_id);
          else selectedIds.delete(student.user_id);
          updateSelection();
        });
        selection.append(checkbox);
        [student.user_id, student.full_name, student.email, periodName(student.year_sem_id)].forEach((value) => {
          row.insertCell().textContent = value || "-";
        });
      });
    }

    document.getElementById("selectAllCheckbox").checked =
      visible.length > 0 && visible.every((student) => selectedIds.has(student.user_id));
    updateSelection();
  };

  const updateSelection = () => {
    document.getElementById("selectedCount").textContent = `${selectedIds.size} selected`;
    document.getElementById("promoteSelected").disabled =
      selectedIds.size === 0 || !document.getElementById("targetPeriod").value;
  };

  const load = async () => {
    try {
      const response = await authFetch(`${API}/admin/students`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || data.error || "Could not load students.");
      students = data.students || [];
      periods = data.years_sems || [];
      const sourceSelect = document.getElementById("sourcePeriod");
      const targetSelect = document.getElementById("targetPeriod");
      sourceSelect.replaceChildren(new Option("All periods", ""));
      targetSelect.replaceChildren(new Option("Select destination period", ""));
      periods.forEach((period) => {
        sourceSelect.append(new Option(period.name, period._id));
        targetSelect.append(new Option(period.name, period._id));
      });
      render();
    } catch (error) {
      table.innerHTML = '<tr><td class="empty-row module-error" colspan="5">Could not load students.</td></tr>';
      showToast(error.message, "error");
    }
  };

  document.getElementById("sourcePeriod").addEventListener("change", render);
  document.getElementById("promotionSearch").addEventListener("input", render);
  document.getElementById("targetPeriod").addEventListener("change", updateSelection);
  document.getElementById("selectAllStudents").addEventListener("click", () => {
    const source = document.getElementById("sourcePeriod").value;
    const term = document.getElementById("promotionSearch").value.trim().toLowerCase();
    students.filter((student) => (!source || student.year_sem_id === source) &&
      `${student.user_id} ${student.full_name} ${student.email}`.toLowerCase().includes(term))
      .forEach((student) => selectedIds.add(student.user_id));
    render();
  });
  document.getElementById("selectAllCheckbox").addEventListener("change", (event) => {
    const source = document.getElementById("sourcePeriod").value;
    const term = document.getElementById("promotionSearch").value.trim().toLowerCase();
    students.filter((student) => (!source || student.year_sem_id === source) &&
      `${student.user_id} ${student.full_name} ${student.email}`.toLowerCase().includes(term))
      .forEach((student) => {
        if (event.currentTarget.checked) selectedIds.add(student.user_id);
        else selectedIds.delete(student.user_id);
      });
    render();
  });

  document.getElementById("promoteSelected").addEventListener("click", async (event) => {
    const targetId = document.getElementById("targetPeriod").value;
    if (!targetId) {
      showToast("Choose a destination period.", "error");
      return;
    }
    const selected = students.filter((student) => selectedIds.has(student.user_id));
    const actualChanges = selected.filter((student) => student.year_sem_id !== targetId);
    if (!actualChanges.length) {
      showToast("Selected students are already in that period.", "error");
      return;
    }
    if (!window.confirm(`Move ${actualChanges.length} student(s) to ${periodName(targetId)}?`)) return;

    event.currentTarget.disabled = true;
    try {
      const response = await authFetch(`${API}/admin/promote-students`, {
        method: "POST",
        body: JSON.stringify({
          ids: actualChanges.map((student) => student.user_id),
          target_year_sem_id: targetId,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || data.error || "Could not promote students.");
      showToast(data.msg || "Students promoted.", "success");
      selectedIds.clear();
      await load();
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      updateSelection();
    }
  });

  load();
});
