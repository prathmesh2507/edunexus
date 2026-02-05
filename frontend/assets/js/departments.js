// departments.js
const MANAGER_API = `${API}/manager`;
const yearSemLoaded = {}; // deptKey → true/false

let pendingDelete = null;
let editingYear = null;



function normalizeYearSemType(type) {
  if (!type) return null;

  const t = type.toLowerCase();
  if (t.startsWith("sem")) return "sem";
  if (t.startsWith("year")) return "year";

  return null;
}


function openEditDepartment(deptKey) {
  const dept = departments.find(d => d.department_key === deptKey);
  if (!dept) {
    showToast("Department not found", "error");
    return;
  }

  document.getElementById("editDeptKey").value = dept.department_key;
  document.getElementById("editDeptName").value = dept.name || "";
  document.getElementById("editDeptDescription").value = dept.description || "";

  openModal("editDeptModal");
}

document.getElementById("editDeptForm").addEventListener("submit", async (e) => {
  e.preventDefault();

  const deptKey = document.getElementById("editDeptKey").value;
  const name = document.getElementById("editDeptName").value.trim();
  const description = document.getElementById("editDeptDescription").value.trim();

  if (!name) {
    showToast("Department name is required", "warning");
    return;
  }

  try {
    const res = await authFetch(
  `${MANAGER_API}/update-department`,
  {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      department_key: deptKey,
      name,
      description
    })
  }
);


    if (!res.ok) throw new Error();

    closeModal("editDeptModal");
    showToast("Department updated successfully", "success");
    await loadDepartments();

  } catch {
    showToast("Failed to update department", "error");
  }
});

document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-close-modal]");
  if (!btn) return;

  const modalId = btn.dataset.closeModal;
  document.getElementById(modalId)?.classList.remove("open");
});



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

    // ✅ Normalize backend data
    departments = (data.departments || []).map((d) => ({
      ...d,
      department_key: d.department_key || d.key, // ⭐ FIX
      created_at: d.created_at || d.createdAt || null,
    }));

  } catch (err) {
  console.error(err);
  showToast("Failed to load departments", "error");
  departments = [];
}

  // ✅ Init year/sem map AFTER departments are final
  departments.forEach((d) => {
    if (!yearSemMap[d.department_key]) {
      yearSemMap[d.department_key] = yearSemMap[d.department_key] || [];
    }
  });

  updateDeptCount();
  populateDeptSelect();
// 🔥 Load year/sem counts for ALL departments
await Promise.all(
  departments.map(async (d) => {
    await loadYearSemsFromBackend(d.department_key);
    yearSemLoaded[d.department_key] = true;
  })
);

renderDepartmentsTable(); // now counts are correct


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
    <button class="expand-toggle" data-expand="${key}" title="Toggle structure">
      <i class="ph ph-caret-right"></i>
    </button>
  </td>
  <td>
    <div class="dept-key-cell">
      <span>${key}</span>
    </div>
  </td>
  <td>${name}</td>
  <td>${desc}</td>
  <td class="muted ys-count" data-dept="${key}">
    ${ysLabel}
  </td>
  <td>
    <div class="dept-actions">
      <button class="dept-action-btn btn-soft"
        onclick="openEditDepartment('${key}')">
        Edit
      </button>

      <button class="dept-action-btn pill-btn delete-btn"
        data-dept="${key}">
        Delete
      </button>
    </div>
  </td>
`;


    // Expanded row
    const expandTr = document.createElement("tr");
    expandTr.classList.add("expand-row");
    expandTr.dataset.expandRowFor = key;

    const expandTd = document.createElement("td");
    expandTd.colSpan = 7;
    expandTd.innerHTML = `
  <div class="expand-wrapper">
    <div class="expand-inner">
      <div class="expand-header">
        <div class="expand-header-left">
          <span>Academic Structure — ${name}</span>
          <span>Years, Semesters and Terms configured under this department.</span>
        </div>

        <button class="btn-gold"
          data-add-year="${key}">
          + Add Year / Sem
        </button>
      </div>

      <div class="expand-body" id="expandBody-${key}">
      </div>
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
        <td>
          <button class="dept-action-btn btn-soft"
  data-index="${idx}"
  data-dept="${deptKey}"
  data-id="${item.id || ""}">
  Edit
