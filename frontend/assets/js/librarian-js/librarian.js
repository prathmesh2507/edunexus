let issueReturnChart;
let popularBooksChart;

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

    const res = await authFetch(`${API}/librarian/dashboard`);

    if (!res.ok) throw new Error();

    const payload = await res.json();
    const data = payload.dashboard || {};
    const statistics = data.statistics || {};

    renderStats({
      total_books: statistics.total_books || 0,
      issued_books: statistics.currently_issued || 0,
      available_books: Math.max((statistics.total_books || 0) - (statistics.currently_issued || 0), 0),
      overdue_books_count: statistics.overdue_books || 0,
      total_fines: statistics.total_fines_pending || 0
    });
    renderCharts(data);
    renderActivity(data.recent_activities || []);
    renderOverdueBooks(data.overdue_books || []);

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
      <div class="stat-label">Total Books</div>
      <div class="stat-value">${data.total_books || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Issued Books</div>
      <div class="stat-value">${data.issued_books || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Available Books</div>
      <div class="stat-value" style="color: var(--success);">${data.available_books || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Overdue Books</div>
      <div class="stat-value" style="color: var(--error);">${data.overdue_books_count || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Total Fines</div>
      <div class="stat-value">$${data.total_fines || 0}</div>
    </div>
  `;
}

function renderCharts(data) {
  const theme = getThemeColors();

  // Issue/Return Trend Chart
  if (issueReturnChart) issueReturnChart.destroy();

  const trendData = data.issue_return_trend || { labels: [], issued: [], returned: [] };

  issueReturnChart = new Chart(
    document.getElementById("issueReturnChart"),
    {
      type: "line",
      data: {
        labels: trendData.labels,
        datasets: [
          {
            label: "Issued",
            data: trendData.issued,
            borderColor: "#d8b877",
            backgroundColor: "rgba(216, 184, 119, 0.1)",
            tension: 0.4
          },
          {
            label: "Returned",
            data: trendData.returned,
            borderColor: "#4ade80",
            backgroundColor: "rgba(74, 222, 128, 0.1)",
            tension: 0.4
          }
        ]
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

  // Popular Books Chart
  if (popularBooksChart) popularBooksChart.destroy();

  const popularData = data.popular_books || { labels: [], values: [] };

  popularBooksChart = new Chart(
    document.getElementById("popularBooksChart"),
    {
      type: "bar",
      data: {
        labels: popularData.labels,
        datasets: [{
          label: "Issue Count",
          data: popularData.values,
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
        <td colspan="5" style="text-align: center; color: var(--text-muted);">
          No recent activities
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = activities.map(activity => `
    <tr>
      <td>${escapeHtml(activity.student_name)}</td>
      <td>${escapeHtml(activity.book_title)}</td>
      <td><span class="badge badge-${activity.action === 'issue' ? 'warning' : 'success'}">${activity.action}</span></td>
      <td>${activity.date ? new Date(activity.date).toLocaleDateString() : "—"}</td>
      <td><span class="badge badge-info">${activity.status}</span></td>
    </tr>
  `).join('');
}

function renderOverdueBooks(overdueBooks) {
  const table = document.getElementById("overdueTable");

  if (!overdueBooks || overdueBooks.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="6" style="text-align: center; color: var(--text-muted);">
          No overdue books
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = overdueBooks.map(book => `
    <tr>
      <td>${escapeHtml(book.student_name)}</td>
      <td>${escapeHtml(book.book_title)}</td>
      <td>${new Date(book.issue_date).toLocaleDateString()}</td>
      <td>${new Date(book.due_date).toLocaleDateString()}</td>
      <td><span class="badge badge-error">${book.days_overdue}</span></td>
      <td><strong>${new Intl.NumberFormat(undefined, { style: "currency", currency: "USD" }).format(book.estimated_fine || 0)}</strong></td>
    </tr>
  `).join('');
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

window.addEventListener("themechange", () => {
  loadDashboard();
});

document.addEventListener("DOMContentLoaded", () => {
  loadDashboard();
});
