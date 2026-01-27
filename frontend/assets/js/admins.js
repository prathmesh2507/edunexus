/* ==========================================================================
   ADMINS PAGE – FINAL JS (WITH LAYOUT INIT FIX)
   ==========================================================================
   ✔ Sidebar toggle works
   ✔ Theme switch works
   ✔ Mobile sidebar works
   ✔ Desktop collapse works
   ✔ Table / modals untouched
   ========================================================================== */

let admins = [];
let departments = [];

let searchTerm = "";
let statusFilter = "all";
let sortFilter = "az";

let activeAdminId = null;

/* ==========================
   DEMO DATA (REMOVE LATER)
========================== */
function seedDemoData() {
  admins = [
    {
      id: "1",
      admin_key: "ADM-001",
      name: "Rahul Sharma",
      username: "rahul.admin",
      email: "rahul@example.com",
      role: "Admin",
      status: "active",
      department_key: "DEPT-CS",
      department_name: "Computer Science",
      created_at: "2024-01-10",
    },
    {
      id: "2",
      admin_key: "ADM-002",
      name: "Neha Singh",
      username: "neha.admin",
      email: "neha@example.com",
      role: "Admin",
      status: "active",
      department_key: null,
      department_name: null,
      created_at: "2024-01-15",
    },
  ];

  departments = [
    { department_key: "DEPT-CS", name: "Computer Science" },
    { department_key: "DEPT-MECH", name: "Mechanical" },
    { department_key: "DEPT-CIVIL", name: "Civil" },
  ];
}

/* ==========================
   UTILITIES
========================== */
function showToast(msg, type = "success") {
  const box = document.getElementById("toastContainer");
  if (!box) return;

  const t = document.createElement("div");
  t.className = `toast ${type === "error" ? "toast-error" : "toast-success"}`;
  t.innerHTML = `<span>${type === "error" ? "⚠️" : "✅"}</span><span>${msg}</span>`;
  box.appendChild(t);
  setTimeout(() => t.remove(), 3000);
}

function isAssigned(a) {
  return !!a.department_key;
}

/* ==========================
   FILTER + SORT
========================== */
function getFilteredAdmins() {
  let list = [...admins];

  if (searchTerm) {
    const t = searchTerm.toLowerCase();
    list = list.filter(
      (a) =>
        a.admin_key.toLowerCase().includes(t) ||
        a.name.toLowerCase().includes(t) ||
        (a.department_name || "").toLowerCase().includes(t)
    );
  }

  if (statusFilter === "assigned") list = list.filter(isAssigned);
  if (statusFilter === "unassigned") list = list.filter((a) => !isAssigned(a));

  list.sort((a, b) =>
    sortFilter === "az"
      ? a.name.localeCompare(b.name)
      : b.name.localeCompare(a.name)
  );

  return list;
}

/* ==========================
   RENDER TABLE
========================== */
function renderAdmins() {
  const tbody = document.querySelector("#adminTable tbody");
  const count = document.getElementById("adminCount");
  if (!tbody) return;

  tbody.innerHTML = "";
  const rows = getFilteredAdmins();
  if (count) count.textContent = rows.length;

  rows.forEach((a) => {
    /* MAIN ROW */
    const tr = document.createElement("tr");
    tr.className = "admin-row";
    tr.innerHTML = `
      <td>
        <button class="expand-toggle">
          <i class="ph ph-caret-right"></i>
        </button>
      </td>
      <td><span class="admin-key-pill">${a.admin_key}</span></td>
      <td>${a.name}</td>
      <td>${a.department_name || "—"}</td>
      <td>
        <span class="status-badge ${isAssigned(a) ? "assigned" : "unassigned"}">
          ${isAssigned(a) ? "Assigned" : "Not Assigned"}
        </span>
      </td>
      <td>
        <button class="pill-btn edit-btn" data-id="${a.id}">Edit</button>
      </td>
    `;
    tbody.appendChild(tr);

    /* EXPANDED ROW */
    const exp = document.createElement("tr");
    exp.className = "expand-row";
    exp.style.display = "none";
    exp.innerHTML = `
      <td colspan="6">
        <div class="admin-expand-inner">
          <div class="admin-detail-grid">
            <div><div class="admin-detail-label">Username</div><div>${a.username}</div></div>
            <div><div class="admin-detail-label">Email</div><div>${a.email}</div></div>
            <div><div class="admin-detail-label">Role</div><div>${a.role}</div></div>
            <div><div class="admin-detail-label">Created</div><div>${a.created_at}</div></div>
            <div><div class="admin-detail-label">Department</div><div>${a.department_name || "—"}</div></div>
            <div><div class="admin-detail-label">Department Key</div><div>${a.department_key || "—"}</div></div>
          </div>

          <div class="expand-actions">
            <button class="pill-btn assign-btn" data-id="${a.id}">
              Change Assignment
            </button>
            ${
              a.department_key
                ? `<button class="pill-btn delete-btn remove-assign-btn" data-id="${a.id}">
                    Remove Assignment
                  </button>`
                : ""
            }
          </div>
        </div>
      </td>
    `;
    tbody.appendChild(exp);
  });
}

