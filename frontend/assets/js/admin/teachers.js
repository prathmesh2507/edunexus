/* =====================================================
   EduNexus Teachers System — FINAL PRODUCTION VERSION
===================================================== */

class TeachersManager {
  constructor() {
    // ✅ ADD THIS BLOCK HERE (FIRST THING)
    const dept = localStorage.getItem("department_key");

    if (!dept) {
      showToast("Session expired. Redirecting...", "error");
      setTimeout(() => (window.location.href = "/admin/index.html"), 1500);
      return;
    }
    this.teachers = [];
    this.filtered = [];
    this.expandedId = null;
    this.courses = [];
    this.init();
  }

  async init() {
    this.cacheDOM();
    this.bindEvents();
    await this.loadTeachers();
    await this.loadCourses();
    await this.loadStats();
  }

  cacheDOM() {
    this.tbody = document.getElementById("teachersTableBody");
    this.search = document.getElementById("teacherSearch");
    this.count = document.getElementById("teacherCount");
  }

  bindEvents() {
    this.search?.addEventListener("input", () => this.applyFilters());

    document.getElementById("btnAddTeacher")?.addEventListener("click", () => {
      openModal("addTeacherModal");
    });

    // CLICK EVENTS
    this.tbody?.addEventListener("click", (e) => {
      const expandBtn = e.target.closest(".expand-toggle");
      if (expandBtn) {
        this.toggleExpand(expandBtn.dataset.id);
        return;
      }

      const assignBtn = e.target.closest(".assign-btn");

      if (assignBtn) {
        const teacherId = assignBtn.dataset.id;

        // 🔥 SET FIRST
        document.getElementById("assignTeacherId").value = teacherId;

        // 🔥 OPEN MODAL FIRST
        openModal("assignCourseModal");

        // 🔥 THEN LOAD COURSES (AFTER SMALL DELAY)
        setTimeout(() => {
          this.loadCourses();
        }, 50);

        return;
      }
    });

    // ✅ SEPARATE CHANGE LISTENER
    this.tbody?.addEventListener("change", async (e) => {
      if (!e.target.classList.contains("status-toggle")) return;

      const toggle = e.target;
      const teacher_id = toggle.dataset.id;

      // 🔥 1. SAVE OLD STATE
      const previousState = !toggle.checked; // because already toggled in UI

      const row = toggle.closest("tr");
      const badge = row.querySelector(".status-badge");

      // 🔥 2. OPTIMISTIC UI UPDATE (instant)
      updateStatusUI(toggle.checked, badge);

      try {
        const res = await authFetch(`${API}/admin/toggle-teacher`, {
          method: "PUT",
          body: JSON.stringify({ teacher_id }),
        });

        const data = await res.json();

        if (!res.ok) throw new Error();

        // 🔥 3. SYNC WITH SERVER RESPONSE (final truth)
        updateStatusUI(data.is_active, badge);
        toggle.checked = data.is_active;
      } catch (err) {
        // ❌ 4. ROLLBACK IF FAILED
        toggle.checked = previousState;
        updateStatusUI(previousState, badge);

        showToast("Failed to update status", "error");
      }
    });

    function updateStatusUI(isActive, badge) {
      if (!badge) return;

      badge.textContent = isActive ? "Active" : "Inactive";
      badge.className = "status-badge " + (isActive ? "active" : "inactive");
    }

    /* CREATE TEACHER */
    document
      .getElementById("addTeacherForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const full_name = document.getElementById("teacherName").value.trim();
        const email = document.getElementById("teacherEmail").value.trim();

        const password = document
          .getElementById("teacherPassword")
          .value.trim();
        const max_load = parseInt(
          document.getElementById("teacherMaxLoad").value,
        );

        if (!full_name || !email || !password) {
          showToast("Fill all fields", "error");
          return;
        }

        const department_key = localStorage.getItem("department_key");
        try {
          const res = await authFetch(`${API}/admin/create-teacher`, {
            method: "POST",
            body: JSON.stringify({
              full_name,
              email,
              password,
              max_load,
              department_key,
            }),
          });

          if (!res.ok) {
            const data = await res.json();
            showToast(data.msg || "Failed to create teacher", "error");
            return;
          }

          showToast("Teacher created", "success");
          closeModal("addTeacherModal");
          await this.loadTeachers();
          // 🔥 FORCE EXPAND REFRESH
          this.expandedId = teacher_id;
          this.render();
        } catch (err) {
          showToast(err.message || "Failed to create teacher", "error");
        }
      });

