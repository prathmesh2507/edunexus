/* ============================================================
   MANAGE ADMINS – FINAL PRODUCTION JS
   EduNexus
============================================================ */

let admins = [];
let departments = [];

let searchTerm = "";
let statusFilter = "all";
let sortFilter = "az";

let activeAdminId = null;

document.getElementById("btnCreateAdmin")?.addEventListener("click", () => {
  document.getElementById("createAdminModal").classList.add("open");
});

document.addEventListener("change", async (e) => {
  const toggle = e.target.closest(".status-toggle");
  if (!toggle) return;

  const adminId = toggle.dataset.id;
  const active = toggle.checked;

  try {
    await authFetch(`${API}/manager/toggle-admin-status`, {
      method: "POST",
      body: JSON.stringify({
        admin_id: adminId,
        active: active
      })
    });

    showToast(
      active ? "Admin enabled" : "Admin disabled"
    );

    loadAdmins();
  } catch (err) {
    toggle.checked = !active; // revert
    showToast("Failed to update status", "error");
  }
});


/* ==========================
   TOAST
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

/* ==========================
   HELPERS
========================== */
const isAssigned = (a) => !!a.department_key;

/* ==========================
   FILTER + SORT
========================== */
function getFilteredAdmins() {
  let list = [...admins];

  if (searchTerm) {
    const t = searchTerm.toLowerCase();
    list = list.filter(
      (a) =>
        a.id.toLowerCase().includes(t) ||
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

let passwordAdminId = null;

// Open modal
document.addEventListener("click", (e) => {
  const btn = e.target.closest(".change-password-btn");
  if (!btn) return;

  passwordAdminId = btn.dataset.id;
  changePasswordModal.classList.add("open");
});

// Close modal
["closeChangePwd", "cancelChangePwd"].forEach((id) => {
  document.getElementById(id)?.addEventListener("click", () => {
    changePasswordModal.classList.remove("open");
    newAdminPassword.value = "";
  });
});
//gshdb

// Submit password change
changePasswordForm.addEventListener("submit", async (e) => {
  e.preventDefault();

  const password = newAdminPassword.value.trim();
  if (!password) return;

  const confirmed = confirm(
    "Are you sure you want to change this admin’s password?\n\nThe admin will need to log in again."
  );

  if (!confirmed) return;

  try {
    await authFetch(`${API}/manager/change-admin-password`, {
      method: "POST",
      body: JSON.stringify({
        admin_id: passwordAdminId,
        password: password,
      }),
    });

    showToast("Password updated successfully");
    changePasswordModal.classList.remove("open");
    newAdminPassword.value = "";
  } catch (err) {
    showToast("Failed to update password", "error");
  }
});


/* ==========================
   RENDER TABLE
========================== */
function renderAdmins() {
  const tbody = document.querySelector("#adminTable tbody");
  const count = document.getElementById("adminCount");
  const empty = document.getElementById("adminEmptyState");

  tbody.innerHTML = "";
  const rows = getFilteredAdmins();
  count.textContent = rows.length;

  if (rows.length === 0) {
    empty.style.display = "block";
    return;
  }
  empty.style.display = "none";

  rows.forEach((a) => {
    /* MAIN ROW */
    tbody.insertAdjacentHTML(
      "beforeend",
      `
      <tr class="admin-row">
        <td>
          <button class="expand-toggle" data-expand="${a.id}">
            <i class="ph ph-caret-right"></i>
          </button>
        </td>
        <td><span class="admin-key-pill">${a.id}</span></td>
        <td>${a.name}</td>
        <td>${a.department_name || "—"}</td>
        <td>
          <span class="status-badge ${isAssigned(a) ? "assigned" : "unassigned"}">
            ${isAssigned(a) ? "Assigned" : "Not Assigned"}
          </span>
        </td>
        <td>
          <label class="status-switch">
  <input type="checkbox"
         class="status-toggle"
         data-id="${a.id}"
         ${a.is_active ? "checked" : ""}>
  <span class="slider"></span>
</label>

        </td>
      </tr>
      <tr class="expand-row" data-expand-row-for="${a.id}" style="display:none">
        <td colspan="6">
          <div class="admin-expand-wrap">
  <div class="admin-expand-header">
    <div>
      <h4>Admin Details — ${a.name}</h4>
      <p>Administrator profile and department assignment.</p>
    </div>

    <button class="btn-gold edit-btn" data-id="${a.id}">
    Edit Admin
  </button>
  </div>

  <div class="admin-expand-rows">
    <div class="detail-row">
      <span>Admin ID</span>
      <strong>${a.id}</strong>
    </div>

    <div class="detail-row">
      <span>Email</span>
      <strong>${a.email}</strong>
    </div>


    <div class="detail-row">
      <span>Department</span>
      <strong>${a.department_name || "—"}</strong>
    </div>

    <div class="detail-row">
      <span>Department Key</span>
      <strong>${a.department_key || "—"}</strong>
    </div>
  </div>

  <div class="admin-expand-actions">
    <button class="pill-btn warning-btn change-password-btn"
        data-id="${a.id}">
  Change Password
</button>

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
      </tr>
    `
    );
  });
}

/* ==========================
   EXPAND / COLLAPSE
========================== */
document.addEventListener("click", (e) => {
  const toggle = e.target.closest(".expand-toggle");
  if (!toggle) return;

  const id = toggle.dataset.expand;
  const row = document.querySelector(
    `tr.expand-row[data-expand-row-for="${id}"]`
  );

  const isOpen = row.classList.contains("open");

  // Close all others smoothly
  document.querySelectorAll(".expand-row.open").forEach((r) => {
    r.classList.remove("open");

    // wait for animation before hiding
    setTimeout(() => {
      r.style.display = "none";
    }, 300);
  });

  document.querySelectorAll(".expand-toggle").forEach((t) => {
    t.classList.remove("open");
  });

  // Toggle selected
  if (!isOpen) {
    row.style.display = "table-row";

    // force reflow so animation triggers
    row.offsetHeight;

    row.classList.add("open");
    toggle.classList.add("open");
  }
});




/* ==========================
   SEARCH / FILTER
========================== */
adminSearch.addEventListener("input", (e) => {
  searchTerm = e.target.value;
  renderAdmins();
});

adminUnifiedFilter.addEventListener("change", (e) => {
  const val = e.target.value;
  if (val === "az" || val === "za") sortFilter = val;
  else statusFilter = val;
  renderAdmins();
});

/* ==========================
   LOAD DATA
========================== */
async function loadAdmins() {
  const res = await authFetch(`${API}/manager/admins`);
  const data = await res.json();
  admins = data.admins || [];
  renderAdmins();
}

async function loadDepartments() {
  const res = await authFetch(`${API}/manager/departments`);
  const data = await res.json();
  departments = data.departments || [];
}

/* ==========================
   CREATE ADMIN
========================== */
createAdminForm.addEventListener("submit", async (e) => {
  e.preventDefault();

  const name = newAdminName.value.trim();
  const email = newAdminEmail.value.trim();

  try {
    const response = await authFetch(`${API}/manager/create-admin`, {
      method: "POST",
      body: JSON.stringify({ full_name: name, email }),
    });
    const result = await response.json();
    if (!response.ok && !result.account_created) {
      throw new Error(result.error || result.message || "Admin could not be created");
    }

    createAdminModal.classList.remove("open");
    showToast(result.message || "Admin created");
    loadAdmins();
  } catch (error) {
    showToast(error.message || "Admin could not be created", "error");
  }
});

/* ==========================
   EDIT ADMIN
========================== */
document.addEventListener("click", (e) => {
  const btn = e.target.closest(".edit-btn");
  if (!btn) return;

  const admin = admins.find((a) => a.id === btn.dataset.id);
  activeAdminId = admin.id;

  editAdminName.value = admin.name;
  editAdminEmail.value = admin.email;


  editAdminModal.classList.add("open");
});

editAdminForm.addEventListener("submit", async (e) => {
  e.preventDefault();

  try {
    await authFetch(`${API}/manager/update-admin`, {
      method: "PUT",
      body: JSON.stringify({
        admin_id: activeAdminId,
        full_name: editAdminName.value.trim(),
        email: editAdminEmail.value.trim(),
      }),
    });

    editAdminModal.classList.remove("open");
    showToast("Admin updated successfully");
    loadAdmins();
  } catch (err) {
    showToast("Failed to update admin", "error");
  }
});

document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-close-modal]");
  if (!btn) return;

  const modalId = btn.dataset.closeModal;
  const modal = document.getElementById(modalId);

  if (modal) {
    modal.classList.remove("open");
  }
});


