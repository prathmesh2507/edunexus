// departments.js
// NOTE: API comes from auth.js (window.location.origin)
const MANAGER_API = `${API}/manager`;

// ==========================
// PROFILE + COMMON HEADER
// ==========================
async function loadProfile() {
  try {
    const res = await authFetch(`${API}/auth/me`);
    if (!res.ok) throw new Error();

    const user = await res.json();
    const mgrNameEl = document.getElementById("mgrName");
    const profileNameEl = document.getElementById("profileName");
    const avatarEl = document.querySelector(".profile-avatar");

    if (mgrNameEl) {
      mgrNameEl.innerHTML = `${user.full_name} <span style="font-size:0.7rem;">(${user.role})</span>`;
    }
    if (profileNameEl) {
      profileNameEl.innerText = user.full_name;
    }
    if (avatarEl) {
      avatarEl.textContent = user.full_name?.[0]?.toUpperCase() || "M";
    }
  } catch (err) {
    console.warn("Profile load failed, redirecting to login", err);
    clearAuth();
    window.location.href = "/index.html";
  }
}

// ==========================
// TOAST UTILS
// ==========================
function showToast(message, type = "success") {
  const container = document.getElementById("toastContainer");
  if (!container) return;

  const toast = document.createElement("div");
  toast.className = `toast ${
    type === "error" ? "toast-error" : "toast-success"
  }`;

  const icon = document.createElement("div");
  icon.className = "toast-icon";
  icon.textContent = type === "error" ? "⚠️" : "✅";

  const msgDiv = document.createElement("div");
  msgDiv.className = "toast-message";
  msgDiv.textContent = message;

  const close = document.createElement("button");
  close.className = "toast-close";
  close.innerHTML = "&times;";
  close.addEventListener("click", () => {
    toast.remove();
  });

  toast.appendChild(icon);
  toast.appendChild(msgDiv);
  toast.appendChild(close);

  container.appendChild(toast);

  setTimeout(() => {
    toast.remove();
  }, 3500);
}

// ==========================
// DATA STATE
// ==========================
let departments = [];
// Map: department_key -> array of year/sem objects
let yearSemMap = {};
let searchTerm = "";
let currentFilter = "all";

// Some demo data for years/sems (until you create backend GET endpoint)
const demoYearSem = {
  "DEPT-CS-123456": [
    {
      name: "1st Year",
      type: "year",
      start_month: "2024-07",
      end_month: "2025-05",
      created_at: new Date().toISOString(),
    },
    {
      name: "2nd Year",
      type: "year",
      start_month: "2025-07",
      end_month: "2026-05",
      created_at: new Date().toISOString(),
    },
  ],
};

// ==========================
// FETCH DEPARTMENTS
// ==========================
async function loadDepartments() {
  const tbody = document.querySelector("#deptTable tbody");
  const emptyState = document.getElementById("deptEmptyState");
  if (tbody) tbody.innerHTML = "";

  try {
    const res = await authFetch(`${MANAGER_API}/departments`);
    if (!res.ok) throw new Error("Failed to fetch departments");
    const data = await res.json();

    departments = (data.departments || []).map((d) => ({
      ...d,
      created_at: d.created_at || d.createdAt || null,
    }));

    // init yearSemMap using keys so UI knows them
    departments.forEach((d) => {
      if (!yearSemMap[d.department_key]) {
        yearSemMap[d.department_key] = demoYearSem[d.department_key] || [];
      }
    });
  } catch (err) {
    console.warn("Using demo departments due to error:", err);

    // Fallback demo data similar to manager.js style
    departments = [
      {
        department_key: "DEPT-CS-123456",
        name: "Computer Science",
        description: "B.Tech in Computer Science",
        created_at: new Date().toISOString(),
      },
      {
        department_key: "DEPT-ENG-654321",
        name: "English Literature",
        description: "BA in English",
        created_at: new Date().toISOString(),
      },
      {
        department_key: "DEPT-BUS-111222",
        name: "Business Administration",
        description: "BBA Department",
        created_at: new Date().toISOString(),
      },
    ];

    departments.forEach((d) => {
      if (!yearSemMap[d.department_key]) {
        yearSemMap[d.department_key] = demoYearSem[d.department_key] || [];
      }
    });
  }

  updateDeptCount();
  populateDeptSelect();
  renderDepartmentsTable();

  if (emptyState) {
    emptyState.style.display = departments.length === 0 ? "block" : "none";
  }
}

