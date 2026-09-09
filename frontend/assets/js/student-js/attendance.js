let currentMonth = new Date();
let attendanceData = [];
let attendanceChart;

function getThemeColors() {
  const styles = getComputedStyle(document.documentElement);
  return {
    text: styles.getPropertyValue("--text"),
    muted: styles.getPropertyValue("--text-muted"),
    border: styles.getPropertyValue("--border-subtle"),
  };
}

async function loadAttendance() {
  try {
    showLoader();

    const res = await authFetch(`${API}/student/attendance`);

    if (!res.ok) {
      const error = await res.json().catch(() => ({}));
      throw new Error(error.error || error.msg || "Failed to load attendance.");
    }

    const data = await res.json();

    attendanceData = data;

    renderStats(data);
    renderCourseAttendance(data.by_course || []);
    renderCalendar();
    renderChart(data);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast(err.message || "Failed to load attendance", "error");
  }
}

function renderStats(data) {
  const grid = document.getElementById("attendanceStats");

  grid.innerHTML = `
    <div class="card stat-card">
      <div class="stat-label">Total Classes</div>
      <div class="stat-value">${data.total_classes || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Present</div>
      <div class="stat-value" style="color: var(--success);">${data.present || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Absent</div>
      <div class="stat-value" style="color: var(--error);">${data.absent || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Late</div>
      <div class="stat-value" style="color: var(--warning);">${data.late || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Attendance %</div>
      <div class="stat-value ${data.attendance_percentage >= 75 ? 'text-success' : 'text-error'}">
        ${data.attendance_percentage || 0}%
      </div>
    </div>
  `;
}

function renderCourseAttendance(courses) {
  const table = document.getElementById("courseAttendanceTable");

  if (!courses || courses.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="6" style="text-align: center; color: var(--text-muted);">
          No attendance records
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = courses.map(course => `
    <tr>
      <td><strong>${course.course_name}</strong></td>
      <td><span class="badge badge-success">${course.present}</span></td>
      <td><span class="badge badge-error">${course.absent}</span></td>
      <td><span class="badge badge-warning">${course.late}</span></td>
      <td>${course.total_classes}</td>
      <td>
        <span class="badge ${course.percentage >= 75 ? 'badge-success' : 'badge-error'}">
          ${course.percentage.toFixed(1)}%
        </span>
      </td>
    </tr>
  `).join('');
}

function renderCalendar() {
  const monthNames = ["January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"];

  document.getElementById("currentMonth").textContent =
    `${monthNames[currentMonth.getMonth()]} ${currentMonth.getFullYear()}`;

  const calendar = document.getElementById("calendar");

  // Get first day of month
  const firstDay = new Date(currentMonth.getFullYear(), currentMonth.getMonth(), 1);
  const lastDay = new Date(currentMonth.getFullYear(), currentMonth.getMonth() + 1, 0);

  let html = '<div style="display: grid; grid-template-columns: repeat(7, 1fr); gap: 0.5rem;">';

  // Day headers
  const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  days.forEach(day => {
    html += `<div style="text-align: center; font-weight: 600; padding: 0.5rem; color: var(--text-muted);">${day}</div>`;
  });

  // Empty cells before first day
  for (let i = 0; i < firstDay.getDay(); i++) {
    html += '<div></div>';
  }

  // Calendar days
  for (let day = 1; day <= lastDay.getDate(); day++) {
    const date = new Date(currentMonth.getFullYear(), currentMonth.getMonth(), day);
    const dateStr = date.toISOString().split('T')[0];

    // Check attendance status for this day
    const status = getAttendanceStatus(dateStr);

    let bgColor = 'transparent';
    let border = '1px solid var(--border)';

    if (status === 'present') {
      bgColor = 'rgba(74, 222, 128, 0.2)';
      border = '1px solid #4ade80';
    } else if (status === 'absent') {
      bgColor = 'rgba(239, 68, 68, 0.2)';
      border = '1px solid #ef4444';
    } else if (status === 'late') {
      bgColor = 'rgba(251, 191, 36, 0.2)';
      border = '1px solid #fbbf24';
    }

    const isToday = new Date().toDateString() === date.toDateString();

    html += `
      <div style="
        padding: 0.5rem;
        text-align: center;
        border: ${border};
        border-radius: 4px;
        background: ${bgColor};
        ${isToday ? 'font-weight: 600; box-shadow: 0 0 0 2px var(--gold);' : ''}
      ">
        ${day}
      </div>
    `;
  }

  html += '</div>';

  // Legend
  html += `
    <div style="display: flex; gap: 1rem; margin-top: 1rem; justify-content: center; flex-wrap: wrap;">
      <div style="display: flex; align-items: center; gap: 0.5rem;">
        <div style="width: 20px; height: 20px; background: rgba(74, 222, 128, 0.2); border: 1px solid #4ade80; border-radius: 4px;"></div>
        <span>Present</span>
      </div>
      <div style="display: flex; align-items: center; gap: 0.5rem;">
        <div style="width: 20px; height: 20px; background: rgba(239, 68, 68, 0.2); border: 1px solid #ef4444; border-radius: 4px;"></div>
        <span>Absent</span>
      </div>
      <div style="display: flex; align-items: center; gap: 0.5rem;">
        <div style="width: 20px; height: 20px; background: rgba(251, 191, 36, 0.2); border: 1px solid #fbbf24; border-radius: 4px;"></div>
        <span>Late</span>
      </div>
    </div>
  `;

  calendar.innerHTML = html;
}

function getAttendanceStatus(dateStr) {
  if (!attendanceData.calendar) return null;

  const record = attendanceData.calendar.find(r => r.date.startsWith(dateStr));
  return record ? record.status : null;
}

function changeMonth(direction) {
  currentMonth.setMonth(currentMonth.getMonth() + direction);
  renderCalendar();
}

function renderChart(data) {
  const theme = getThemeColors();

  if (attendanceChart) attendanceChart.destroy();

  attendanceChart = new Chart(
    document.getElementById("attendanceBreakdownChart"),
    {
      type: "pie",
      data: {
        labels: ["Present", "Absent", "Late"],
        datasets: [{
          data: [data.present || 0, data.absent || 0, data.late || 0],
          backgroundColor: ["#4ade80", "#ef4444", "#fbbf24"]
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            labels: { color: theme.text }
          }
        }
      }
    }
  );
}

window.addEventListener("themechange", () => {
  loadAttendance();
});

document.addEventListener("DOMContentLoaded", () => {
  loadAttendance();
});