</button>



          <button class="dept-action-btn pill-btn delete-btn" data-delete-year="${deptKey}" data-index="${idx}">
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
  const btnOpen = document.getElementById("btnOpenCreateDept");
  const emptyBtn = document.getElementById("emptyCreateDeptBtn");
  const form = document.getElementById("createDeptForm");

  function openCreateMode() {
    deptModalMode = "create";
    editingDeptKey = null;

    document.getElementById("deptName").value = "";
    document.getElementById("deptDescription").value = "";

    document.querySelector("#createDeptModal h3").innerText = "Create Department";
    document.querySelector("#createDeptModal .submit-btn").innerText = "Create";

    openModal("createDeptModal");
  }

  btnOpen?.addEventListener("click", openCreateMode);
  emptyBtn?.addEventListener("click", openCreateMode);

  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const name = document.getElementById("deptName").value.trim();
    const description = document.getElementById("deptDescription").value.trim();

    if (!name) {
      showToast("Department name is required", "error");
      return;
    }

    // 🔁 SWITCH BASED ON MODE
    if (deptModalMode === "create") {
      await createDepartment(name, description);
    } else if (deptModalMode === "edit") {
      await updateDepartment(editingDeptKey, name, description);
    }
  });
}


async function createDepartment(name, description) {
  try {
    const res = await authFetch(`${MANAGER_API}/create-department`, {
      method: "POST",
      body: JSON.stringify({ name, description })
    });

    const data = await res.json();
    if (!res.ok) {
      showToast(data.msg || "Failed to create department", "error");
      return;
    }

    showToast("Department created successfully");
    closeModal("createDeptModal");
    await loadDepartments();

  } catch (err) {
    console.error(err);
    showToast("Create failed", "error");
  }
}

async function updateDepartment(deptKey, name, description) {
  try {
    const res = await authFetch(`${MANAGER_API}/update-department`, {
      method: "PUT",
      body: JSON.stringify({
        department_key: deptKey,
        name,
        description
      })
    });

    const data = await res.json();
    if (!res.ok) {
      showToast(data.msg || "Failed to update department", "error");
      return;
    }

    showToast("Department updated successfully");
    closeModal("createDeptModal");
    await loadDepartments();

  } catch (err) {
    console.error(err);
    showToast("Update failed", "error");
  }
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

async function setupCreateYear() {
  const form = document.getElementById("createYearForm");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const deptKey = document.getElementById("yearDeptSelect").value;
    const name = document.getElementById("yearName").value;
    const type = document.getElementById("yearType").value;
    const start = document.getElementById("startMonth").value;
    const end = document.getElementById("endMonth").value;

    await authFetch(`${MANAGER_API}/create-year-sem`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        department_key: deptKey,
        name,
        type,
        start_month: start,
        end_month: end
      })
    });

    closeModal("createYearModal");

    // 🔥 reload from backend
    await loadYearSemsFromBackend(deptKey);
    renderYearSemTable(deptKey);
    renderDepartmentsTable();
    updateYearSemCountCell(deptKey);


    showToast("Year/Sem created successfully");
  });
}


