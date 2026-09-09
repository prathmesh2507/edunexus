/* =====================================================
   EduNexus Courses System — PRO VERSION
===================================================== */

class CoursesManager {
  constructor() {
    const dept = localStorage.getItem("department_key");

    if (!dept) {
      showToast("Session expired. Redirecting...", "error");
      setTimeout(() => (window.location.href = "/admin/index.html"), 1500);
      return;
    }

    this.courses = [];
    this.filtered = [];
    this.expandedId = null;

    this.init();
  }

  async init() {
    this.cacheDOM();
    this.bindEvents();
    await this.loadAcademicPeriods();
    await this.loadCourses();
  }

  async loadAcademicPeriods() {
    const select = document.getElementById("courseYearSem");
    try {
      const response = await authFetch(`${API}/admin/dashboard`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || "Could not load academic periods.");
      const periods = data.stats?.years_sems || [];
      select.replaceChildren(new Option("Select an academic period", ""));
      periods.forEach((period) => {
        select.append(new Option(
          `${period.name} (${period.type === "sem" ? "Semester" : "Year"})`,
          period.name,
        ));
      });
      if (!periods.length) {
        select.replaceChildren(new Option("Create an academic period first", ""));
        document.getElementById("btnAddCourse").disabled = true;
      }
    } catch (error) {
      select.replaceChildren(new Option("Could not load periods", ""));
      document.getElementById("btnAddCourse").disabled = true;
      showToast(error.message || "Could not load academic periods.", "error");
    }
  }

  cacheDOM() {
    this.tbody = document.getElementById("coursesTableBody");
    this.search = document.getElementById("courseSearch");
    this.count = document.getElementById("courseCount");

    this.totalCourses = document.getElementById("totalCourses");
    this.assignedCourses = document.getElementById("assignedCourses");
    this.unassignedCourses = document.getElementById("unassignedCourses");
  }

  bindEvents() {
    // SEARCH
    this.search?.addEventListener("input", () => this.applyFilters());

    // OPEN ADD MODAL
    document.getElementById("btnAddCourse")?.addEventListener("click", () => {
      openModal("addCourseModal");
    });

    const preview = document.getElementById("courseCodePreview");

    document.getElementById("courseName")?.addEventListener("input", () => {
      preview.innerText = "Generated when saved";
    });

    // ADD COURSE
    document
      .getElementById("addCourseForm")
      ?.addEventListener("submit", async (e) => {
        e.preventDefault();

        const course_name = document.getElementById("courseName").value.trim();


        const year_sem_name = document.getElementById("courseYearSem").value;

        if (!course_name || !year_sem_name) {
          showToast("Course name and academic period are required.", "error");
          return;
        }

        try {
          const res = await authFetch(`${API}/admin/create-course`, {
            method: "POST",
            body: JSON.stringify({
              course_name,
              year_sem_name,
            }),
          });

          const data = await res.json();
          if (!res.ok) throw new Error(data.msg);

          showToast("Course created", "success");

          closeModal("addCourseModal");

          await this.loadCourses();
        } catch (err) {
          showToast(err.message || "Failed", "error");
        }
      });

    // VIEW DETAILS
    this.tbody?.addEventListener("click", async (e) => {
      // ✅ EXPAND
      const expandBtn = e.target.closest(".expand-toggle");
      if (expandBtn) {
        this.toggleExpand(expandBtn.dataset.id);
        return;
      }

      // ✅ VIEW
      const viewBtn = e.target.closest(".view-btn");
      if (viewBtn) {
        const id = viewBtn.dataset.id;

        const course = this.courses.find((c) => c.id === id);
        if (!course) return;

        this.renderCourseDetails(course);
        openModal("courseDetailsModal");
        return;
      }
    });
  }

  toggleExpand(id) {
    this.expandedId = this.expandedId === id ? null : id;
    this.render();
  }

  /* ================= LOAD ================= */

