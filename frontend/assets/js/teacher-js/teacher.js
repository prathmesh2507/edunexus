let attendanceChart;
let marksChart;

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

    const res = await authFetch(`${API}/teacher/dashboard`);

    if (!res.ok) throw new Error();

    const payload = await res.json();
    const data = payload.dashboard || {};

    renderStats(data);
    renderCharts(data);
    renderActivity(data.recent_logs || []);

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
      <div class="stat-label">Total Courses</div>
      <div class="stat-value">${data.total_courses || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Total Students</div>
      <div class="stat-value">${data.total_students || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Classes Today</div>
      <div class="stat-value">${data.classes_today || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Pending Requests</div>
      <div class="stat-value">${data.pending_requests || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Attendance Rate</div>
      <div class="stat-value">${data.attendance_rate || 0}%</div>
    </div>
  `;
}

function renderCharts(data) {
  const theme = getThemeColors();

  // Attendance Chart
  if (attendanceChart) attendanceChart.destroy();

  const attendanceData = data.attendance_trend || { labels: [], values: [] };

  attendanceChart = new Chart(
    document.getElementById("attendanceChart"),
    {
      type: "line",
      data: {
        labels: attendanceData.labels,
        datasets: [{
          label: "Attendance %",
          data: attendanceData.values,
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

  // Marks Distribution Chart
  if (marksChart) marksChart.destroy();

  const marksData = data.marks_distribution || { labels: [], values: [] };

  marksChart = new Chart(
    document.getElementById("marksChart"),
    {
      type: "bar",
      data: {
        labels: marksData.labels,
        datasets: [{
          label: "Students",
          data: marksData.values,
          backgroundColor: "#d8b877"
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

function renderActivity(activities) {
  const table = document.getElementById("activityTable");

  if (!activities || activities.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="4" style="text-align: center; color: var(--text-muted);">
          No recent activities
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = activities.map(activity => `
    <tr>
      <td>${escapeHtml(activity.activity)}</td>
      <td>${escapeHtml(activity.course_name)}</td>
      <td>${activity.date ? new Date(activity.date).toLocaleDateString() : "—"}</td>
      <td><span class="badge badge-${activity.status === 'completed' ? 'success' : 'warning'}">${activity.status}</span></td>
    </tr>
  `).join('');
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

// Listen for theme changes
window.addEventListener("themechange", () => {
  loadDashboard();
});

// Load on page ready
document.addEventListener("DOMContentLoaded", () => {
  loadDashboard();
});
