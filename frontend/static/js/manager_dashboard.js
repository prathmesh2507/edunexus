const token = localStorage.getItem('token');
const baseUrl = "http://127.0.0.1:5000";

if (!token) {
  alert("Session expired! Please log in again.");
  window.location.href = "/login.html";
}

// Fetch Dashboard Stats
async function loadStats() {
  const res = await fetch(`${baseUrl}/manager/dashboard`, {
    headers: { Authorization: `Bearer ${token}` }
  });
  const data = await res.json();

  const statsDiv = document.getElementById("stats");
  statsDiv.innerHTML = "";

  const cards = [
    { title: "Departments", value: data.stats.total_departments },
    { title: "Users", value: data.stats.total_users },
    { title: "Teachers", value: data.stats.teachers },
    { title: "Students", value: data.stats.students },
    { title: "Admins", value: data.stats.admins },
    { title: "Librarians", value: data.stats.librarians },
    { title: "Active Sessions", value: data.stats.active_sessions },
  ];

  cards.forEach(c => {
    statsDiv.innerHTML += `
      <div class="bg-gray-800 p-4 rounded-lg text-center shadow-lg">
        <h3 class="text-gray-300">${c.title}</h3>
        <p class="text-2xl font-bold text-blue-400">${c.value}</p>
      </div>`;
  });

  renderAttendanceChart(data.stats.attendance_overview);
}

// Attendance Chart (mock for now)
function renderAttendanceChart(percent) {
  const ctx = document.getElementById("attendanceChart").getContext("2d");
  new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: ["Present %", "Absent %"],
      datasets: [
        {
          data: [percent, 100 - percent],
          backgroundColor: ["#3B82F6", "#EF4444"],
        },
      ],
    },
  });
}

// View Users by Role
document.getElementById("viewUsersBtn").addEventListener("click", async () => {
  const role = document.getElementById("roleSelect").value;
  if (!role) return alert("Select a role first");

  const res = await fetch(`${baseUrl}/manager/view-users?role=${role}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const data = await res.json();

  const tbody = document.querySelector("#usersTable tbody");
  tbody.innerHTML = "";
  data.users.forEach(u => {
    tbody.innerHTML += `
      <tr class="border-b border-gray-700">
        <td>${u.user_id}</td>
        <td>${u.full_name}</td>
        <td>${u.email}</td>
        <td>${u.role}</td>
      </tr>`;
  });
});

// Load Recent Logs
async function loadLogs() {
  const res = await fetch(`${baseUrl}/manager/logs`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const data = await res.json();

  const tbody = document.querySelector("#logsTable tbody");
  tbody.innerHTML = "";
  data.logs.forEach(log => {
    const time = new Date(log.timestamp).toLocaleString();
    tbody.innerHTML += `
      <tr class="border-b border-gray-700">
        <td>${log.action}</td>
        <td>${log.by}</td>
        <td>${time}</td>
      </tr>`;
  });
}

// Download Backup
document.getElementById("backupBtn").addEventListener("click", async () => {
  const res = await fetch(`${baseUrl}/manager/backup`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "backup.json";
  a.click();
});

// Logout
document.getElementById("logoutBtn").addEventListener("click", () => {
  localStorage.removeItem("token");
  window.location.href = "/login.html";
});

// Load Everything
loadStats();
loadLogs();
