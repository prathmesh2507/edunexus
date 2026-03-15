/* =========================================================
   EduNexus Students System — FINAL PRODUCTION VERSION
========================================================= */

class StudentsManager {
  constructor() {
    this.students = [];
    this.filtered = [];
    this.selected = new Set();
    this.expandedId = null;
    this.init();
  }

  async init() {
    this.cacheDOM();
    this.bindEvents();
    await this.loadStudents();
  }

  cacheDOM() {
    this.tbody = document.getElementById("studentsTableBody");
    this.search = document.getElementById("studentSearch");
    this.semFilter = document.getElementById("yearFilter");
    this.count = document.getElementById("studentCount");
    this.promoteBtn = document.getElementById("promoteBtn");
  }

  bindEvents() {
    /* ================= SEARCH & FILTER ================= */
    this.search?.addEventListener("input", () => this.applyFilters());
    this.semFilter?.addEventListener("change", () => this.applyFilters());
    this.promoteBtn?.addEventListener("click", () => this.promoteSelected());

    /* ================= ADD BUTTON ================= */
    document.getElementById("btnAddStudent")?.addEventListener("click", () => {
      document.getElementById("addStudentForm")?.reset();
      openModal("addStudentModal");
    });

    /* ================= PASSWORD TOGGLE ================= */
    const toggleBtn = document.getElementById("togglePassword");
    const passwordInput = document.getElementById("studentPassword");

    toggleBtn?.addEventListener("click", () => {
      const isHidden = passwordInput.type === "password";
      passwordInput.type = isHidden ? "text" : "password";
      toggleBtn.innerHTML = isHidden
        ? '<i class="ph ph-eye-slash"></i>'
        : '<i class="ph ph-eye"></i>';
    });

    /* ================= TABLE EVENTS ================= */
    this.tbody?.addEventListener("click", async (e) => {
      /* ===== EXPAND ===== */
      const expandBtn = e.target.closest(".expand-toggle");
      if (expandBtn) {
        this.toggleExpand(expandBtn.dataset.id);
        return;
      }

      /* ===== EDIT ===== */
      const editBtn = e.target.closest(".edit-btn");
      if (editBtn) {
        const id = editBtn.dataset.id;
        const student = this.students.find((s) => s.student_id === id);

        document.getElementById("editStudentId").value = id;
        document.getElementById("editStudentName").value = student.full_name;
        document.getElementById("editStudentEmail").value = student.email;
        document.getElementById("editStudentYear").value = student.year_sem_id;

        openModal("editStudentModal");
        return;
      }

      /* ===== DELETE ===== */
      const deleteBtn = e.target.closest(".delete-btn");
      if (deleteBtn) {
        const id = deleteBtn.dataset.id;
        if (!confirm("Delete this student?")) return;

        try {
          const res = await authFetch(`${API}/admin/students/${id}`, {
            method: "DELETE",
          });

          if (!res.ok) throw new Error();
          showToast("Student deleted", "success");
          await this.loadStudents();
        } catch {
          showToast("Delete failed", "error");
        }

        return;
      }

      /* ===== CHANGE PASSWORD ===== */
      const passBtn = e.target.closest(".change-password-btn");
      if (passBtn) {
        const id = passBtn.dataset.id;

        document.getElementById("changePasswordStudentId").value = id;

        openModal("changePasswordModal");
        return;
      }

      /* ===== TOGGLE STATUS ===== */
      const toggle = e.target.closest(".status-toggle");
      if (toggle) {
        this.toggleStatus(toggle.dataset.id);
        return;
      }
    });

    /* ===== CHECKBOX SELECTION ===== */

    this.tbody?.addEventListener("change", (e) => {
      const checkbox = e.target.closest(".row-checkbox");
      if (!checkbox) return;

      const id = checkbox.dataset.id;

      if (checkbox.checked) {
        this.selected.add(id);
      } else {
        this.selected.delete(id);
      }
    });

    /* ================= ADD FORM ================= */
    document
      .getElementById("addStudentForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const full_name = document.getElementById("studentName").value.trim();
        const email = document.getElementById("studentEmail").value.trim();
        const year_sem_id = document.getElementById("studentYear").value;
        const passwordInput = document
          .getElementById("studentPassword")
          .value.trim();

        const payload = {
          full_name,
          email,
          year_sem_id,
        };

        if (passwordInput) {
          payload.password = passwordInput;
        }

        try {
          const res = await authFetch(`${API}/admin/create-student`, {
            method: "POST",
            body: JSON.stringify(payload),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Student created", "success");
          closeModal("addStudentModal");
          e.target.reset();
          await this.loadStudents();
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    /* ================= EDIT FORM ================= */
    document
      .getElementById("editStudentForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const id = document.getElementById("editStudentId").value;
        const full_name = document
          .getElementById("editStudentName")
          .value.trim();
        const email = document.getElementById("editStudentEmail").value.trim();
        const year_sem_id = document.getElementById("editStudentYear").value;

        try {
          const res = await authFetch(`${API}/admin/students/${id}`, {
            method: "PUT",
            body: JSON.stringify({
              full_name,
              email,
              year_sem_id,
            }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Student updated", "success");
          closeModal("editStudentModal");
          await this.loadStudents();
        } catch (err) {
          showToast(err.message || "Update failed", "error");
        }
      });

    /* ================= CHANGE PASSWORD ================= */

    document
      .getElementById("changePasswordForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const id = document.getElementById("changePasswordStudentId").value;
        const password = document.getElementById("newStudentPassword").value;

        try {
          const res = await authFetch(`${API}/admin/change-student-password`, {
            method: "PUT",
            body: JSON.stringify({
              student_id: id,
              password: password,
            }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Password updated", "success");
          closeModal("changePasswordModal");
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    /* ================= Tile Click Filter ================= */
    document.addEventListener("click", (e) => {
      document.addEventListener("click", (e) => {
        const tile = e.target.closest(".semester-tile");
        if (!tile) return;

        const id = tile.dataset.id;

        document
          .querySelectorAll(".semester-tile")
          .forEach((t) => t.classList.remove("active"));

        tile.classList.add("active");

        if (id === "all") {
          this.filtered = [...this.students];
        } else {
          this.filtered = this.students.filter((s) => s.year_sem_id === id);
        }

        this.render();
      });
      const tile = e.target.closest(".semester-tile");
      if (!tile) return;

      const id = tile.dataset.id;

      document
        .querySelectorAll(".semester-tile")
        .forEach((t) => t.classList.remove("active"));

      tile.classList.add("active");

      if (id === "all") {
        this.filtered = [...this.students];
      } else {
        this.filtered = this.students.filter((s) => s.year_sem_id === id);
      }

      this.render();
    });
  }

  /* ================= LOAD STUDENTS ================= */
  async loadStudents() {
    try {
      const res = await authFetch(`${API}/admin/students`);
      if (!res.ok) throw new Error("Load failed");

      const data = await res.json();

      const list = data.students || [];
      const yearsSems = data.years_sems || []; // ✅ FIX

      // Populate dropdowns
      this.populateYearDropdowns(yearsSems);

      this.students = list.map((s) => {
        // Find matching year/sem
        const yearSem = yearsSems.find((y) => y._id === s.year_sem_id);

        return {
          student_id: s.user_id,
          full_name: s.full_name || "",
          semester: yearSem ? yearSem.name : "-",
          year_sem_id: s.year_sem_id, // store for edit
          email: s.email || "",
          department_name: s.department_name || "Unknown",
          is_active: s.is_active ?? true,
          created_at: s.created_at
            ? new Date(s.created_at).toLocaleDateString("en-IN", {
                day: "2-digit",
                month: "short",
                year: "numeric",
              })
            : "-",
        };
      });

      this.renderSemesterTiles(yearsSems);
      this.filtered = [...this.students];
      this.render();
    } catch (err) {
      console.error(err);
      this.renderEmpty("Failed to load students");
    }
  }

  // 🔥 ADD THIS METHOD RIGHT HERE
  populateYearDropdowns(yearsSems) {
    const addSelect = document.getElementById("studentYear");
    const editSelect = document.getElementById("editStudentYear");
    const filterSelect = document.getElementById("yearFilter");

    if (!yearsSems.length) return;

    const options = yearsSems
      .map(
        (y) =>
          `<option value="${y._id}">
      ${y.name} (${y.type})
   </option>`,
      )
      .join("");

    if (addSelect) addSelect.innerHTML = options;
    if (editSelect) editSelect.innerHTML = options;

    if (filterSelect) {
      filterSelect.innerHTML = `<option value="all">All</option>` + options;
    }
  }

  applyFilters() {
    const searchVal = (this.search?.value || "").toLowerCase();
    const semVal = this.semFilter?.value || "all";

    this.filtered = this.students.filter((s) => {
      const matchSearch =
        s.full_name.toLowerCase().includes(searchVal) ||
        s.student_id.toLowerCase().includes(searchVal) ||
        s.email.toLowerCase().includes(searchVal);

      const matchSem = semVal === "all" || s.year_sem_id === semVal;

      return matchSearch && matchSem;
    });

    this.render();
  }

  render() {
    if (!this.filtered.length) {
      this.renderEmpty("No students found");
      return;
    }

    this.count && (this.count.innerText = this.filtered.length);
    this.tbody.innerHTML = "";

    this.filtered.forEach((student) => {
      this.tbody.appendChild(this.renderRow(student));

      if (this.expandedId === student.student_id)
        this.tbody.appendChild(this.renderExpanded(student));
    });
  }

  renderEmpty(message) {
    this.tbody.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">${message}</td>
      </tr>`;
    this.count && (this.count.innerText = 0);
  }

  renderRow(student) {
    const tr = document.createElement("tr");

    tr.innerHTML = `
      <td>
        <input type="checkbox"
  class="row-checkbox"
  data-id="${student.student_id}"
  ${this.selected.has(student.student_id) ? "checked" : ""}>
      </td>

      <td>
        <button class="expand-toggle"
          data-id="${student.student_id}">
          <i class="ph ph-caret-right"></i>
        </button>
      </td>

      <td><span class="student-key-pill">${student.student_id}</span></td>
      <td>${student.full_name}</td>
      <td>${student.semester}</td>

      <td>
        <span class="status-badge ${student.is_active ? "active" : "inactive"}">
          ${student.is_active ? "Active" : "Inactive"}
        </span>
      </td>

      <td>
        <label class="toggle-switch">
          <input type="checkbox"
            class="status-toggle"
            data-id="${student.student_id}"
            ${student.is_active ? "checked" : ""}>
          <span class="toggle-slider"></span>
        </label>
      </td>
    `;

    return tr;
  }

  renderSemesterTiles(yearsSems) {
    const container = document.getElementById("semesterTiles");

    if (!container) return;

    const counts = {};

    this.students.forEach((s) => {
      counts[s.year_sem_id] = (counts[s.year_sem_id] || 0) + 1;
    });

    let html = `
  <div class="semester-tile active" data-id="all">
      <h4>All Students</h4>
      <span>${this.students.length}</span>
  </div>
  `;

    yearsSems.forEach((sem) => {
      const count = counts[sem._id] || 0;

      html += `
      <div class="semester-tile" data-id="${sem._id}">
          <h4>${sem.name}</h4>
          <span>${count}</span>
      </div>
      `;
    });

    container.innerHTML = html;
  }

  renderExpanded(student) {
    const tr = document.createElement("tr");
    tr.className = "student-details-row";

    tr.innerHTML = `
      <td colspan="7">
        <div class="student-details-card premium-details">
          <div class="details-header">
            STUDENT DETAILS — ${student.full_name.toUpperCase()}
          </div>
          <div class="details-divider"></div>

          <div class="details-grid">
            <div class="detail-item"><span>ID</span><strong>${student.student_id}</strong></div>
            <div class="detail-item"><span>Email</span><strong>${student.email}</strong></div>
            <div class="detail-item"><span>Department</span><strong>${student.department_name}</strong></div>
            <div class="detail-item"><span>Semester</span><strong>${student.semester}</strong></div>
            <div class="detail-item"><span>Status</span><strong>${student.is_active ? "Active" : "Inactive"}</strong></div>
            <div class="detail-item"><span>Created</span><strong>${student.created_at}</strong></div>
          </div>

          <div class="details-divider"></div>

          <div class="details-actions">
            <button class="pill-btn edit-btn" data-id="${student.student_id}">Edit Student</button>
            <button class="pill-btn change-password-btn" data-id="${student.student_id}">Change Password</button>
            <button class="pill-btn delete-btn" data-id="${student.student_id}">Delete Student</button>
          </div>
        </div>
      </td>
    `;

    return tr;
  }

  toggleExpand(id) {
    if (this.expandedId === id) {
      this.expandedId = null;
    } else {
      this.expandedId = id;
    }

    this.render();

    // Apply arrow rotation AFTER render
    setTimeout(() => {
      document.querySelectorAll(".expand-toggle").forEach((btn) => {
        if (btn.dataset.id === this.expandedId) {
          btn.classList.add("active");
        } else {
          btn.classList.remove("active");
        }
      });
    }, 0);
  }

  async toggleStatus(id) {
    try {
      const res = await authFetch(`${API}/admin/toggle-student`, {
        method: "PUT",
        body: JSON.stringify({ student_id: id }),
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.msg);

      const student = this.students.find((s) => s.student_id === id);
      if (student) student.is_active = data.is_active;

      this.render();
    } catch {
      showToast("Failed to update status", "error");
    }
  }

  async promoteSelected() {
    if (!this.selected.size) {
      showToast("Select students first", "info");
      return;
    }

    try {
      const res = await authFetch(`${API}/admin/promote-students`, {
        method: "POST",
        body: JSON.stringify({
          ids: [...this.selected],
        }),
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.msg);

      showToast(data.msg, "success");

      this.selected.clear();
      await this.loadStudents();
    } catch (err) {
      showToast(err.message || "Promotion failed", "error");
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  window.studentsManager = new StudentsManager();
});
