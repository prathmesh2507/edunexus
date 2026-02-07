// NOTE: API comes from auth.js (window.location.origin)

// Helper to read current theme colors from CSS variables
function getThemeColors() {
  const styles = getComputedStyle(document.documentElement);
  return {
    text: styles.getPropertyValue("--text").trim() || "#f6f1e5",
    muted: styles.getPropertyValue("--text-muted").trim() || "#a79a82",
    border: styles.getPropertyValue("--border-subtle").trim() || "#262019",
  };
}

// ==========================
// DEMO STATS
// ==========================
async function loadStats() {
  const res = await authFetch(`${API}/manager/dashboard`);
  const data = await res.json();

  if (!res.ok) throw new Error("Failed to load dashboard stats");

  const stats = [
    { label: "Total Departments", value: data.stats.total_departments, icon: "ph-buildings" },
    { label: "Total Users", value: data.stats.total_users, icon: "ph-users-three" },
    { label: "Total Admins", value: data.stats.admins, icon: "ph-user-gear" },
    { label: "Total Teachers", value: data.stats.teachers, icon: "ph-chalkboard-teacher" },
    { label: "Total Librarians", value: data.stats.librarians, icon: "ph-book" },
    { label: "Total Students", value: data.stats.students, icon: "ph-student" },
    ];

  const grid = document.getElementById("statsGrid");
  grid.innerHTML = "";

  stats.forEach((s) => {
    grid.innerHTML += `
      <div class="card stat-card fade-in">
        <div class="stat-card-header">
          <span class="stat-label">${s.label}</span>
          <i class="ph ${s.icon} stat-icon"></i>
        </div>
        <div class="stat-value">${s.value}</div>
      </div>
    `;
  });
}


// ==========================
// PIE CHART (ROLE DISTRIBUTION)
// ==========================
let roleChart;
async function loadRoleChart() {
  const ctx = document.getElementById("roleChart");
  if (!ctx) return;

  const res = await authFetch(`${API}/manager/role-distribution`);
  const data = await res.json();

  if (!res.ok) throw new Error("Failed to load role distribution");

  const roles = data.roles;
  const theme = getThemeColors();

  if (roleChart) roleChart.destroy();

  roleChart = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: Object.keys(roles).map(r => r.toUpperCase()),
      datasets: [{
        data: Object.values(roles),
        backgroundColor: [
          "#f4d38e",
          "#e3bc70",
          "#c89c55",
          "#a97b3a",
          "#8b6a3f",
        ],
      }],
    },
    options: {
      responsive: true,
      plugins: {
        legend: {
          position: "right",
          labels: { color: theme.text, font: { size: 11 } },
        },
      },
      cutout: "60%",
      animation: { duration: 900 },
    },
  });
}


// ==========================
// BAR CHART (STUDENTS PER DEPT)
// ==========================
let deptChart;
async function loadDeptChart() {
  const ctx = document.getElementById("deptChart");
  if (!ctx) return;

  const res = await authFetch(`${API}/manager/student-distribution`);
  const data = await res.json();

  if (!res.ok) throw new Error("Failed to load student distribution");

  const dist = data.distribution;
  const theme = getThemeColors();

  if (deptChart) deptChart.destroy();

  deptChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: Object.keys(dist),
      datasets: [{
        label: "Students",
        data: Object.values(dist),
        backgroundColor: "#e3b35a",
      }],
    },
    options: {
      responsive: true,
      scales: {
        x: {
          ticks: { color: theme.muted, font: { size: 11 } },
          grid: { display: false },
        },
        y: {
          beginAtZero: true,
          ticks: { color: theme.muted, stepSize: 10 },
          grid: { color: theme.border },
        },
      },
      plugins: {
        legend: { labels: { color: theme.text } },
      },
      animation: { duration: 800 },
    },
  });
}

async function loadDepartments() {
  const tbody = document.querySelector("#deptTable tbody");
  if (!tbody) return;

  tbody.innerHTML = `
    <tr>
      <td colspan="3" style="text-align:center;opacity:0.6;">Loading...</td>
    </tr>
  `;

  try {
    const res = await authFetch(`${API}/manager/departments`);
    const data = await res.json();

    if (!res.ok) throw new Error("Failed to load departments");

    tbody.innerHTML = "";

    if (!data.departments || data.departments.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="3" style="text-align:center;opacity:0.6;">
            No departments found
          </td>
        </tr>
      `;
      return;
    }

    data.departments.forEach((d) => {
      tbody.innerHTML += `
        <tr class="fade-in">
          <td>${d.department_key}</td>
          <td>${d.name}</td>
          <td>${d.description || "-"}</td>
        </tr>
      `;
    });

  } catch (err) {
    console.error(err);
    tbody.innerHTML = `
      <tr>
        <td colspan="3" style="text-align:center;color:#ff7b7b;">
          Failed to load departments
        </td>
      </tr>
    `;
  }
}


async function loadLogs() {
  const tbody = document.querySelector("#logsTable tbody");
  if (!tbody) return;

  tbody.innerHTML = `
    <tr>
      <td colspan="4" style="text-align:center;opacity:0.6;">Loading...</td>
    </tr>
  `;

  try {
    const res = await authFetch(`${API}/manager/logs`);
    const data = await res.json();

    if (!res.ok) throw new Error("Failed to load logs");

    tbody.innerHTML = "";

    if (!data.logs || data.logs.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="4" style="text-align:center;opacity:0.6;">
            No logs available
          </td>
        </tr>
      `;
      return;
    }

    data.logs.forEach((log) => {
      const when = log.timestamp
        ? new Date(log.timestamp).toLocaleString()
        : "-";

      const info =
        log.department_key ||
        log.admin_id ||
        "-";

      tbody.innerHTML += `
        <tr class="fade-in">
          <td class="log-action">${log.action}</td>
          <td>${log.by || "-"}</td>
          <td>${info}</td>
          <td class="log-time">${when}</td>
        </tr>
      `;
    });

  } catch (err) {
    console.error(err);
    tbody.innerHTML = `
      <tr>
        <td colspan="4" style="text-align:center;color:#ff7b7b;">
          Failed to load logs
        </td>
      </tr>
    `;
  }
}


// ==========================
// INIT (uses global layout)
// ==========================
async function init() {
  if (window.AppLayout && typeof AppLayout.initLayout === "function") {
    AppLayout.initLayout({
      onThemeChange: () => {
        // re-draw charts with new theme colors
        loadRoleChart();
        loadDeptChart();
      },
    });
  }

  await loadProfile();
  await loadStats();
  await loadRoleChart();
  await loadDeptChart();
  await loadDepartments();   
  await loadLogs();
}

document.addEventListener("DOMContentLoaded", init);