/* ==========================
   ASSIGN / REMOVE ASSIGNMENT
========================== */
document.addEventListener("click", async (e) => {
  const assignBtn = e.target.closest(".assign-btn");
  const removeBtn = e.target.closest(".remove-assign-btn");

  if (assignBtn) {
    activeAdminId = assignBtn.dataset.id;
    await loadDepartments();

    assignDeptSelect.innerHTML = departments
      .map(
        (d) =>
          `<option value="${d.department_key}">${d.name}</option>`
      )
      .join("");

    assignAdminName.textContent =
      admins.find((a) => a.id === activeAdminId)?.name || "—";

    assignModal.classList.add("open");
  }

  if (removeBtn) {
    activeAdminId = removeBtn.dataset.id;
    removeAssignModal.classList.add("open");
  }
});

saveAssignmentBtn.addEventListener("click", async () => {
  await authFetch(`${API}/manager/assign-admin`, {
    method: "POST",
    body: JSON.stringify({
      admin_id: activeAdminId,
      department_key: assignDeptSelect.value,
    }),
  });

  assignModal.classList.remove("open");
  showToast("Assignment updated");
  loadAdmins();
});

confirmRemoveAssign.addEventListener("click", async () => {
  await authFetch(`${API}/manager/remove-admin-assignment`, {
    method: "POST",
    body: JSON.stringify({ admin_id: activeAdminId }),
  });

  removeAssignModal.classList.remove("open");
  showToast("Assignment removed");
  loadAdmins();
});

/* ==========================
   INIT
========================== */
document.addEventListener("DOMContentLoaded", () => {
  loadAdmins();
});