/* ==========================
   EXPAND TOGGLE
========================== */
document.addEventListener("click", (e) => {
  const toggle = e.target.closest(".expand-toggle");
  if (!toggle) return;

  const deptKey = toggle.dataset.expand;
  const expandRow = document.querySelector(
    `tr.expand-row[data-expand-row-for="${deptKey}"]`
  );

  if (!expandRow) return;

  const isOpen = expandRow.classList.contains("active");

  // close all others (same as admins page)
  document.querySelectorAll(".expand-row.active").forEach((row) => {
    row.classList.remove("active");
    row.style.display = "none";
  });

  document.querySelectorAll(".expand-toggle.open").forEach((btn) =>
    btn.classList.remove("open")
  );

  if (!isOpen) {
    expandRow.classList.add("active");
    expandRow.style.display = "table-row";
    toggle.classList.add("open");
  }
});


/* ==========================
   ASSIGNMENT MODALS
========================== */
document.addEventListener("click", (e) => {
  const btn = e.target.closest(".assign-btn");
  if (!btn) return;

  activeAdminId = btn.dataset.id;
  const admin = admins.find((a) => a.id === activeAdminId);

  document.getElementById("assignAdminName").textContent = admin.name;

  const select = document.getElementById("assignDeptSelect");
  select.innerHTML = `<option value="">Select Department</option>`;
  departments.forEach((d) => {
    select.innerHTML += `<option value="${d.department_key}">${d.name}</option>`;
  });

  openModal("assignModal");
});

document.getElementById("saveAssignmentBtn")?.addEventListener("click", () => {
  const select = document.getElementById("assignDeptSelect");
  const deptKey = select.value;
  const dept = departments.find((d) => d.department_key === deptKey);

  const admin = admins.find((a) => a.id === activeAdminId);
  admin.department_key = deptKey || null;
  admin.department_name = dept ? dept.name : null;

  closeModal("assignModal");
  renderAdmins();
  showToast("Department updated");
});

/* ==========================
   REMOVE ASSIGNMENT
========================== */
document.addEventListener("click", (e) => {
  const btn = e.target.closest(".remove-assign-btn");
  if (!btn) return;
  activeAdminId = btn.dataset.id;
  openModal("removeAssignModal");
});

document.getElementById("confirmRemoveAssign")?.addEventListener("click", () => {
  const admin = admins.find((a) => a.id === activeAdminId);
  admin.department_key = null;
  admin.department_name = null;

  closeModal("removeAssignModal");
  renderAdmins();
  showToast("Assignment removed");
});

/* ==========================
   EDIT / DELETE ADMIN
========================== */
document.addEventListener("click", (e) => {
  const btn = e.target.closest(".edit-btn");
  if (!btn) return;

  activeAdminId = btn.dataset.id;
  const a = admins.find((x) => x.id === activeAdminId);

  editAdminName.value = a.name;
  editAdminEmail.value = a.email;
  editAdminStatus.value = a.status;

  openModal("editAdminModal");
});

editAdminForm?.addEventListener("submit", (e) => {
  e.preventDefault();
  const a = admins.find((x) => x.id === activeAdminId);
  a.name = editAdminName.value;
  a.email = editAdminEmail.value;
  a.status = editAdminStatus.value;

  closeModal("editAdminModal");
  renderAdmins();
  showToast("Admin updated");
});

deleteAdminBtn?.addEventListener("click", () => {
  if (!confirm("Delete this admin permanently?")) return;
  admins = admins.filter((a) => a.id !== activeAdminId);
  closeModal("editAdminModal");
  renderAdmins();
  showToast("Admin deleted", "error");
});

/* ==========================
   SEARCH / FILTER / SORT
========================== */
adminSearch?.addEventListener("input", (e) => {
  searchTerm = e.target.value;
  renderAdmins();
});

/* ==========================
   MODAL HELPERS
========================== */
function openModal(id) {
  document.getElementById(id)?.classList.add("open");
}

function closeModal(id) {
  document.getElementById(id)?.classList.remove("open");
}

document.querySelectorAll("[data-close-modal]").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
});

/* ==========================
   INIT (🔥 IMPORTANT FIX)
========================== */
document.addEventListener("DOMContentLoaded", () => {

  // ✅ THIS WAS THE MISSING PIECE
  if (window.AppLayout && typeof AppLayout.initLayout === "function") {
    AppLayout.initLayout();
  }
  loadProfile();
  seedDemoData();   // remove when backend ready
  renderAdmins();
});

const unifiedFilter = document.getElementById("adminUnifiedFilter");

unifiedFilter?.addEventListener("change", (e) => {
  const value = e.target.value;

  // Reset defaults
  statusFilter = "all";
  sortFilter = "az";

  if (value === "assigned" || value === "unassigned") {
    statusFilter = value;
  } else if (value === "az" || value === "za") {
    sortFilter = value;
  } else {
    // all
    statusFilter = "all";
    sortFilter = "az";
  }

  renderAdmins();
});


document.getElementById("btnCreateAdmin")?.addEventListener("click", () => {
  openModal("createAdminModal");
});

createAdminForm?.addEventListener("submit", (e) => {
  e.preventDefault();

  const name = newAdminName.value.trim();
  const username = newAdminUsername.value.trim();
  const email = newAdminEmail.value.trim();

  if (!name || !username || !email) {
    showToast("All fields are required", "error");
    return;
  }

  // DEMO ADMIN (frontend only)
  admins.push({
    id: Date.now().toString(),
    admin_key: `ADM-${Math.floor(100 + Math.random() * 900)}`,
    name,
    username,
    email,
    role: "Admin",
    status: "active",
    department_key: null,
    department_name: null,
    created_at: new Date().toISOString().split("T")[0]
  });

  closeModal("createAdminModal");
  renderAdmins();
  showToast("Admin created (demo mode)");
});