// ==========================
// FILTER + SEARCH LOGIC
// ==========================
function getFilteredDepartments() {
  let result = [...departments];

  // SEARCH
  if (searchTerm.trim() !== "") {
    const term = searchTerm.toLowerCase();
    result = result.filter((d) => {
      const concat = `${d.department_key || ""} ${d.name || ""} ${
        d.description || ""
      }`.toLowerCase();
      return concat.includes(term);
    });
  }

  // FILTER
  if (currentFilter === "with-structure") {
    result = result.filter(
      (d) => (yearSemMap[d.department_key] || []).length > 0
    );
  } else if (currentFilter === "without-structure") {
    result = result.filter(
      (d) => (yearSemMap[d.department_key] || []).length === 0
    );
  } else if (currentFilter === "recent") {
    result.sort((a, b) => {
      const da = a.created_at ? new Date(a.created_at) : new Date(0);
      const db = b.created_at ? new Date(b.created_at) : new Date(0);
      return db - da;
    });
  } else if (currentFilter === "alpha") {
    result.sort((a, b) => (a.name || "").localeCompare(b.name || ""));
  }

  return result;
}

// ==========================
// RENDER TABLE + EXPANSION
// ==========================
function renderDepartmentsTable() {
  const tbody = document.querySelector("#deptTable tbody");
  const emptyState = document.getElementById("deptEmptyState");
  if (!tbody) return;

  const rowsData = getFilteredDepartments();

  tbody.innerHTML = "";

  if (rowsData.length === 0) {
    if (emptyState) emptyState.style.display = "block";
    return;
  } else if (emptyState) {
    emptyState.style.display = "none";
  }

  rowsData.forEach((dept) => {
    const key = dept.department_key || "-";
    const name = dept.name || "-";
    const desc = dept.description || "-";
    const createdLabel = formatDate(dept.created_at);

    const ysCount = (yearSemMap[key] || []).length;
    const ysLabel = ysCount > 0 ? `${ysCount} item(s)` : "—";

    // Main row
    const tr = document.createElement("tr");
    tr.classList.add("fade-in");
    tr.dataset.deptKey = key;

    tr.innerHTML = `
      <td>
        <div class="dept-key-cell">
          <button class="expand-toggle" data-expand="${key}" title="Toggle structure">
            <i class="ph ph-caret-right"></i>
          </button>
          <span>${key}</span>
        </div>
      </td>
      <td>${name}</td>
      <td>${desc}</td>
      <td>${ysLabel}</td>
      <td>${createdLabel}</td>
      <td>
        <div class="dept-actions">
          <button class="pill-btn edit-dept" data-edit-dept="${key}">
            Edit
          </button>
          <button class="pill-btn delete-btn" data-dept="${key}">
            Delete
          </button>
        </div>
      </td>
    `;

    // Expanded row
    const expandTr = document.createElement("tr");
    expandTr.classList.add("expand-row");
    expandTr.dataset.expandRowFor = key;
    expandTr.style.display = "none";

    const expandTd = document.createElement("td");
    expandTd.colSpan = 6;
    expandTd.innerHTML = `
      <div class="expand-inner">
        <div class="expand-header">
          <div class="expand-header-left">
            <span>Academic Structure — ${name}</span>
            <span>Years, Semesters and Terms configured under this department.</span>
          </div>
          <button class="expand-add-btn" data-add-year="${key}">
            <i class="ph ph-plus-circle"></i>
            <span>Add Year / Sem</span>
          </button>
        </div>
        <div class="expand-body" id="expandBody-${key}">
          <!-- year/sem table injected here -->
        </div>
      </div>
    `;
    expandTr.appendChild(expandTd);

    tbody.appendChild(tr);
    tbody.appendChild(expandTr);

    renderYearSemTable(key);
  });
}

function renderYearSemTable(deptKey) {
  const container = document.getElementById(`expandBody-${deptKey}`);
  if (!container) return;

  const items = yearSemMap[deptKey] || [];

  if (items.length === 0) {
    container.innerHTML = `
      <div class="expand-empty">
        No academic structure added yet. Use <strong>Add Year / Sem</strong> to create your first entry.
      </div>
    `;
    return;
  }

  let html = `
    <table class="yearsem-table">
      <thead>
        <tr>
          <th>Name</th>
          <th>Type</th>
          <th>Start</th>
          <th>End</th>
          <th>Created</th>
          <th>Actions</th>
        </tr>
      </thead>
      <tbody>
  `;

  items.forEach((item, idx) => {
    const created = formatDate(item.created_at);
    const typeLabel = (item.type || "").toUpperCase();
    html += `
      <tr data-year-index="${idx}">
        <td>${item.name || "-"}</td>
        <td><span class="yearsem-badge">${typeLabel || "-"}</span></td>
        <td>${formatMonth(item.start_month)}</td>
        <td>${formatMonth(item.end_month)}</td>
        <td>${created}</td>
        <td>
          <button class="pill-btn" data-edit-year="${deptKey}" data-index="${idx}">
            Edit
          </button>
          <button class="pill-btn" data-delete-year="${deptKey}" data-index="${idx}">
            Delete
          </button>
        </td>
      </tr>
    `;
  });

  html += `</tbody></table>`;
  container.innerHTML = html;
}

