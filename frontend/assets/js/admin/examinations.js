document.addEventListener("DOMContentLoaded", () => {
  const status = document.getElementById("examinationStatus");
  const rows = document.getElementById("examinationRows");

  async function loadExaminations() {
    const res = await authFetch(`${API}/admin/examinations`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.msg || "Failed to load examinations");
    rows.replaceChildren();
    for (const exam of data.examinations || []) {
      const tr = document.createElement("tr");
      const action = exam.status === "published"
        ? "Published"
        : `<button type="button" data-publish="${exam.id}">Publish results</button>`;
      for (const value of [
        exam.name,
        exam.course_id,
        exam.total_marks,
        exam.scheduled_at || "-",
        exam.status,
      ]) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      }
      const actionCell = document.createElement("td");
      actionCell.innerHTML = action;
      tr.appendChild(actionCell);
      rows.appendChild(tr);
    }
  }

  rows.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-publish]");
    if (!button) return;
    const res = await authFetch(`${API}/admin/examinations/${button.dataset.publish}/publish`, {
      method: "POST",
    });
    const data = await res.json();
    status.textContent = res.ok ? "Examination results published." : (data.msg || "Publication failed.");
    if (res.ok) await loadExaminations();
  });

  document.getElementById("examinationForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const scheduled = document.getElementById("examScheduled").value;
    const payload = {
      course_id: document.getElementById("examCourse").value,
      name: document.getElementById("examName").value,
      assessment_type: document.getElementById("examType").value,
      total_marks: document.getElementById("examTotal").value,
      scheduled_at: scheduled ? new Date(scheduled).toISOString() : null,
      duration_minutes: document.getElementById("examDuration").value || null,
      instructions: document.getElementById("examInstructions").value,
    };
    const res = await authFetch(`${API}/admin/examinations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    status.textContent = res.ok ? "Examination created." : (data.msg || "Creation failed.");
    if (res.ok) {
      event.target.reset();
      await loadExaminations();
    }
  });

  loadExaminations().catch((error) => {
    status.textContent = error.message;
  });
});
