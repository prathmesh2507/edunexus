document.addEventListener("DOMContentLoaded", async () => {
  const getColors = () => {
    const styles = getComputedStyle(document.documentElement);
    return {
      text: styles.getPropertyValue("--text").trim() || "#f6f1e5",
      muted: styles.getPropertyValue("--text-muted").trim() || "#a79a82",
      border: styles.getPropertyValue("--border-subtle").trim() || "#262019",
    };
  };
  let rolesChart;
  let studentsChart;

  const addStat = (label, value) => {
    const card = document.createElement("section");
    card.className = "card stat-card analytics-stat";
    const name = document.createElement("div");
    name.className = "stat-label";
    name.textContent = label;
    const number = document.createElement("div");
    number.className = "stat-value";
    number.textContent = String(value ?? 0);
    card.append(name, number);
    document.getElementById("analyticsStats").append(card);
  };

  const renderLogs = (logs) => {
    const tbody = document.getElementById("analyticsLogs");
    tbody.replaceChildren();
    if (!logs.length) {
      const row = tbody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 3;
      cell.className = "analytics-empty";
      cell.textContent = "No activity has been recorded.";
      return;
    }
    logs.forEach((log) => {
      const row = tbody.insertRow();
      row.insertCell().textContent = log.action || "Activity";
      row.insertCell().textContent = log.by || "-";
      const timestamp = new Date(log.timestamp);
      row.insertCell().textContent = Number.isNaN(timestamp.getTime()) ? "-" : timestamp.toLocaleString();
    });
  };

  try {
    const endpoints = [
      `${API}/manager/dashboard`,
      `${API}/manager/role-distribution`,
      `${API}/manager/student-distribution`,
      `${API}/manager/logs`,
    ];
    const responses = await Promise.all(endpoints.map((url) => authFetch(url)));
    const payloads = await Promise.all(responses.map((response) => response.json()));
    const failed = responses.findIndex((response) => !response.ok);
    if (failed >= 0) throw new Error(payloads[failed].msg || payloads[failed].error || "Could not load analytics.");

    const stats = payloads[0].stats;
    const roles = payloads[1].roles || {};
    const departmentDistribution = payloads[2].distribution || {};
    addStat("Departments", stats.total_departments);
    addStat("Total users", stats.total_users);
    addStat("Students", stats.students);
    addStat("Teachers", stats.teachers);
    addStat("Admins", stats.admins);
    addStat("Librarians", stats.librarians);
    renderLogs(payloads[3].logs || []);

    if (typeof Chart !== "undefined") {
      const colors = getColors();
      rolesChart = new Chart(document.getElementById("rolesChart"), {
        type: "doughnut",
        data: {
          labels: Object.keys(roles).map((role) => role.toUpperCase()),
          datasets: [{ data: Object.values(roles), backgroundColor: ["#d8b877", "#c89c55", "#a97b3a", "#7589b5", "#68a78b"] }],
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "right", labels: { color: colors.text } } } },
      });
      studentsChart = new Chart(document.getElementById("studentsChart"), {
        type: "bar",
        data: {
          labels: Object.keys(departmentDistribution),
          datasets: [{ label: "Students", data: Object.values(departmentDistribution), backgroundColor: "#d8b877" }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: { ticks: { color: colors.muted }, grid: { display: false } },
            y: { beginAtZero: true, ticks: { color: colors.muted, precision: 0 }, grid: { color: colors.border } },
          },
          plugins: { legend: { labels: { color: colors.text } } },
        },
      });
    } else {
      throw new Error("Chart.js did not load. Check the network connection and retry.");
    }
  } catch (error) {
    showToast(error.message || "Could not load analytics.", "error");
  }
});