    /* ASSIGN COURSE */
    document
      .getElementById("assignCourseForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const teacher_id = document.getElementById("assignTeacherId").value;
        const course_id = document.getElementById("courseSelect").value;

        if (!course_id) {
          showToast("Select course", "error");
          return;
        }

        try {
          const res = await authFetch(`${API}/admin/assign-teacher`, {
            method: "POST",
            body: JSON.stringify({ teacher_id, course_id }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Course assigned", "success");
          closeModal("assignCourseModal");

          await this.loadTeachers();
          // 🔥 FORCE EXPAND REFRESH
          this.expandedId = teacher_id;
          this.render();
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    // 👁 PASSWORD TOGGLE
    document.getElementById("togglePassword")?.addEventListener("click", () => {
      const input = document.getElementById("teacherPassword");
      const icon = document.getElementById("togglePassword");

      if (input.type === "password") {
        input.type = "text";
        icon.classList.add("active");
      } else {
        input.type = "password";
        icon.classList.remove("active");
      }
    });
  }

  /* ================= LOAD ================= */

  async loadTeachers() {
    try {
      const dept = localStorage.getItem("department_key");
      if (!dept) return;
      const res = await authFetch(`${API}/admin/teachers`);
      const data = await res.json();

      this.teachers = (data.teachers || []).map((t) => ({
        id: t.user_id,
        name: t.full_name,
        email: t.email,
        courses: t.courses_assigned || 0,
        is_active: t.is_active,
        department: t.department_name || "—",
      }));

      this.filtered = [...this.teachers];
      this.render();
    } catch {
      this.renderEmpty("Failed to load teachers");
    }
  }

  async loadCourses() {
    try {
      const res = await authFetch(`${API}/admin/courses`);
      const data = await res.json();

      this.courses = data.courses || [];

      const select = document.getElementById("courseSelect");

      const teacherId = document.getElementById("assignTeacherId")?.value;

      // 🔥 ADD THIS SAFETY
      if (!teacherId) {
        console.warn("Teacher ID missing");
        return;
      }
      
      // 🔥 GET ASSIGNED COURSES FOR THIS TEACHER
      const assignedRes = await authFetch(`${API}/admin/teacher/${teacherId}`);
      const assignedData = await assignedRes.json();

      const assignedIds = (assignedData.courses || []).map((c) => c.course_id);

      

      // 🔥 FILTER ONLY UNASSIGNED COURSES
      const available = this.courses.filter(
        (c) => !assignedIds.includes(c.course_id),
      );

      if (!available.length) {
        select.innerHTML = `<option>No courses available</option>`;
        return;
      }

      select.innerHTML = available
        .map(
          (c) => `
      <option value="${c.course_id}">
        ${c.name} (${c.year_sem_name || "N/A"})
      </option>
    `,
        )
        .join("");
    } catch {}
  }

  async loadStats() {
    try {
      const res = await authFetch(`${API}/admin/teacher-stats`);
      const data = await res.json();

      document.getElementById("totalTeachers").innerText =
        data.total_teachers || 0;
      document.getElementById("assignedTeachers").innerText =
        data.assigned_teachers || 0;
      document.getElementById("unassignedTeachers").innerText = Math.max(
        0,
        data.unassigned_teachers || 0,
      );
    } catch {}
  }

  /* ================= FILTER ================= */

  applyFilters() {
    const val = this.search.value.toLowerCase();

    this.filtered = this.teachers.filter(
      (t) =>
        t.name.toLowerCase().includes(val) || t.id.toLowerCase().includes(val),
    );

    this.render();
  }

  /* ================= RENDER ================= */

  render() {
    if (!this.filtered.length) return this.renderEmpty("No teachers");

    this.tbody.innerHTML = "";
    this.count.innerText = this.filtered.length;

    this.filtered.forEach((t) => {
      this.tbody.appendChild(this.renderRow(t));

      if (this.expandedId === t.id) {
        this.loadExpandedRow(t);
      }
    });
  }

  renderRow(t) {
    const tr = document.createElement("tr");

    tr.innerHTML = `
      <td>
        <button class="expand-toggle" data-id="${t.id}">
          <i class="ph ph-caret-right"></i>
        </button>
      </td>

      <td><span class="teacher-id-pill">${t.id}</span></td>
      <td>${t.name}</td>
      <td>${t.department}</td>
      <td>${t.courses}</td>

      <td>
        <span class="status-badge ${t.is_active ? "active" : "inactive"}">
          ${t.is_active ? "Active" : "Inactive"}
        </span>
      </td>

      <td>
  <label class="toggle-switch">
    <input type="checkbox" ${t.is_active ? "checked" : ""} data-id="${t.id}" class="status-toggle">
    <span class="toggle-slider"></span>
  </label>
</td>
    `;

    return tr;
  }

  /* ================= EXPAND ================= */

  async loadExpandedRow(t) {
    const tr = document.createElement("tr");
    tr.className = "student-details-row active";

    tr.innerHTML = `<td colspan="7">Loading...</td>`;
    this.tbody.appendChild(tr);

    try {
      const res = await authFetch(`${API}/admin/teacher/${t.id}`);
      const data = await res.json();

      const teacher = data.teacher;
      const courses = data.courses || [];
      const load = data.teaching_load;

      const percent = (load.courses / load.max) * 100;

      let loadClass = "";
      if (percent > 80) loadClass = "danger";
      else if (percent > 50) loadClass = "warning";

      tr.innerHTML = `
<td colspan="7">
  <div class="student-details-card premium-details">

    <!-- HEADER -->
    <div class="details-header">
      TEACHER DETAILS — ${teacher.full_name || teacher.user_id}
    </div>

    <div class="details-divider"></div>

    <!-- GRID -->
    <div class="details-grid">

      <div class="detail-item">
        <span>ID</span>
        <strong>${teacher.user_id}</strong>
      </div>

      <div class="detail-item">
        <span>Email</span>
        <strong>${teacher.email}</strong>
      </div>

      <div class="detail-item">
        <span>Department</span>
        <strong>${teacher.department_name || "—"}</strong>
      </div>

      <div class="detail-item">
        <span>Status</span>
        <strong>${teacher.is_active ? "Active" : "Inactive"}</strong>
      </div>

      <div class="detail-item">
        <span>Courses Assigned</span>
        <strong>${load.courses}</strong>
      </div>

      <div class="detail-item">
        <span>Max Load</span>
        <strong>${load.max}</strong>
      </div>

    </div>

    <div class="details-divider"></div>

    <!-- COURSES -->
    <div class="enrolled-section">
      <h4>Assigned Courses</h4>
      <div class="course-list">
        ${
          courses.length
            ? courses
                .map((c) => `<span class="course-pill">${c.name}</span>`)
                .join("")
            : "<span class='empty'>No courses assigned</span>"
        }
      </div>
    </div>

    <!-- LOAD -->
    <div class="load-bar-container">
      <div class="load-label">
        Teaching Load: ${load.courses} / ${load.max}
      </div>

      <div class="load-bar">
        <div class="load-fill ${loadClass}" style="width:${percent}%"></div>
      </div>
    </div>

    <!-- ACTIONS -->
    <div class="details-actions">
      <button class="btn-soft assign-btn" data-id="${t.id}">
        Assign Course
      </button>

      <button class="pill-btn">
        Edit Details
      </button>

    </div>

  </div>
</td>
`;
    } catch {
      tr.innerHTML = `<td colspan="7">Failed to load</td>`;
    }
  }

  renderEmpty(msg) {
    this.tbody.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">${msg}</td>
      </tr>`;
    this.count.innerText = 0;
  }

  toggleExpand(id) {
    this.expandedId = this.expandedId === id ? null : id;
    this.render();

    // rotate arrow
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
}

/* INIT */
document.addEventListener("DOMContentLoaded", () => {
  loadAdminLayout();
  new TeachersManager();
});

document.addEventListener("DOMContentLoaded", () => {
  AppLayout.initLayout();
  loadProfile(); // 🔥 THIS LINE FIXES NAME
  applyPageHeader();
});
