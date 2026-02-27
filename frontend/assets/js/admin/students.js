// students.js

let students = [];

/* =========================
   INIT
========================= */

function initStudentsPage() {
  loadStudents();
  initEvents();   // ✅ correct function
}


/* =========================
   LOAD STUDENTS
========================= */

async function loadStudents() {

    try {

        const res = await authFetch(`${API}/admin/students`);

        if (!res.ok)
            throw new Error("Failed to fetch students");

        const data = await res.json();

        students = data.students || [];

        renderStudents(students);

        document.getElementById("studentCount").innerText = students.length;

    }
    catch (err) {

        console.error(err);

        showToast("Failed to load students", "error");
    }
}


/* =========================
   RENDER TABLE
========================= */

function renderStudents(list) {

    const tbody = document.getElementById("studentsTableBody");

    if (!tbody) return;

    if (list.length === 0) {

        tbody.innerHTML = `
            <tr>
                <td colspan="7" class="empty-state">
                    No students found
                </td>
            </tr>
        `;

        return;
    }

    tbody.innerHTML = list.map(s => `

        <tr>

            <td>
                <input type="checkbox" value="${s.user_id}">
            </td>

            <td>${s.user_id}</td>

            <td>${s.full_name}</td>

            <td>${s.email}</td>

            <td>${s.year_sem_name}</td>

            <td>
                <span class="${s.is_active ? "status-active" : "status-inactive"}">
                    ${s.is_active ? "Active" : "Inactive"}
                </span>
            </td>

            <td>

                <button onclick="editStudent('${s.user_id}')"
                    class="btn-soft">Edit</button>

                <button onclick="toggleStudent('${s.user_id}')"
                    class="btn-soft">
                    ${s.is_active ? "Deactivate" : "Activate"}
                </button>

            </td>

        </tr>

    `).join("");
}


/* =========================
   CREATE STUDENT
========================= */

document.getElementById("addStudentForm")
?.addEventListener("submit", async (e) => {

    e.preventDefault();

    try {

        const full_name =
            document.getElementById("studentName").value;

        const email =
            document.getElementById("studentEmail").value;

        const year =
            document.getElementById("studentYear").value;

        const res = await authFetch(`${API}/admin/create-student`, {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({

                full_name,
                email,
                year_sem_name: year
            })
        });

        const data = await res.json();

        if (!res.ok)
            throw new Error(data.msg);

        showToast("Student created");

        closeModal("addStudentModal");

        loadStudents();

    }
    catch (err) {

        showToast(err.message, "error");
    }
});


/* =========================
   TOGGLE ACTIVE
========================= */

async function toggleStudent(id) {

    try {

        await authFetch(`${API}/admin/toggle-student`, {

            method: "PUT",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({
                student_id: id
            })
        });

        showToast("Student updated");

        loadStudents();
    }
    catch {

        showToast("Failed", "error");
    }
}


/* =========================
   EVENTS
========================= */

function initEvents() {

  const btn = document.getElementById("btnAddStudent");

  if (!btn) {
    console.warn("Add Student button not found");
    return;
  }

  // remove old listeners (safety)
  btn.replaceWith(btn.cloneNode(true));

  const newBtn = document.getElementById("btnAddStudent");

  newBtn.addEventListener("click", () => {

    console.log("Add Student clicked"); // debug

    openModal("addStudentModal");

  });

}