// ==========================
// HELPERS
// ==========================
function formatDate(value) {
  if (!value) return "—";
  try {
    const d = new Date(value);
    return d.toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return "—";
  }
}

function formatMonth(value) {
  if (!value) return "—";
  try {
    const d = new Date(value + "-01");
    return d.toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
    });
  } catch {
    return "—";
  }
}

// ==========================
// MODAL HELPERS
// ==========================
function openModal(id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.classList.add("open");
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.classList.remove("open");
}

function setupModalClose() {
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-close-modal");
      closeModal(id);
    });
  });

  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) {
        backdrop.classList.remove("open");
      }
    });
  });
}

// ==========================
// CREATE DEPARTMENT
// ==========================
function setupCreateDept() {
  const btnOpen = document.getElementById("btnOpenCreateDept"); // make sure HTML id matches this
  const emptyBtn = document.getElementById("emptyCreateDeptBtn");
  const form = document.getElementById("createDeptForm");

  btnOpen?.addEventListener("click", () => openModal("createDeptModal"));
  emptyBtn?.addEventListener("click", () => openModal("createDeptModal"));

  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const name = document.getElementById("deptName").value.trim();
    const description = document
      .getElementById("deptDescription")
      .value.trim();

    if (!name) {
      showToast("Department name is required.", "error");
      return;
    }

    try {
      const res = await authFetch(`${MANAGER_API}/create-department`, {
        method: "POST",
        body: JSON.stringify({ name, description }),
      });

      const data = await res.json().catch(() => ({}));

      if (!res.ok) {
        showToast(data.msg || "Failed to create department.", "error");
        return;
      }

      const department_key = data.department_key || "DEPT-NEW";
      const newDept = {
        department_key,
        name,
        description,
        created_at: new Date().toISOString(),
      };
      departments.unshift(newDept);
      if (!yearSemMap[department_key]) {
        yearSemMap[department_key] = [];
      }

      document.getElementById("deptName").value = "";
      document.getElementById("deptDescription").value = "";
      updateDeptCount();
      populateDeptSelect();
      renderDepartmentsTable();
      closeModal("createDeptModal");

      showToast("Department created successfully.");
    } catch (err) {
      console.error(err);
      showToast("Error creating department.", "error");
    }
  });
}

// ==========================
// CREATE YEAR / SEM
// ==========================
function populateDeptSelect() {
  const select = document.getElementById("yearDeptSelect");
  if (!select) return;

  const prev = select.value;
  select.innerHTML = "";

  if (departments.length === 0) {
    select.innerHTML = `<option value="">No departments available</option>`;
    return;
  }

  departments.forEach((d) => {
    const opt = document.createElement("option");
    opt.value = d.department_key;
    opt.textContent = `${d.name} (${d.department_key})`;
    select.appendChild(opt);
  });

  if (prev) {
    select.value = prev;
  }
}

function setupCreateYear() {
  const btnOpenHeader = document.getElementById("btnOpenCreateYear");
  const form = document.getElementById("createYearForm");

  btnOpenHeader?.addEventListener("click", () => {
    populateDeptSelect();
    openModal("createYearModal");
  });

  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const deptKey = document.getElementById("yearDeptSelect").value;
    const name = document.getElementById("yearName").value.trim();
    const type = document.getElementById("yearType").value || "year";
    const startMonth = document.getElementById("startMonth").value || null;
    const endMonth = document.getElementById("endMonth").value || null;
    const description = document
      .getElementById("yearDescription")
      .value.trim();

    if (!deptKey || !name) {
      showToast("Department and Year/Sem name are required.", "error");
      return;
    }

    try {
      const res = await authFetch(`${MANAGER_API}/create-year-sem`, {
        method: "POST",
        body: JSON.stringify({
          department_key: deptKey,
          name,
          type,
          start_month: startMonth,
          end_month: endMonth,
          description,
        }),
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showToast(data.msg || "Failed to create year/semester.", "error");
        return;
      }

      const newItem = {
        name,
        type,
        start_month: startMonth,
        end_month: endMonth,
        created_at: new Date().toISOString(),
        description,
      };

      if (!yearSemMap[deptKey]) yearSemMap[deptKey] = [];
      yearSemMap[deptKey].push(newItem);

      // clear
      document.getElementById("yearName").value = "";
      document.getElementById("startMonth").value = "";
      document.getElementById("endMonth").value = "";
      document.getElementById("yearDescription").value = "";

      renderYearSemTable(deptKey);
      renderDepartmentsTable(); // update counts
      closeModal("createYearModal");

      showToast("Year / Semester created successfully.");
    } catch (err) {
      console.error(err);
      showToast("Error creating year / semester.", "error");
    }
  });
}

