/* =========================================================
   EduNexus Enterprise Students System
========================================================= */

class StudentsManager {

    constructor() {

        this.students = [];
        this.filteredStudents = [];
        this.expandedStudentId = null;

        this.init();

    }

    async init() {

        this.bindUI();
        await this.loadStudents();

    }

    bindUI() {

        this.tableBody = document.getElementById("studentsTableBody");
        this.searchInput = document.getElementById("studentSearch");
        this.semFilter = document.getElementById("yearFilter");   // FIXED
        this.countLabel = document.getElementById("studentCount"); // FIXED

        if (this.searchInput)
            this.searchInput.addEventListener("input", () => this.applyFilters());

        if (this.semFilter)
            this.semFilter.addEventListener("change", () => this.applyFilters());

    }

    /* =====================================================
       LOAD STUDENTS (uses GLOBAL authFetch)
    ===================================================== */

    async loadStudents() {

        try {

            const res = await authFetch(`${API}/admin/students`);

            if (!res.ok) throw new Error(await res.text());

            const data = await res.json();

            const list = Array.isArray(data)
                ? data
                : data.students || [];

            this.students = list.map(s => this.normalizeStudent(s));
            this.filteredStudents = [...this.students];

            this.render();

        } catch (err) {

            console.error(err);
            this.students = [];
            this.filteredStudents = [];

            this.render();
            this.toast("Failed to load students", "error");

        }
    }

    normalizeStudent(student) {

        return {

            student_id:
                student.student_id ||
                student.user_id ||
                student.id ||
                "N/A",

            full_name:
                student.full_name ||
                student.name ||
                "Unknown",

            email:
                student.email || "-",

            structure_value:
                student.structure ||
                student.semester ||
                student.year ||
                "-",

            courses_enrolled:
                student.courses ||
                student.courses_enrolled ||
                [],

            is_active:
                student.is_active === true ||
                student.status === "Active",

            created_at:
                student.created_at || "-"
        };
    }

    applyFilters() {

        const search = this.searchInput?.value?.toLowerCase() || "";
        const sem = this.semFilter?.value || "all";

        this.filteredStudents = this.students.filter(s => {

            const matchSearch =
                s.full_name.toLowerCase().includes(search) ||
                s.email.toLowerCase().includes(search) ||
                s.student_id.toLowerCase().includes(search);

            const matchSem =
                sem === "all" ||
                s.structure_value === sem;

            return matchSearch && matchSem;

        });

        this.render();
    }

    render() {

        if (this.countLabel)
            this.countLabel.innerText = this.filteredStudents.length;

        this.tableBody.innerHTML = "";

        if (!this.filteredStudents.length) {

            this.tableBody.innerHTML =
                `<tr>
                    <td colspan="7" class="empty-state">
                        No students found
                    </td>
                </tr>`;

            return;
        }

        this.filteredStudents.forEach(student => {

            this.tableBody.appendChild(this.renderRow(student));

            if (this.expandedStudentId === student.student_id)
                this.tableBody.appendChild(this.renderExpanded(student));

        });

    }

    renderRow(student) {

        const tr = document.createElement("tr");

        tr.innerHTML = `
        <td>
            <button onclick="studentsManager.toggleExpand('${student.student_id}')">
                ▶
            </button>
        </td>

        <td><span class="student-id-pill">${student.student_id}</span></td>
        <td>${student.full_name}</td>
        <td>${student.email}</td>
        <td>${student.structure_value}</td>

        <td>
            <label class="switch">
                <input type="checkbox"
                    ${student.is_active ? "checked" : ""}
                    onchange="studentsManager.toggleStatus('${student.student_id}', this)">
                <span class="slider"></span>
            </label>
        </td>

        <td>
            <button onclick="studentsManager.deleteStudent('${student.student_id}')">
                Delete
            </button>
        </td>
        `;

        return tr;
    }

    renderExpanded(student) {

        const tr = document.createElement("tr");

        const courses =
            student.courses_enrolled.length
                ? student.courses_enrolled.join(", ")
                : "None";

        tr.innerHTML = `
        <td colspan="7">
            <div class="student-expanded-card">

                <h4>STUDENT DETAILS — ${student.full_name}</h4>

                <p><strong>ID:</strong> ${student.student_id}</p>
                <p><strong>Email:</strong> ${student.email}</p>
                <p><strong>Semester:</strong> ${student.structure_value}</p>
                <p><strong>Status:</strong> ${student.is_active ? "Active" : "Inactive"}</p>
                <p><strong>Courses:</strong> ${courses}</p>
                <p><strong>Created:</strong> ${student.created_at}</p>

            </div>
        </td>
        `;

        return tr;
    }

    toggleExpand(id) {

        this.expandedStudentId =
            this.expandedStudentId === id ? null : id;

        this.render();
    }

    async toggleStatus(id, checkbox) {

        const newStatus = checkbox.checked;

        try {

            await authFetch(`${API}/admin/students/${id}/status`, {
                method: "PATCH",
                body: JSON.stringify({ is_active: newStatus })
            });

            this.toast("Status updated");

        } catch {

            checkbox.checked = !newStatus;
            this.toast("Failed", "error");

        }
    }

    async deleteStudent(id) {

        if (!confirm("Delete student?")) return;

        try {

            await authFetch(`${API}/admin/students/${id}`, {
                method: "DELETE"
            });

            this.students =
                this.students.filter(s => s.student_id !== id);

            this.applyFilters();

            this.toast("Deleted");

        } catch {

            this.toast("Delete failed", "error");

        }
    }

    toast(msg, type = "success") {

        if (window.showToast) {
            showToast(msg, type);
            return;
        }

        alert(msg);
    }
}

/* INIT */

document.addEventListener("DOMContentLoaded", () => {
    window.studentsManager = new StudentsManager();
});