  async loadCourses() {
    try {
      showLoader();

      const res = await authFetch(`${API}/admin/courses`);
      const data = await res.json();

      this.courses = (data.courses || []).map((c) => ({
        id: c.course_id,
        name: c.name,
        code: c.code || "—",
        semester: c.year_sem_name || "—",
        teachers: c.teachers_assigned || 0,
      }));

      this.filtered = [...this.courses];

      this.render();
      this.updateStats();
    } catch {
      this.renderEmpty("Failed to load courses");
    } finally {
      hideLoader();
    }
  }

  /* ================= STATS ================= */

  updateStats() {
    const total = this.courses.length;
    const assigned = this.courses.filter((c) => c.teachers > 0).length;
    const unassigned = total - assigned;

    this.totalCourses.innerText = total;
    this.assignedCourses.innerText = assigned;
    this.unassignedCourses.innerText = unassigned;
  }

  /* ================= FILTER ================= */

  applyFilters() {
    const val = this.search.value.toLowerCase();

    this.filtered = this.courses.filter(
      (c) =>
        c.name.toLowerCase().includes(val) ||
        c.id.toLowerCase().includes(val) ||
        c.code.toLowerCase().includes(val),
    );

    this.render();
  }

  /* ================= RENDER ================= */

  render() {
    if (!this.filtered.length) return this.renderEmpty("No courses");

    this.tbody.innerHTML = "";
    this.count.innerText = this.filtered.length;

    this.filtered.forEach((c) => {
      this.tbody.appendChild(this.renderRow(c));

      if (this.expandedId === c.id) {
        this.tbody.appendChild(this.renderExpandedRow(c));
      }
    });

    setTimeout(() => this.updateExpandIcons(), 50);
  }

  renderRow(c) {
    const tr = document.createElement("tr");

    tr.innerHTML = `
      <td>
  <button class="expand-toggle" data-id="${c.id}">
    <i class="ph ph-caret-right"></i>
  </button>
</td>

      <td><span class="course-id-pill">${c.id}</span></td>
      <td>${c.name}</td>
      <td>${c.code}</td>
      <td>${c.teachers}</td>

      <td>
        <button class="btn-soft view-btn" data-id="${c.id}">
          View
        </button>
      </td>
    `;

    return tr;
  }

  renderEmpty(msg) {
    this.tbody.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">${msg}</td>
      </tr>
    `;
  }

  /* ================= DETAILS ================= */

  renderCourseDetails(c) {
    const container = document.getElementById("courseDetailsContent");

    container.innerHTML = `
      <div class="details-grid">

        <div class="detail-item">
          <span>Course ID</span>
          <strong>${c.id}</strong>
        </div>

        <div class="detail-item">
          <span>Name</span>
          <strong>${c.name}</strong>
        </div>

        <div class="detail-item">
          <span>Code</span>
          <strong>${c.code}</strong>
        </div>

        <div class="detail-item">
          <span>Semester</span>
          <strong>${c.semester}</strong>
        </div>

        <div class="detail-item">
          <span>Teachers Assigned</span>
          <strong>${c.teachers}</strong>
        </div>

      </div>
    `;
  }

  renderExpandedRow(c) {
    const tr = document.createElement("tr");
    tr.className = "course-details-row";

    tr.innerHTML = `
      <td colspan="7">
        <div class="course-details-card premium-details">

          <div class="details-header">
            COURSE DETAILS — ${c.name}
          </div>

          <div class="student-details-grid">

            <div class="detail-item">
              <span>ID</span>
              <strong>${c.id}</strong>
            </div>

            <div class="detail-item">
              <span>Code</span>
              <strong>${c.code}</strong>
            </div>

            <div class="detail-item">
              <span>Semester</span>
              <strong>${c.semester}</strong>
            </div>

            <div class="detail-item">
              <span>Teachers Assigned</span>
              <strong>${c.teachers}</strong>
            </div>

          </div>

          <div class="details-divider"></div>

          <div class="details-actions">
            <button class="btn-soft assign-teacher-btn" data-id="${c.id}">
              Assign Teacher
            </button>

            <button class="btn-danger unassign-teacher-btn" data-id="${c.id}">
              Unassign Teacher
            </button>
          </div>

        </div>
      </td>
    `;

    return tr;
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
  new CoursesManager();
  AppLayout.initLayout();
  loadProfile();
  applyPageHeader();
});
