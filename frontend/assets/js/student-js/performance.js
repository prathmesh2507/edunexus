let performanceChart;

function getThemeColors() {
  const styles = getComputedStyle(document.documentElement);
  return {
    text: styles.getPropertyValue("--text"),
    muted: styles.getPropertyValue("--text-muted"),
    border: styles.getPropertyValue("--border-subtle"),
  };
}

async function loadPerformance() {
  try {
    showLoader();

    const res = await authFetch(`${API}/student/marks`);

    if (!res.ok) {
      const error = await res.json().catch(() => ({}));
      throw new Error(error.error || error.msg || "Failed to load performance data.");
    }

    const data = await res.json();

    renderStats(data);
    renderMarksTable(data.marks || []);
    renderChart(data);
    renderGPACalculator(data);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast(err.message || "Failed to load performance data", "error");
  }
}

function renderStats(data) {
  const grid = document.getElementById("performanceStats");

  grid.innerHTML = `
    <div class="card stat-card">
      <div class="stat-label">Average Marks</div>
      <div class="stat-value">${data.average_marks || 0}%</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Highest Score</div>
      <div class="stat-value" style="color: var(--success);">${data.highest_marks || 0}%</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Total Assessments</div>
      <div class="stat-value">${data.total_assessments || 0}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">CGPA</div>
      <div class="stat-value">${data.cgpa ?? "Not configured"}</div>
    </div>

    <div class="card stat-card">
      <div class="stat-label">Current Semester GPA</div>
      <div class="stat-value">${data.sgpa ?? "Not configured"}</div>
    </div>
  `;
}

function renderMarksTable(marks) {
  const table = document.getElementById("marksTable");

  if (!marks || marks.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="6" style="text-align: center; color: var(--text-muted);">
          No marks entered yet
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = marks.map(mark => {
    const percentage = mark.percentage ?? (
      mark.total_marks ? (mark.obtained_marks / mark.total_marks) * 100 : 0
    );
    const grade = getGrade(percentage);

    return `
      <tr>
        <td><strong>${mark.course_name}</strong></td>
        <td>${mark.assessment_type}</td>
        <td>${mark.obtained_marks}</td>
        <td>${mark.total_marks}</td>
        <td>
          <span class="badge ${percentage >= 60 ? 'badge-success' : percentage >= 40 ? 'badge-warning' : 'badge-error'}">
            ${percentage.toFixed(1)}%
          </span>
        </td>
        <td><strong>${grade}</strong></td>
      </tr>
    `;
  }).join('');
}

function getGrade(percentage) {
  if (percentage >= 90) return 'A+';
  if (percentage >= 80) return 'A';
  if (percentage >= 70) return 'B+';
  if (percentage >= 60) return 'B';
  if (percentage >= 50) return 'C+';
  if (percentage >= 40) return 'C';
  if (percentage >= 35) return 'D';
  return 'F';
}

function renderChart(data) {
  const theme = getThemeColors();

  if (performanceChart) performanceChart.destroy();

  const chartData = data.performance_trend || { labels: [], values: [] };

  performanceChart = new Chart(
    document.getElementById("performanceTrendChart"),
    {
      type: "line",
      data: {
        labels: chartData.labels,
        datasets: [{
          label: "Marks %",
          data: chartData.values,
          borderColor: "#d8b877",
          backgroundColor: "rgba(216, 184, 119, 0.1)",
          tension: 0.4,
          fill: true,
          pointRadius: 5,
          pointHoverRadius: 7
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

function renderGPACalculator(data) {
  const container = document.getElementById("gpaCalculator");

  const gpaData = data.gpa_breakdown || [];

  if (gpaData.length === 0) {
    container.innerHTML = `
      <div style="text-align: center; color: var(--text-muted);">
        No GPA data available
      </div>
    `;
    return;
  }

  let html = `
    <div style="display: grid; gap: 1rem;">
      <table class="table">
        <thead>
          <tr>
            <th>Course</th>
            <th>Credit Hours</th>
            <th>Grade</th>
            <th>Grade Points</th>
            <th>Total Points</th>
          </tr>
        </thead>
        <tbody>
  `;

  let totalCredits = 0;
  let totalPoints = 0;

  gpaData.forEach(course => {
    totalCredits += course.credit_hours;
    totalPoints += course.grade_points * course.credit_hours;

    html += `
      <tr>
        <td>${course.course_name}</td>
        <td>${course.credit_hours}</td>
        <td><strong>${course.grade}</strong></td>
        <td>${course.grade_points.toFixed(2)}</td>
        <td>${(course.grade_points * course.credit_hours).toFixed(2)}</td>
      </tr>
    `;
  });

  const gpa = totalCredits > 0 ? (totalPoints / totalCredits).toFixed(2) : '0.00';

  html += `
        </tbody>
        <tfoot>
          <tr style="font-weight: 600; background: var(--bg-tertiary);">
            <td>Total</td>
            <td>${totalCredits}</td>
            <td colspan="2">GPA:</td>
            <td style="color: var(--gold); font-size: 1.25rem;">${gpa}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  `;

  container.innerHTML = html;
}

async function downloadReportCard() {
  showLoader();
  try {
    const response = await authFetch(`${API}/student/report/download`);
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || "Failed to generate report card.");
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = "edunexus-report-card.pdf";
    link.click();
    URL.revokeObjectURL(url);
    showToast("Report card downloaded.", "success");
  } catch (err) {
    showToast(err.message || "Failed to download report card", "error");
  } finally {
    hideLoader();
  }
}

window.addEventListener("themechange", () => {
  loadPerformance();
});

document.addEventListener("DOMContentLoaded", () => {
  loadPerformance();
});
