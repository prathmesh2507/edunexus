document.addEventListener("DOMContentLoaded", async () => {
  const status = document.getElementById("examinationStatus");
  const tbody = document.getElementById("studentExaminationRows");
  try {
    const res = await authFetch(`${API}/student/examinations`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to load examinations");
    tbody.replaceChildren();
    for (const exam of data.examinations || []) {
      const tr = document.createElement("tr");
      for (const value of [
        exam.name,
        exam.scheduled_at || "-",
        exam.duration_minutes ? `${exam.duration_minutes} min` : "-",
        exam.status,
        exam.instructions || "-",
      ]) {
        const td = document.createElement("td");
        td.textContent = value;
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }
    if (!data.examinations || data.examinations.length === 0) {
      status.textContent = "No examinations are scheduled.";
    }
  } catch (error) {
    status.textContent = error.message || "Failed to load examinations";
  }
});
