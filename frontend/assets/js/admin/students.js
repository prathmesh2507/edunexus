/* =========================================================
   EduNexus Students System — BACKEND SYNCED VERSION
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
    this.selectAll = document.getElementById("selectAll");
    this.promoteBtn = document.getElementById("promoteBtn");
  }

  bindEvents() {

  this.search?.addEventListener("input", () => this.applyFilters());
  this.semFilter?.addEventListener("change", () => this.applyFilters());
  this.promoteBtn?.addEventListener("click", () => this.promoteSelected());

  const addModal = document.getElementById("addStudentModal");
  const editModal = document.getElementById("editStudentModal");

  /* ================= ADD BUTTON ================= */
  document.getElementById("btnAddStudent")
  ?.addEventListener("click", () => {
    openModal("addStudentModal");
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
      const student = this.students.find(s => s.student_id === id);

      document.getElementById("editStudentId").value = id;
      document.getElementById("editStudentName").value = student.full_name;
      document.getElementById("editStudentEmail").value = student.email;
      document.getElementById("editStudentYear").value = student.semester;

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
          method: "DELETE"
        });

        if (!res.ok) throw new Error();
        showToast("Student deleted", "success");
        await this.loadStudents();
      } catch {
        showToast("Delete failed", "error");
      }

      return;
    }

    /* ===== TOGGLE ===== */
    const toggle = e.target.closest(".status-toggle");
    if (toggle) {
      this.toggleStatus(toggle.dataset.id);
      return;
    }

  });

  /* ================= ADD FORM ================= */
  document.getElementById("addStudentForm")
    ?.addEventListener("submit", async (e) => {

      e.preventDefault();

      const full_name = document.getElementById("studentName").value;
      const email = document.getElementById("studentEmail").value;
      const password = document.getElementById("studentPassword").value;
      const year_sem_name = document.getElementById("studentYear").value;

      try {
        const res = await authFetch(`${API}/admin/create-student`, {
          method: "POST",
          body: JSON.stringify({
            full_name,
            email,
            password,
            year_sem_name
          })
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
  document.getElementById("editStudentForm")
    ?.addEventListener("submit", async (e) => {

      e.preventDefault();

      const id = document.getElementById("editStudentId").value;
      const full_name = document.getElementById("editStudentName").value;
      const email = document.getElementById("editStudentEmail").value;
      const year_sem_name = document.getElementById("editStudentYear").value;

      try {
        const res = await authFetch(`${API}/admin/students/${id}`, {
          method: "PUT",
          body: JSON.stringify({
            full_name,
            email,
            year_sem_name
          })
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

}

  async loadStudents() {
    try {
      const res = await authFetch(`${API}/admin/students`);
      if (!res.ok) throw new Error("Load failed");

      const data = await res.json();
      const list = data.students || [];

      this.students = list.map((s) => ({
        student_id: s.user_id, // 🔥 FIXED
        full_name: s.full_name || "",
        semester: s.year_sem_name || "-", // 🔥 FIXED
        email: s.email || "",
        department_name: s.department_name || "Unknown",
        is_active: s.is_active ?? true,
        created_at: (() => {
          if (!s.created_at) return "-";

          // 🔥 Handle MongoDB $date format
          const rawDate =
            typeof s.created_at === "object" && s.created_at.$date
              ? s.created_at.$date
              : s.created_at;

          const date = new Date(rawDate);

          if (isNaN(date.getTime())) return "-";

          return date.toLocaleDateString("en-IN", {
            day: "2-digit",
            month: "short",
            year: "numeric",
          });
        })(),
      }));

      this.filtered = [...this.students];
      this.render();
    } catch (err) {
      console.error(err);
      this.renderEmpty("Failed to load students");
    }
  }

  applyFilters() {
    const searchVal = (this.search?.value || "").toLowerCase();
    const semVal = this.semFilter?.value || "all";

    this.filtered = this.students.filter((s) => {
      const matchSearch =
        (s.full_name || "").toLowerCase().includes(searchVal) ||
        (s.student_id || "").toLowerCase().includes(searchVal) ||
        (s.email || "").toLowerCase().includes(searchVal);

      const matchSem = semVal === "all" || s.semester == semVal;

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

            <td>
                <span class="student-key-pill">
                    ${student.student_id}
                </span>
            </td>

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

                    <div class="detail-item">
                        <span>Student ID</span>
                        <strong>${student.student_id}</strong>
                    </div>

                    <div class="detail-item">
                        <span>Email</span>
                        <strong>${student.email}</strong>
                    </div>

                    <div class="detail-item">
                        <span>Department Name</span>
                        <strong>${student.department_name}</strong>
                    </div>

                    <div class="detail-item">
                        <span>Semester</span>
                        <strong>${student.semester}</strong>
                    </div>

                    <div class="detail-item">
                        <span>Status</span>
                        <strong class="${student.is_active ? "text-success" : "text-danger"}">
                            ${student.is_active ? "Active" : "Inactive"}
                        </strong>
                    </div>

                    <div class="detail-item">
                        <span>Created</span>
                        <strong>${student.created_at || "-"}</strong>
                    </div>

                </div>

                <div class="details-divider"></div>

                <div class="enrolled-section">
                    <h4>Enrolled Courses</h4>
                    <ul class="courses-list">
                        <li>Data Structures</li>
                        <li>Operating Systems</li>
                        <li>DBMS</li>
                    </ul>
                </div>

                <div class="details-divider"></div>

                <div class="details-actions">
                    <button class="pill-btn edit-btn" data-id="${student.student_id}">
  Edit Student
</button>
                    <button class="pill-btn">Change Password</button>
                    <button class="pill-btn delete-btn" data-id="${student.student_id}">
  Delete Student
</button>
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
        if (btn.dataset.id === this.expandedId) btn.classList.add("active");
        else btn.classList.remove("active");
      });
    }, 0);
  }

  async toggleStatus(id, input) {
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
    } catch (err) {
      console.error(err);
      showToast("Failed to update status", "error");
    }
  }

  async promoteSelected() {
    if (!this.selected.size) return showToast("Select students first", "info");

    try {
      const res = await authFetch(`${API}/admin/promote-students`, {
        method: "POST",
        body: JSON.stringify({ ids: [...this.selected] }),
      });

      if (!res.ok) throw new Error();

      showToast("Students promoted");
      this.selected.clear();
      await this.loadStudents();
    } catch {
      showToast("Promotion failed", "error");
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  window.studentsManager = new StudentsManager();
});
