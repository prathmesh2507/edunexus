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
// FETCH MANAGER PROFILE (/auth/me)
// ==========================
async function loadProfile() {
  try {
    const res = await authFetch(`${API}/auth/me`);
    if (!res.ok) throw new Error();

    const user = await res.json();
    document.getElementById("mgrName").innerHTML =
      `${user.full_name} <span style='font-size:0.7rem;'>(${user.role})</span>`;
    document.getElementById("profileName").innerText = user.full_name[0];
  } catch (err) {
    clearAuth();
    window.location.href = "/index.html";
  }
}

// ==========================
// DEMO STATS
// ==========================
async function loadStats() {
  const demo = {
    departments: 8,
    admins: 5,
    teachers: 25,
    students: 320,
    users: 350,
    librarians: 7,
  };

  const stats = [
    { label: "Total Departments", value: demo.departments, icon: "ph-buildings" },
    { label: "Total Admins", value: demo.admins, icon: "ph-user-gear" },
    { label: "Total Teachers", value: demo.teachers, icon: "ph-chalkboard-teacher" },
    { label: "Total Students", value: demo.students, icon: "ph-student" },
    { label: "Total Users", value: demo.users, icon: "ph-users-three" },
    { label: "Total Librarians", value: demo.librarians, icon: "ph-book" },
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

  const demo = {
    Students: 320,
    Teachers: 250,
    Admins: 5,
    Librarians: 7,
  };

  const theme = getThemeColors();

  if (roleChart) roleChart.destroy();

  roleChart = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: Object.keys(demo),
      datasets: [
        {
          data: Object.values(demo),
          backgroundColor: [
            "#f4d38e", // Students
            "#e3bc70", // Teachers
            "#c89c55", // Admins
            "#a97b3a", // Librarians
          ],
        },
      ],
    },
    options: {
      responsive: true,
      plugins: {
        legend: {
          position: "right",
          labels: {
            boxWidth: 13,
            font: { size: 11 },
            color: theme.text,
          },
        },
      },
      animation: {
        animateScale: true,
        animateRotate: true,
        duration: 900,
      },
      cutout: "60%",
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

  const demo = {
    Science: 24,
    Arts: 36,
    Engineering: 30,
    Law: 22,
  };

  const theme = getThemeColors();

  if (deptChart) deptChart.destroy();

  deptChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: Object.keys(demo),
      datasets: [
        {
          label: "Students",
          data: Object.values(demo),
          backgroundColor: "#e3b35a",
        },
      ],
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
          ticks: { stepSize: 10, color: theme.muted, font: { size: 11 } },
          grid: { color: theme.border },
        },
      },
      plugins: {
        legend: {
          display: true,
          labels: { font: { size: 11 }, color: theme.text },
        },
      },
      animation: { duration: 800 },
    },
  });
}

// ==========================
// DEPT TABLE (DEMO DATA)
// ==========================
async function loadDepartments() {
  const tbody = document.querySelector("#deptTable tbody");

  const demo = [
    { name: "Science", admins: "View", key: "DEPT-SCI-001" },
    { name: "Mathematics", admins: "View", key: "DEPT-MATH-002" },
    { name: "Literature", admins: "View", key: "DEPT-LIT-003" },
    { name: "Physics", admins: "View", key: "DEPT-PHY-004" },
    { name: "Economics", admins: "0", key: "DEPT-ECO-005" },
    { name: "Science", admins: "View", key: "DEPT-SCI-001" },
    { name: "Mathematics", admins: "View", key: "DEPT-MATH-002" },
  ];

  tbody.innerHTML = "";

  demo.forEach((d) => {
    tbody.innerHTML += `
      <tr class="fade-in">
        <td>${d.key}</td>
        <td>${d.name}</td>
        <td>-</td>
      </tr>
    `;
  });

  const search = document.getElementById("deptSearch");
  if (search && !search._bound) {
    search.addEventListener("keyup", function () {
      const term = this.value.toLowerCase();
      const rows = document.querySelectorAll("#deptTable tbody tr");
      rows.forEach((r) => {
        r.style.display = r.innerText.toLowerCase().includes(term) ? "" : "none";
      });
    });
    search._bound = true;
  }
}

// ==========================
// LOGS TABLE (DEMO)
// ==========================
async function loadLogs() {
  const tbody = document.querySelector("#logsTable tbody");

  const demo = [
    { action: "Updated student data", by: "Admin", when: "2 hours ago" },
    { action: "Generated report", by: "Manager", when: "5 hours ago" },
    { action: "User login", by: "Student", when: "1 day ago" },
    { action: "prathmesh@gmail.com", by: "System", when: "1 day ago" },
    { action: "Updated student data", by: "Admin", when: "2 hours ago" },
    { action: "Generated report", by: "Manager", when: "5 hours ago" },
  ];

  tbody.innerHTML = "";

  demo.forEach((l) => {
    tbody.innerHTML += `
      <tr class="fade-in">
        <td class="log-action">${l.action}</td>
        <td>${l.by}</td>
        <td>-</td>
        <td class="log-time">${l.when}</td>
      </tr>
    `;
  });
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
