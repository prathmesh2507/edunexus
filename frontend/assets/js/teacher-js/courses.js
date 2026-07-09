async function loadCourses() {
  try {
    showLoader();

    const res = await authFetch(`${API}/teacher/my-courses`);

    if (!res.ok) throw new Error();

    const courses = await res.json();

    renderCourses(courses);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load courses", "error");
  }
}

function renderCourses(courses) {
  const grid = document.getElementById("coursesGrid");

  if (!courses || courses.length === 0) {
    grid.innerHTML = `
      <div style="text-align: center; padding: 2rem; color: var(--text-muted);">
        No courses assigned
      </div>
    `;
    return;
  }

  grid.innerHTML = courses.map(course => `
    <div class="card course-card">
      <div class="course-card-header">
        <div>
          <h3 class="course-title">${escapeHtml(course.course_name)}</h3>
          <p class="course-code">${course.course_code}</p>
        </div>
        <div class="course-icon">
          <i class="ph ph-book"></i>
        </div>
      </div>

      <div class="course-stats">
        <div class="course-stat">
          <i class="ph ph-users"></i>
          <span>${course.student_count || 0} Students</span>
        </div>
        <div class="course-stat">
          <i class="ph ph-calendar"></i>
          <span>${course.credit_hours || 3} Credits</span>
        </div>
      </div>

      <div class="course-actions">
        <button class="btn btn-sm btn-primary" onclick="markAttendance('${course.course_id}')">
          <i class="ph ph-check-square"></i> Attendance
        </button>
        <button class="btn btn-sm btn-primary" onclick="enterMarks('${course.course_id}')">
          <i class="ph ph-graduation-cap"></i> Marks
        </button>
      </div>

      <div class="course-details">
        <button class="btn btn-sm btn-text" onclick="viewStudents('${course.course_id}')">
          <i class="ph ph-users"></i> View Students
        </button>
      </div>
    </div>
  `).join('');
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

function markAttendance(courseId) {
  localStorage.setItem('selected_course_id', courseId);
  window.location.href = 'attendance.html';
}

function enterMarks(courseId) {
  localStorage.setItem('selected_course_id', courseId);
  window.location.href = 'marks.html';
}

async function viewStudents(courseId) {
  try {
    showLoader();

    const res = await authFetch(`${API}/teacher/course-students/${courseId}`);

    if (!res.ok) throw new Error();

    const students = await res.json();

    showStudentsModal(students);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load students", "error");
  }
}

function showStudentsModal(students) {
  const modal = document.createElement('div');
  modal.className = 'modal-backdrop open';
  modal.innerHTML = `
    <div class="modal">
      <div class="modal-header">
        <h2>Course Students</h2>
        <button class="modal-close" onclick="this.closest('.modal-backdrop').remove()">&times;</button>
      </div>
      <div class="modal-body">
        <div class="table-scroll">
          <table class="table">
            <thead>
              <tr>
                <th>Roll No</th>
                <th>Name</th>
                <th>Email</th>
              </tr>
            </thead>
            <tbody>
              ${students.map(s => `
                <tr>
                  <td>${s.roll_number}</td>
                  <td>${escapeHtml(s.full_name)}</td>
                  <td>${escapeHtml(s.email)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(modal);
}

document.addEventListener("DOMContentLoaded", () => {
  loadCourses();
});
