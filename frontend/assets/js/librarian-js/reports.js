let reportChart;

function getThemeColors() {
  const styles = getComputedStyle(document.documentElement);
  return {
    text: styles.getPropertyValue("--text"),
    muted: styles.getPropertyValue("--text-muted"),
    border: styles.getPropertyValue("--border-subtle"),
  };
}

function updateReportView() {
  const reportType = document.getElementById("reportType").value;

  const titles = {
    issue_return: "Issue/Return Statistics",
    popular_books: "Popular Books",
    overdue: "Overdue Books Report",
    student_activity: "Student Activity",
    category_wise: "Category-wise Analysis"
  };

  document.getElementById("chartTitle").textContent = titles[reportType];

  loadReportData();
}

async function loadReportData() {
  const reportType = document.getElementById("reportType").value;
  const dateRange = document.getElementById("dateRange").value;

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/reports/data/${reportType}?days=${dateRange}`);

    if (!res.ok) throw new Error();

    const payload = await res.json();
    const data = payload.data || {};

    renderReport(reportType, data);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load report", "error");
  }
}

function renderReport(reportType, data) {
  switch (reportType) {
    case 'issue_return':
      renderIssueReturnReport(data);
      break;
    case 'popular_books':
      renderPopularBooksReport(data);
      break;
    case 'overdue':
      renderOverdueReport(data);
      break;
    case 'student_activity':
      renderStudentActivityReport(data);
      break;
    case 'category_wise':
      renderCategoryReport(data);
      break;
  }

  renderSummaryStats(data.summary || {});
}

function renderIssueReturnReport(data) {
  const theme = getThemeColors();

  if (reportChart) reportChart.destroy();

  reportChart = new Chart(
    document.getElementById("reportChart"),
    {
      type: "line",
      data: {
        labels: data.labels || [],
        datasets: [
          {
            label: "Issues",
            data: data.issues || [],
            borderColor: "#d8b877",
            backgroundColor: "rgba(216, 184, 119, 0.1)",
            tension: 0.4,
            fill: true
          },
          {
            label: "Returns",
            data: data.returns || [],
            borderColor: "#4ade80",
            backgroundColor: "rgba(74, 222, 128, 0.1)",
            tension: 0.4,
            fill: true
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: theme.text } }
        },
        scales: {
          y: { beginAtZero: true, ticks: { color: theme.text } },
          x: { ticks: { color: theme.text } }
        }
      }
    }
  );

  // Update table
  const table = document.getElementById("reportTable");
  const tableData = data.table_data || [];

  table.innerHTML = tableData.length === 0 ?
    '<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No data available</td></tr>' :
    tableData.map(row => `
      <tr>
        <td>${row.date}</td>
        <td><span class="badge badge-warning">${row.issues}</span></td>
        <td><span class="badge badge-success">${row.returns}</span></td>
        <td><span class="badge badge-error">${row.overdue}</span></td>
      </tr>
    `).join('');
}

function renderPopularBooksReport(data) {
  const theme = getThemeColors();

  if (reportChart) reportChart.destroy();

  reportChart = new Chart(
    document.getElementById("reportChart"),
    {
      type: "bar",
      data: {
        labels: data.labels || [],
        datasets: [{
          label: "Issue Count",
          data: data.values || [],
          backgroundColor: "#d8b877"
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        indexAxis: 'y',
        plugins: {
          legend: { labels: { color: theme.text } }
        },
        scales: {
          y: { ticks: { color: theme.text } },
          x: { beginAtZero: true, ticks: { color: theme.text } }
        }
      }
    }
  );

  // Update table headers
  document.getElementById("tableHead").innerHTML = `
    <tr>
      <th>Book Title</th>
      <th>Author</th>
      <th>Issue Count</th>
      <th>Category</th>
    </tr>
  `;

  const table = document.getElementById("reportTable");
  const books = data.books || [];

  table.innerHTML = books.length === 0 ?
    '<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No data available</td></tr>' :
    books.map(book => `
      <tr>
        <td><strong>${escapeHtml(book.title)}</strong></td>
        <td>${escapeHtml(book.author)}</td>
        <td><span class="badge badge-info">${book.issue_count}</span></td>
        <td>${escapeHtml(book.category)}</td>
      </tr>
    `).join('');
}

function renderOverdueReport(data) {
  const theme = getThemeColors();

  if (reportChart) reportChart.destroy();

  reportChart = new Chart(
    document.getElementById("reportChart"),
    {
      type: "doughnut",
      data: {
        labels: data.labels || [],
        datasets: [{
          data: data.values || [],
          backgroundColor: ["#fbbf24", "#fb923c", "#f87171", "#dc2626"]
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: theme.text } }
        }
      }
    }
  );

  document.getElementById("tableHead").innerHTML = `
    <tr>
      <th>Student</th>
      <th>Book</th>
      <th>Days Overdue</th>
      <th>Fine</th>
    </tr>
  `;

  const table = document.getElementById("reportTable");
  const overdueBooks = data.overdue_books || [];

  table.innerHTML = overdueBooks.length === 0 ?
    '<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No overdue books</td></tr>' :
    overdueBooks.map(book => `
      <tr>
        <td>${escapeHtml(book.student_name)}</td>
        <td>${escapeHtml(book.book_title)}</td>
        <td><span class="badge badge-error">${book.days_overdue}</span></td>
        <td><strong style="color: var(--gold);">$${book.fine}</strong></td>
      </tr>
    `).join('');
}

function renderStudentActivityReport(data) {
  const theme = getThemeColors();

  if (reportChart) reportChart.destroy();

  reportChart = new Chart(
    document.getElementById("reportChart"),
    {
      type: "bar",
      data: {
        labels: data.labels || [],
        datasets: [{
          label: "Books Issued",
          data: data.values || [],
          backgroundColor: "#d8b877"
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: theme.text } }
        },
        scales: {
          y: { beginAtZero: true, ticks: { color: theme.text } },
          x: { ticks: { color: theme.text } }
        }
      }
    }
  );

  document.getElementById("tableHead").innerHTML = `
    <tr>
      <th>Student</th>
      <th>Books Issued</th>
      <th>Books Returned</th>
      <th>Currently Holding</th>
    </tr>
  `;

  const table = document.getElementById("reportTable");
  const students = data.students || [];

  table.innerHTML = students.length === 0 ?
    '<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No data available</td></tr>' :
    students.map(student => `
      <tr>
        <td><strong>${escapeHtml(student.name)}</strong></td>
        <td><span class="badge badge-info">${student.issued}</span></td>
        <td><span class="badge badge-success">${student.returned}</span></td>
        <td><span class="badge badge-warning">${student.holding}</span></td>
      </tr>
    `).join('');
}

function renderCategoryReport(data) {
  const theme = getThemeColors();

  if (reportChart) reportChart.destroy();

  reportChart = new Chart(
    document.getElementById("reportChart"),
    {
      type: "pie",
      data: {
        labels: data.labels || [],
        datasets: [{
          data: data.values || [],
          backgroundColor: ["#d8b877", "#4ade80", "#60a5fa", "#f472b6", "#a78bfa"]
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: theme.text } }
        }
      }
    }
  );

  document.getElementById("tableHead").innerHTML = `
    <tr>
      <th>Category</th>
      <th>Total Books</th>
      <th>Total Issues</th>
      <th>Percentage</th>
    </tr>
  `;

  const table = document.getElementById("reportTable");
  const categories = data.categories || [];

  table.innerHTML = categories.length === 0 ?
    '<tr><td colspan="4" style="text-align: center; color: var(--text-muted);">No data available</td></tr>' :
    categories.map(cat => `
      <tr>
        <td><strong>${escapeHtml(cat.name)}</strong></td>
        <td>${cat.total_books}</td>
        <td><span class="badge badge-info">${cat.total_issues}</span></td>
        <td>${cat.percentage}%</td>
      </tr>
    `).join('');
}

function renderSummaryStats(summary) {
  const statsDiv = document.getElementById("summaryStats");

  statsDiv.innerHTML = `
    <div class="card stat-card">
      <div class="stat-label">Total Issues</div>
      <div class="stat-value">${summary.total_issues || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Total Returns</div>
      <div class="stat-value">${summary.total_returns || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Active Issues</div>
      <div class="stat-value">${summary.active_issues || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Overdue Books</div>
      <div class="stat-value" style="color: var(--error);">${summary.overdue_books || 0}</div>
    </div>
  `;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

async function exportReport() {
  try {
    showLoader();
    const res = await authFetch(`${API}/librarian/reports/library`);
    if (!res.ok) throw new Error("Report export failed");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "library_report.pdf";
    link.click();
    URL.revokeObjectURL(url);

    hideLoader();
    showToast("Report export started", "success");
  } catch (err) {
    hideLoader();
    showToast(err.message || "Failed to export report", "error");
  }
}

window.addEventListener("themechange", () => {
  if (reportChart) {
    loadReportData();
  }
});

document.addEventListener("DOMContentLoaded", () => {
  loadReportData();
});
