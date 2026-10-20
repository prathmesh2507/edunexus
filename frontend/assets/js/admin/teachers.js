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
    this.tbody?.addEventListener("click", async (e) => {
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

      const unassignMainBtn = e.target.closest(".unassign-main-btn");

      if (unassignMainBtn) {
        const teacher_id = unassignMainBtn.dataset.id;

        document.getElementById("unassignTeacherId").value = teacher_id;

        openModal("unassignCourseModal");

        // 🔥 Load assigned courses
        await this.loadAssignedCoursesForUnassign(teacher_id);

        return;
      }

      const editBtn = e.target.closest(".edit-btn");

      if (editBtn) {
        const teacher_id = editBtn.dataset.id;

        document.getElementById("editTeacherId").value = teacher_id;

        try {
          const res = await authFetch(`${API}/admin/teacher/${teacher_id}`);
          const data = await res.json();

          const teacher = data.teacher;

          // 🔥 Prefill form
          document.getElementById("editTeacherName").value =
            teacher.full_name || "";
          document.getElementById("editTeacherEmail").value =
            teacher.email || "";
          document.getElementById("editTeacherMaxLoad").value =
            data.teaching_load?.max || 6;

          openModal("editTeacherModal");
        } catch {
          showToast("Failed to load teacher", "error");
        }

        return;
      }

      const changePassBtn = e.target.closest(".change-pass-btn");

      if (changePassBtn) {
        const teacher_id = changePassBtn.dataset.id;

        document.getElementById("changeTeacherId").value = teacher_id;

        openModal("changePasswordModal");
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

        const max_load = parseInt(
          document.getElementById("teacherMaxLoad").value,
        );

        if (!full_name || !email) {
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
              max_load,
              department_key,
            }),
          });

          const data = await res.json();
          if (!res.ok && !data.account_created) {
            showToast(data.msg || "Failed to create teacher", "error");
            return;
          }
          showToast(
            data.activation_email_sent
              ? "Teacher created; activation email sent."
              : "Teacher created, but activation email delivery failed.",
            data.activation_email_sent ? "success" : "error",
          );
          closeModal("addTeacherModal");

          await this.loadTeachers();
          await this.loadStats();

          // ✅ Use returned teacher_id
          this.expandedId = data.teacher?.teacher_id || null;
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
            body: JSON.stringify({
              teacher_id,
              course_id,
              department_key: localStorage.getItem("department_key"),
            }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Course assigned", "success");
          closeModal("assignCourseModal");

          await this.loadTeachers();
          await this.loadStats();
          // 🔥 FORCE EXPAND REFRESH
          this.expandedId = teacher_id;
          this.render();
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    /* UNASSIGN COURSE */
    document
      .getElementById("unassignCourseForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const teacher_id = document.getElementById("unassignTeacherId").value;
        const course_id = document.getElementById("unassignCourseSelect").value;

        if (!course_id) {
          showToast("Select course", "error");
          return;
        }

        try {
          const res = await authFetch(`${API}/admin/unassign-teacher`, {
            method: "DELETE",
            body: JSON.stringify({ teacher_id, course_id }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Course unassigned", "success");

          closeModal("unassignCourseModal");

          await this.loadTeachers();
          await this.loadStats();

          this.expandedId = teacher_id;
          this.render();
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    document
      .getElementById("editTeacherForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const teacher_id = document.getElementById("editTeacherId").value;
        const full_name = document
          .getElementById("editTeacherName")
          .value.trim();
        const email = document.getElementById("editTeacherEmail").value.trim();
        const max_load = parseInt(
          document.getElementById("editTeacherMaxLoad").value,
        );

        if (!full_name || !email) {
          showToast("Fill all fields", "error");
          return;
        }

        try {
          const res = await authFetch(`${API}/admin/update-teacher`, {
            method: "PUT",
            body: JSON.stringify({
              teacher_id,
              full_name,
              email,
              max_load,
            }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Teacher updated", "success");

          closeModal("editTeacherModal");

          await this.loadTeachers();
          await this.loadStats();

          this.expandedId = teacher_id;
          this.render();
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    document
      .getElementById("changePasswordForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const teacher_id = document.getElementById("changeTeacherId").value;
        const password = document.getElementById("newPassword").value.trim();

        if (!password) {
          showToast("Enter password", "error");
          return;
        }

        try {
          const res = await authFetch(`${API}/admin/change-teacher-password`, {
            method: "PUT",
            body: JSON.stringify({ teacher_id, password }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Password updated", "success");
          closeModal("changePasswordModal");
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    // 👁 PASSWORD TOGGLE
    document.addEventListener("click", (e) => {
      const toggle = e.target.closest(".toggle-pass");

      if (!toggle) return;

      const input = document.getElementById(toggle.dataset.target);
      const icon = toggle.querySelector("i");

      if (!input || !icon) return;

      if (input.type === "password") {
        input.type = "text";
        icon.classList.remove("ph-eye");
        icon.classList.add("ph-eye-slash");
      } else {
        input.type = "password";
        icon.classList.remove("ph-eye-slash");
        icon.classList.add("ph-eye");
      }
    });
  }

  /* ================= LOAD ================= */

  async loadTeachers() {
    try {
      showLoader();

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
    } finally {
      hideLoader();
    }
  }

  async loadCourses() {
    try {
      const select = document.getElementById("courseSelect");
      select.innerHTML = `<option>Loading...</option>`;

      const res = await authFetch(`${API}/admin/courses`);
      const data = await res.json();

      this.courses = data.courses || [];

      if (!this.courses.length) {
        select.innerHTML = `<option disabled>No courses found</option>`;
        return;
      }

      select.innerHTML = this.courses
        .map(
          (c) => `
      <option value="${c.course_id}">
        ${c.name} (${c.year_sem_name || "N/A"})
      </option>
    `,
        )
        .join("");
    } catch {
      select.innerHTML = `<option>Error loading courses</option>`;
    }
  }

  async loadAssignedCoursesForUnassign(teacher_id) {
    const select = document.getElementById("unassignCourseSelect");

    select.innerHTML = `<option>Loading...</option>`;

    try {
      const res = await authFetch(`${API}/admin/teacher/${teacher_id}`);
      const data = await res.json();

      const courses = data.courses || [];

      if (!courses.length) {
        select.innerHTML = `<option disabled>No courses assigned</option>`;
        return;
      }

      select.innerHTML = courses
        .map(
          (c) => `
      <option value="${c.course_id}">
        ${c.name}
      </option>
    `,
        )
        .join("");
    } catch {
      select.innerHTML = `<option>Error loading</option>`;
    }
  }

  async loadStats() {
    try {
      const res = await authFetch(`${API}/admin/teacher-stats`);
      const data = await res.json();

      const total = data.total_teachers || 0;
      const assigned = data.assigned_teachers || 0;
      const unassigned = data.unassigned_teachers || 0;

      this.animateValue(document.getElementById("totalTeachers"), 0, total);
      this.animateValue(
        document.getElementById("assignedTeachers"),
        0,
        assigned,
      );
      this.animateValue(
        document.getElementById("unassignedTeachers"),
        0,
        unassigned,
      );
    } catch (err) {
      console.error("Stats error:", err);
    }
  }

  animateValue(el, start, end, duration = 400) {
    let startTime = null;

    const step = (timestamp) => {
      if (!startTime) startTime = timestamp;

      const progress = Math.min((timestamp - startTime) / duration, 1);
      el.innerText = Math.floor(progress * (end - start) + start);

      if (progress < 1) requestAnimationFrame(step);
    };

    requestAnimationFrame(step);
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
    setTimeout(() => this.updateExpandIcons(), 50);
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
    tr.className = "student-details-row ";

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

      <div class="details-actions">

      <button class="btn-soft edit-btn" data-id="${t.id}">
        Edit Details
      </button>

      <button class="btn-soft edit-btn" data-id="${t.id}">
        Change Password
      </button>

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

      <button class="btn-danger unassign-main-btn" data-id="${t.id}">
        Unassign Course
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
  ${Array(5)
    .fill(
      `
    <tr class="skeleton-row">
      <td colspan="7">
        <div class="skeleton-line"></div>
      </td>
    </tr>
  `,
    )
    .join("")}
`;
  }
  toggleExpand(id) {
    this.expandedId = this.expandedId === id ? null : id;
    this.render();
  }

  updateExpandIcons() {
    document.querySelectorAll(".expand-toggle").forEach((btn) => {
      if (btn.dataset.id === this.expandedId) {
        btn.classList.add("active");
      } else {
        btn.classList.remove("active");
      }
    });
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