// ==========================
// TABLE EVENTS (EXPAND, ADD, DELETE)
// ==========================
function setupTableEvents() {
  const tbody = document.querySelector("#deptTable tbody");
  if (!tbody) return;

  tbody.addEventListener("click", async (e) => {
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
    if (target.dataset.deleteYear) {
  const deptKey = target.dataset.deleteYear;
  const index = Number(target.dataset.index);
  const item = yearSemMap[deptKey][index];

  pendingDelete = { deptKey, item };

  document.getElementById("deleteYearName").textContent = item.name;
  openModal("deleteYearModal");
}

document.getElementById("confirmDeleteYear").addEventListener("click", async () => {
  if (!pendingDelete) return;

  const { deptKey, item } = pendingDelete;

  await authFetch(`${MANAGER_API}/year-sem`, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      id: item.id,
      type: normalizeYearSemType(item.type)
    })
  });

  closeModal("deleteYearModal");
  pendingDelete = null;

  await loadYearSemsFromBackend(deptKey);
  renderYearSemTable(deptKey);
  updateYearSemCountCell(deptKey);

  showToast("Deleted successfully");
});



    // Edit year/sem — future: open modal with pre-fill
    if (target.textContent.trim() === "Edit" && target.dataset.dept) {
  const deptKey = target.dataset.dept;
  const index = Number(target.dataset.index);
  const item = yearSemMap[deptKey][index];

  document.getElementById("editYearDept").value = deptKey;
  document.getElementById("editYearId").value = item.id;
  document.getElementById("editYearType").value = normalizeYearSemType(item.type);
  document.getElementById("editYearName").value = item.name || "";
  document.getElementById("editStartMonth").value = item.start_month || "";
  document.getElementById("editEndMonth").value = item.end_month || "";

  openModal("editYearModal");
}


document.getElementById("editYearForm").addEventListener("submit", async (e) => {
  e.preventDefault();

  const deptKey = editYearDept.value;
  const id = editYearId.value;

  await authFetch(`${MANAGER_API}/year-sem`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      id,
      type: editYearType.value,
      name: editYearName.value,
      start_month: editStartMonth.value,
      end_month: editEndMonth.value
    })
  });

  closeModal("editYearModal");
  await loadYearSemsFromBackend(deptKey);
  renderYearSemTable(deptKey);
  updateYearSemCountCell(deptKey);

  showToast("Updated successfully");
});




    
  });
}



function updateYearSemCountCell(deptKey) {
  const cell = document.querySelector(
    `.ys-count[data-dept="${deptKey}"]`
  );
  if (!cell) return;

  const count = (yearSemMap[deptKey] || []).length;
  cell.textContent = count > 0 ? `${count} item(s)` : "—";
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

function toggleExpand(deptKey) {
  const row = document.querySelector(
    `.expand-row[data-expand-row-for="${deptKey}"]`
  );
  const btn = document.querySelector(
    `.expand-toggle[data-expand="${deptKey}"]`
  );

  if (!row || !btn) return;

  const isOpen = row.classList.contains("active");

  // Close all open rows smoothly
  document.querySelectorAll(".expand-row.active").forEach((r) => {
    r.classList.remove("active");
    setTimeout(() => {
      r.style.display = "none";
    }, 300);
  });

  document.querySelectorAll(".expand-toggle").forEach((b) =>
    b.classList.remove("active")
  );

  if (!isOpen) {
    row.style.display = "table-row";

    // force reflow
    row.offsetHeight;

    row.classList.add("active");
    btn.classList.add("active");
  }
}



// ==========================
// INIT
// ==========================
async function loadYearSemsFromBackend(deptKey) {
  const res = await authFetch(`${MANAGER_API}/years-sems/${deptKey}`);
  const data = await res.json();

  yearSemMap[deptKey] = (data.years || []).map(y => ({
    id: y._id,
    name: y.name,
    type: y.type,
    start_month: y.start_month,
    end_month: y.end_month,
    created_at: y.created_at,
  }));
}

document.addEventListener("DOMContentLoaded", async () => {
  setupModalClose();
  setupCreateDept();
  setupCreateYear();
  setupTableEvents();
  setupSearchAndFilter();
  setupDeptDeleteButtons();

  await loadDepartments();
});