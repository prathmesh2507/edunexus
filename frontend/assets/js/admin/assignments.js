document.addEventListener("DOMContentLoaded", () => {
  const table = document.getElementById("assignmentsTable");
  const form = document.getElementById("assignmentForm");
  const search = document.getElementById("assignmentSearch");
  let courses = [];
  let teachers = [];
  let assignments = [];

  const option = (value, label) => {
    const element = document.createElement("option");
    element.value = value;
    element.textContent = label;
    return element;
  };

  const setSelectOptions = (select, items, placeholder, idKey, labelFn) => {
    select.replaceChildren(option("", placeholder));
    items.forEach((item) => select.append(option(item[idKey], labelFn(item))));
  };

  const render = () => {
    const term = search.value.trim().toLowerCase();
    const filtered = assignments.filter((assignment) => {
      const course = courses.find((item) => item.course_id === assignment.course_id);
      const teacher = teachers.find((item) => item.user_id === assignment.teacher_id);
      return `${course?.name || ""} ${course?.code || ""} ${teacher?.full_name || ""} ${teacher?.email || ""}`
        .toLowerCase().includes(term);
    });

    table.replaceChildren();
    if (!filtered.length) {
      const row = table.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 4;
      cell.className = "empty-row";
      cell.textContent = assignments.length ? "No assignments match your search." : "No teacher assignments yet.";
      return;
    }

    filtered.forEach((assignment) => {
      const course = courses.find((item) => item.course_id === assignment.course_id);
      const teacher = teachers.find((item) => item.user_id === assignment.teacher_id);
      const row = table.insertRow();
      [course ? `${course.name} (${course.code || course.course_id})` : assignment.course_id,
        teacher ? `${teacher.full_name} (${teacher.email})` : assignment.teacher_id,
        course?.year_sem_name || "-"].forEach((value) => {
        row.insertCell().textContent = value;
      });
      const action = row.insertCell();
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn-soft";
      button.textContent = "Remove";
      button.addEventListener("click", () => removeAssignment(assignment));
      action.append(button);
    });
  };

  const loadAssignments = async () => {
    table.innerHTML = '<tr><td class="empty-row" colspan="4">Loading assignments...</td></tr>';
    try {
      const [courseResponse, teacherResponse, assignmentResponse] = await Promise.all([
        authFetch(`${API}/admin/courses`),
        authFetch(`${API}/admin/teachers`),
        authFetch(`${API}/admin/assigned-teachers`),
      ]);
      const [courseData, teacherData, assignmentData] = await Promise.all([
        courseResponse.json(), teacherResponse.json(), assignmentResponse.json(),
      ]);
      if (!courseResponse.ok) throw new Error(courseData.msg || "Could not load courses.");
      if (!teacherResponse.ok) throw new Error(teacherData.msg || "Could not load teachers.");
      if (!assignmentResponse.ok) throw new Error(assignmentData.msg || "Could not load assignments.");
      courses = courseData.courses || [];
      teachers = teacherData.teachers || [];
      assignments = assignmentData.assignments || [];
      setSelectOptions(document.getElementById("courseSelect"), courses, "Select a course", "course_id",
        (course) => `${course.name} (${course.code || course.course_id})`);
      setSelectOptions(document.getElementById("teacherSelect"), teachers.filter((teacher) => teacher.is_active !== false),
        "Select a teacher", "user_id", (teacher) => `${teacher.full_name} (${teacher.email})`);
      render();
    } catch (error) {
      table.innerHTML = '<tr><td class="empty-row module-error" colspan="4">Unable to load assignment data.</td></tr>';
      showToast(error.message || "Unable to load assignment data.", "error");
    }
  };

  const removeAssignment = async (assignment) => {
    if (!window.confirm("Remove this teacher from the course?")) return;
    try {
      const response = await authFetch(`${API}/admin/unassign-teacher`, {
        method: "DELETE",
        body: JSON.stringify({ teacher_id: assignment.teacher_id, course_id: assignment.course_id }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || "Could not remove assignment.");
      showToast(data.msg || "Assignment removed.", "success");
      await loadAssignments();
    } catch (error) {
      showToast(error.message, "error");
    }
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submit = form.querySelector('[type="submit"]');
    submit.disabled = true;
    try {
      const response = await authFetch(`${API}/admin/assign-teacher`, {
        method: "POST",
        body: JSON.stringify({
          course_id: document.getElementById("courseSelect").value,
          teacher_id: document.getElementById("teacherSelect").value,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || "Could not assign teacher.");
      showToast(data.msg || "Teacher assigned.", "success");
      form.reset();
      await loadAssignments();
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      submit.disabled = false;
    }
  });

  search.addEventListener("input", render);
  document.getElementById("refreshAssignments").addEventListener("click", loadAssignments);
  loadAssignments();
});
