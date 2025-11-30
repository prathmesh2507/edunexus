// ==========================
// CONFIG
// ==========================
const API = window.location.origin;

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
// DEMO STATS (Temporary)
// ==========================
async function loadStats() {
    const demoStats = {
        departments: 8,
        admins: 6,
        teachers: 28,
        students: 520,
        users: 570,
        librarians: 2
    };

    const stats = [
        { label: "Departments", value: demoStats.departments, icon: "ph-buildings" },
        { label: "Admins", value: demoStats.admins, icon: "ph-user-gear" },
        { label: "Teachers", value: demoStats.teachers, icon: "ph-chalkboard-teacher" },
        { label: "Students", value: demoStats.students, icon: "ph-student" },
        { label: "Users", value: demoStats.users, icon: "ph-users-three" },
        { label: "Librarians", value: demoStats.librarians, icon: "ph-book" },
    ];

    const container = document.getElementById("statsGrid");
    container.innerHTML = "";

    stats.forEach(s => {
        container.innerHTML += `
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
// DEMO PIE CHART (fixed)
// ==========================
let roleChart;
async function loadRoleChart() {
    const ctx = document.getElementById("roleChart");

    const demoRoles = {
        admin: 6,
        manager: 2,
        teacher: 20,
        student: 520,
        librarian: 2
    };

    if (roleChart) roleChart.destroy();

    roleChart = new Chart(ctx, {
        type: "doughnut",
        data: {
            labels: ["Admin", "Manager", "Teacher", "Student", "Librarian"],
            datasets: [{
                data: [
                    demoRoles.admin,
                    demoRoles.manager,
                    demoRoles.teacher,
                    demoRoles.student,
                    demoRoles.librarian
                ],
                backgroundColor: ["#d4af37", "#8b5cf6", "#6366f1", "#22c55e", "#ef4444"]
            }]
        },
        options: {
            responsive: true,
            animation: { animateScale: true }
        }
    });
}

// ==========================
// DEMO BAR CHART (fixed)
// ==========================
let deptChart;
async function loadDeptChart() {
    const ctx = document.getElementById("deptChart");

    const demoData = {
        "Computer Science": 140,
        "Information Tech": 120,
        "Mechanical": 90,
        "Civil": 85,
        "Electrical": 75,
        "Electronics": 70
    };

    if (deptChart) deptChart.destroy();

    deptChart = new Chart(ctx, {
        type: "bar",
        data: {
            labels: Object.keys(demoData),
            datasets: [{
                label: "Students",
                data: Object.values(demoData),
                backgroundColor: "#d4af37"
            }]
        },
        options: {
            responsive: true,
            scales: { y: { beginAtZero: true } },
            animation: { duration: 800 }
        }
    });
}

// ==========================
// DEMO TABLE
// ==========================
async function loadDepartments() {
    const tbody = document.querySelector("#deptTable tbody");

    const demoDepts = [
        { key: "DEPT-CS-452311", name: "Computer Science", desc: "B.Tech CS", admins: 3 },
        { key: "DEPT-IT-227843", name: "Information Tech", desc: "B.Tech IT", admins: 2 },
        { key: "DEPT-ME-111223", name: "Mechanical", desc: "B.Tech ME", admins: 1 }
    ];

    tbody.innerHTML = "";

    demoDepts.forEach(d => {
        tbody.innerHTML += `
            <tr class="fade-in">
                <td>${d.key}</td>
                <td>${d.name}</td>
                <td>${d.desc}</td>
                <td><span class="badge">${d.admins}</span></td>
                <td><button class="btn-outline">View Admins</button></td>
            </tr>
        `;
    });
}

// ==========================
// DEMO LOGS
// ==========================
async function loadLogs() {
    const tbody = document.querySelector("#logsTable tbody");

    const demoLogs = [
        { action: "Department Created", by: "Manager", info: "CS", timestamp: Date.now() },
        { action: "Admin Assigned", by: "Manager", info: "Admin1", timestamp: Date.now() },
        { action: "Student Registered", by: "System", info: "Student123", timestamp: Date.now() },
    ];

    tbody.innerHTML = "";

    demoLogs.forEach(l => {
        tbody.innerHTML += `
            <tr class="fade-in">
                <td>${l.action}</td>
                <td>${l.by}</td>
                <td>${JSON.stringify(l.info)}</td>
                <td>${new Date(l.timestamp).toLocaleString()}</td>
            </tr>
        `;
    });
}

// ==========================
// SIDEBAR TOGGLE FIXED
// ==========================
document.getElementById("hamburgerBtn").addEventListener("click", () => {
    document.getElementById("sidebar").classList.toggle("collapsed");
});

// ==========================
// THEME TOGGLE FIXED
// ==========================
document.getElementById("themeToggle").addEventListener("click", () => {
    document.documentElement.classList.toggle("light");
    localStorage.setItem("theme", document.documentElement.classList.contains("light"));
});

// Apply theme
if (localStorage.getItem("theme") === "true") {
    document.documentElement.classList.add("light");
}

// ==========================
// LOGOUT
// ==========================
document.getElementById("logoutBtn").addEventListener("click", async () => {
    await authFetch(`${API}/auth/logout`, { method: "POST" });
    clearAuth();
    window.location.href = "/index.html";
});

// ==========================
// INIT
// ==========================
async function init() {
    await loadProfile();
    await loadStats();
    await loadRoleChart();
    await loadDeptChart();
    await loadDepartments();
    await loadLogs();
}

init();
