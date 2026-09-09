let attendanceChart;
let performanceChart;

function getThemeColors() {
  const styles = getComputedStyle(document.documentElement);

  return {
    text: styles.getPropertyValue("--text"),
    muted: styles.getPropertyValue("--text-muted"),
    border: styles.getPropertyValue("--border-subtle"),
  };
}

async function loadDashboard() {
  try {
    showLoader();

    const res = await authFetch(`${API}/student/dashboard`);

    if (!res.ok) throw new Error();

    const data = await res.json();

    renderStats(data);
    renderCharts(data);
    renderAnnouncements(data.announcements || []);
    renderAssessments(data.upcoming_assessments || []);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load dashboard", "error");
  }
}

function renderStats(data) {
  const grid = document.getElementById("statsGrid");

  grid.innerHTML = `
    <div class="card stat-card">
      <div class="stat-label">Enrolled Courses</div>
      <div class="stat-value">${data.enrolled_courses || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Attendance</div>
      <div class="stat-value">${data.attendance_percentage || 0}%</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Average Marks</div>
      <div class="stat-value">${data.average_marks || 0}%</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">CGPA</div>
      <div class="stat-value">${data.cgpa || 0.0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Pending Assignments</div>
      <div class="stat-value">${data.pending_assignments || 0}</div>
    </div>
  `;
}

function renderCharts(data) {
  const theme = getThemeColors();

  // Attendance Chart (Donut)
  if (attendanceChart) attendanceChart.destroy();

  const attendanceData = data.attendance_breakdown || {
    present: 85,
    absent: 10,
    late: 5
  };

  attendanceChart = new Chart(
    document.getElementById("attendanceChart"),
    {
      type: "doughnut",
      data: {
        labels: ["Present", "Absent", "Late"],
        datasets: [{
          data: [attendanceData.present, attendanceData.absent, attendanceData.late],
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

  // Performance Chart (Line)
  if (performanceChart) performanceChart.destroy();

  const performanceData = data.performance_trend || {
    labels: ['Week 1', 'Week 2', 'Week 3', 'Week 4'],
    values: [75, 78, 82, 85]
  };

  performanceChart = new Chart(
    document.getElementById("performanceChart"),
    {
      type: "line",
      data: {
        labels: performanceData.labels,
        datasets: [{
          label: "Average Marks %",
          data: performanceData.values,
          borderColor: "#d8b877",
          backgroundColor: "rgba(216, 184, 119, 0.1)",
          tension: 0.4,
          fill: true
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            labels: { color: theme.text }
          }
        },
        scales: {
          y: {
            beginAtZero: true,
            max: 100,
            ticks: { color: theme.text }
          },
          x: {
            ticks: { color: theme.text }
          }
        }
      }
    }
  );
}

function renderAnnouncements(announcements) {
  const container = document.getElementById("announcementsList");

  if (!announcements || announcements.length === 0) {
    container.innerHTML = `
      <div style="text-align: center; padding: 2rem; color: var(--text-muted);">
        No announcements
      </div>
    `;
    return;
  }

  container.innerHTML = announcements.map(ann => `
    <div class="announcement-item" style="padding: 1rem; border-bottom: 1px solid var(--border);">
      <div style="display: flex; justify-content: space-between; align-items: start;">
        <div>
          <strong style="color: var(--gold);">${ann.title}</strong>
          <p style="margin: 0.5rem 0; color: var(--text);">${ann.content}</p>
          <small style="color: var(--text-muted);">
            ${ann.course_name} - ${new Date(ann.date).toLocaleDateString()}
          </small>
        </div>
      </div>
    </div>
  `).join('');
}

function renderAssessments(assessments) {
  const table = document.getElementById("assessmentsTable");

  if (!assessments || assessments.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="4" style="text-align: center; color: var(--text-muted);">
          No upcoming assessments
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = assessments.map(assess => `
    <tr>
      <td>${assess.course_name}</td>
      <td><span class="badge badge-info">${assess.assessment_type}</span></td>
      <td>${new Date(assess.date).toLocaleDateString()}</td>
      <td>${assess.total_marks}</td>
    </tr>
  `).join('');
}

window.addEventListener("themechange", () => {
  loadDashboard();
});

document.addEventListener("DOMContentLoaded", () => {
  loadDashboard();
});