// ==========================
// TABLE EVENTS (EXPAND, ADD, DELETE)
// ==========================
function setupTableEvents() {
  const tbody = document.querySelector("#deptTable tbody");
  if (!tbody) return;

  tbody.addEventListener("click", (e) => {
    const target = e.target;

    // Expand from caret or View
    const expandKey =
      target.getAttribute("data-expand") ||
      target.closest("[data-expand]")?.getAttribute("data-expand");

    if (expandKey) {
      toggleExpand(expandKey);
      return;
    }

    // Add Year/Sem inside expanded area
    const addYearKey =
      target.getAttribute("data-add-year") ||
      target.closest("[data-add-year]")?.getAttribute("data-add-year");
    if (addYearKey) {
      populateDeptSelect();
      const select = document.getElementById("yearDeptSelect");
      if (select) {
        select.value = addYearKey;
      }
      openModal("createYearModal");
      return;
    }

    // Delete year/sem (front-end only for now)
    const delKey = target.getAttribute("data-delete-year");
    const delIndex = target.getAttribute("data-index");
    if (delKey && delIndex !== null) {
      const arr = yearSemMap[delKey] || [];
      arr.splice(Number(delIndex), 1);
      yearSemMap[delKey] = arr;
      renderYearSemTable(delKey);
      renderDepartmentsTable();
      showToast("Entry removed (front-end only).");
      return;
    }

    // Edit year/sem — future: open modal with pre-fill
    const editKey = target.getAttribute("data-edit-year");
    const editIndex = target.getAttribute("data-index");
    if (editKey && editIndex !== null) {
      showToast("Edit Year/Sem not implemented yet (UI ready).", "error");
      return;
    }

    // Edit department — future: open modal with values
    const editDeptKey = target.getAttribute("data-edit-dept");
    if (editDeptKey) {
      showToast("Edit Department not implemented yet (UI ready).", "error");
      return;
    }
  });
}

function toggleExpand(key) {
  const toggleBtns = document.querySelectorAll(
    `.expand-toggle[data-expand="${key}"]`
  );
  const expandRow = document.querySelector(
    `.expand-row[data-expand-row-for="${key}"]`
  );

  if (!expandRow) return;

  const isOpen = expandRow.style.display === "table-row";
  expandRow.style.display = isOpen ? "none" : "table-row";

  toggleBtns.forEach((btn) => {
    if (isOpen) {
      btn.classList.remove("open");
    } else {
      btn.classList.add("open");
    }
  });
}

// ==========================
// SEARCH + FILTER EVENTS
// ==========================
function setupSearchAndFilter() {
  const searchInput = document.getElementById("deptSearch");
  const filterSelect = document.getElementById("deptFilter");

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      searchTerm = searchInput.value;
      renderDepartmentsTable();
    });
  }

  if (filterSelect) {
    filterSelect.addEventListener("change", () => {
      currentFilter = filterSelect.value;
      renderDepartmentsTable();
    });
  }
}

// ==========================
// COUNTER
// ==========================
function updateDeptCount() {
  const el = document.getElementById("deptCount");
  if (!el) return;
  el.textContent = departments.length.toString();
}

// ==========================
// DEPARTMENT DELETE (API)
// ==========================
function deleteDepartment(departmentKey) {
  if (
    !confirm(
      "Are you sure you want to delete this department? This action cannot be undone."
    )
  ) {
    return;
  }

  authFetch(`${API}/manager/delete-department`, {
    method: "DELETE",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ department_key: departmentKey }),
  })
    .then((res) => res.json())
    .then((data) => {
      showToast(data.msg, "success");
      loadDepartments(); // Refresh table
    })
    .catch((err) => {
      console.error("Delete Error:", err);
      showToast("Failed to delete department", "error");
    });
}

function setupDeptDeleteButtons() {
  document.addEventListener("click", (e) => {
    if (e.target.classList.contains("delete-btn")) {
      const deptKey = e.target.dataset.dept;
      deleteDepartment(deptKey);
    }
  });
}

// ==========================
// INIT
// ==========================
async function initDepartments() {
  if (window.AppLayout && typeof AppLayout.initLayout === "function") {
    AppLayout.initLayout();
  }

  setupModalClose();
  setupCreateDept();
  setupCreateYear();
  setupTableEvents();
  setupSearchAndFilter();
  setupDeptDeleteButtons();

  await loadProfile();
  await loadDepartments();
}

document.addEventListener("DOMContentLoaded", initDepartments);
