let currentStudents = [];
let totalMarks = 0;

async function loadCoursesDropdown() {
  try {
    const res = await authFetch(`${API}/teacher/my-courses`);

    if (!res.ok) throw new Error();

    const courses = await res.json();

    const select = document.getElementById("courseSelect");
    select.innerHTML = '<option value="">Select Course</option>' +
      courses.map(c => `<option value="${c.course_id}">${c.course_name} (${c.course_code})</option>`).join('');

    // Pre-select if coming from courses page
    const preselected = localStorage.getItem('selected_course_id');
    if (preselected) {
      select.value = preselected;
      localStorage.removeItem('selected_course_id');
      localStorage.removeItem('selected_course_name');
    }
  } catch (err) {
    showToast("Failed to load courses", "error");
  }
}

async function loadStudents() {
  const courseId = document.getElementById("courseSelect").value;
  const assessmentType = document.getElementById("assessmentType").value;
  totalMarks = parseInt(document.getElementById("totalMarks").value);

  if (!courseId || !assessmentType || !totalMarks) {
    showToast("Please fill all fields", "error");
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/teacher/course-students/${courseId}`);

    if (!res.ok) throw new Error();

    currentStudents = await res.json();

    // Add marks field to each student
    currentStudents.forEach(s => {
      s.obtained_marks = 0;
      s.percentage = 0;
    });

    renderStudentList();

    document.getElementById("studentListCard").style.display = "block";

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load students", "error");
  }
}

function renderStudentList() {
  const table = document.getElementById("studentsTable");

  table.innerHTML = currentStudents.map((student, index) => `
    <tr>
      <td>${student.roll_number}</td>
      <td>${student.full_name}</td>
      <td>
        <input
          type="number"
          class="marks-input"
          min="0"
          max="${totalMarks}"
          value="${student.obtained_marks}"
          onchange="updateMarks(${index}, this.value)"
          style="width: 100px; padding: 0.5rem; border: 1px solid var(--border); border-radius: 4px; background: var(--bg-secondary);"
        />
      </td>
      <td>
        <span class="badge ${student.percentage >= 60 ? 'badge-success' : student.percentage >= 40 ? 'badge-warning' : 'badge-error'}">
          ${student.percentage.toFixed(1)}%
        </span>
      </td>
    </tr>
  `).join('');
}

function updateMarks(index, value) {
  const obtained = parseFloat(value) || 0;

  if (obtained > totalMarks) {
    showToast(`Marks cannot exceed ${totalMarks}`, "error");
    currentStudents[index].obtained_marks = totalMarks;
  } else {
    currentStudents[index].obtained_marks = obtained;
  }

  currentStudents[index].percentage = (currentStudents[index].obtained_marks / totalMarks) * 100;

  renderStudentList();
}

async function submitMarks() {
  const courseId = document.getElementById("courseSelect").value;
  const assessmentType = document.getElementById("assessmentType").value;

  if (!courseId || !assessmentType || currentStudents.length === 0) {
    showToast("Please load students first", "error");
    return;
  }

  try {
    showLoader();

    const marks = currentStudents.map(s => ({
      course_id: courseId,
      student_id: s.student_id,
      assessment: assessmentType,
      marks_obtained: s.obtained_marks,
      total_marks: totalMarks
    }));

    const res = await authFetch(`${API}/teacher/marks/bulk`, {
      method: "POST",
      body: JSON.stringify({ records: marks })
    });

    if (!res.ok) throw new Error();

    showToast("Marks submitted successfully", "success");

    // Reset form
    document.getElementById("studentListCard").style.display = "none";
    currentStudents = [];
    document.getElementById("marksForm").reset();

    loadMarksHistory();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to submit marks", "error");
  }
}

async function loadMarksHistory() {
  try {
    const res = await authFetch(`${API}/teacher/marks-history`);

    if (!res.ok) throw new Error();

    const history = await res.json();

    renderHistory(history);
  } catch (err) {
    const table = document.getElementById("historyTable");
    table.innerHTML = `
      <tr>
        <td colspan="6" style="text-align: center; color: var(--text-muted);">
          No marks records found
        </td>
      </tr>
    `;
  }
}

function renderHistory(history) {
  const table = document.getElementById("historyTable");

  if (!history || history.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="6" style="text-align: center; color: var(--text-muted);">
          No marks records found
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = history.map(h => `
    <tr>
      <td>${h.course_name}</td>
      <td>${h.assessment_type}</td>
      <td>${h.total_marks}</td>
      <td>${new Date(h.date).toLocaleDateString()}</td>
      <td>${h.student_count}</td>
      <td>
        <span>Submitted</span>
      </td>
    </tr>
  `).join('');
}

document.addEventListener("DOMContentLoaded", () => {
  loadCoursesDropdown();
  loadMarksHistory();
});
