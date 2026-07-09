let currentStudents = [];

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
  const date = document.getElementById("attendanceDate").value;
  const period = document.getElementById("periodSelect").value;

  if (!courseId || !date || !period) {
    showToast("Please fill all fields", "error");
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/teacher/course-students/${courseId}`);

    if (!res.ok) throw new Error();

    currentStudents = await res.json();

    // Add attendance status to each student
    currentStudents.forEach(s => s.status = 'present');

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
        <div class="radio-group">
          <label class="radio-label">
            <input type="radio" name="status_${index}" value="present"
              ${student.status === 'present' ? 'checked' : ''}
              onchange="updateStudentStatus(${index}, 'present')" />
            <span class="radio-text">Present</span>
          </label>
          <label class="radio-label">
            <input type="radio" name="status_${index}" value="absent"
              ${student.status === 'absent' ? 'checked' : ''}
              onchange="updateStudentStatus(${index}, 'absent')" />
            <span class="radio-text">Absent</span>
          </label>
          <label class="radio-label">
            <input type="radio" name="status_${index}" value="late"
              ${student.status === 'late' ? 'checked' : ''}
              onchange="updateStudentStatus(${index}, 'late')" />
            <span class="radio-text">Late</span>
          </label>
        </div>
      </td>
    </tr>
  `).join('');
}

function updateStudentStatus(index, status) {
  currentStudents[index].status = status;
}

function markAllPresent() {
  currentStudents.forEach(s => s.status = 'present');
  renderStudentList();
  showToast("All students marked present", "success");
}

async function submitAttendance() {
  const courseId = document.getElementById("courseSelect").value;
  const date = document.getElementById("attendanceDate").value;
  const period = document.getElementById("periodSelect").value;

  if (!courseId || !date || !period || currentStudents.length === 0) {
    showToast("Please load students first", "error");
    return;
  }

  try {
    showLoader();

    const attendance = currentStudents.map(s => ({
      course_id: courseId,
      student_id: s.student_id,
      date,
      period: Number(period),
      status: s.status[0].toUpperCase() + s.status.slice(1)
    }));

    const res = await authFetch(`${API}/teacher/attendance/bulk`, {
      method: "POST",
      body: JSON.stringify({ records: attendance })
    });

    if (!res.ok) throw new Error();

    showToast("Attendance submitted successfully", "success");

    // Reset form
    document.getElementById("studentListCard").style.display = "none";
    currentStudents = [];

    loadAttendanceHistory();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to submit attendance", "error");
  }
}

async function loadAttendanceHistory() {
  try {
    const res = await authFetch(`${API}/teacher/attendance-history`);

    if (!res.ok) throw new Error();

    const history = await res.json();

    renderHistory(history);
  } catch (err) {
    const table = document.getElementById("historyTable");
    table.innerHTML = `
      <tr>
        <td colspan="6" style="text-align: center; color: var(--text-muted);">
          No attendance records found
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
          No attendance records found
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = history.map(h => `
    <tr>
      <td>${h.course_name}</td>
      <td>${new Date(h.date).toLocaleDateString()}</td>
      <td>Period ${h.period}</td>
      <td><span class="badge badge-success">${h.present_count}</span></td>
      <td><span class="badge badge-error">${h.absent_count}</span></td>
      <td>
        <span>${h.attendance_count} records</span>
      </td>
    </tr>
  `).join('');
}

document.addEventListener("DOMContentLoaded", () => {
  // Set today's date
  document.getElementById("attendanceDate").valueAsDate = new Date();

  loadCoursesDropdown();
  loadAttendanceHistory();
});
