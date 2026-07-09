async function loadCourses() {
  const grid = document.getElementById("coursesGrid");
  showLoader();
  try {
    const response = await authFetch(`${API}/student/my-courses`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || data.msg || "Failed to load courses.");
    renderCourses(data.courses || data);
  } catch (error) {
    grid.textContent = error.message || "Failed to load courses.";
    showToast(error.message || "Failed to load courses.", "error");
  } finally {
    hideLoader();
  }
}

function renderCourses(courses) {
  const grid = document.getElementById("coursesGrid");
  grid.replaceChildren();
  if (!courses.length) {
    const empty = document.createElement("p");
    empty.className = "card";
    empty.textContent = "No courses are currently enrolled for your academic period.";
    grid.append(empty);
    return;
  }

  courses.forEach((course) => {
    const card = document.createElement("article");
    card.className = "card course-card";
    const title = document.createElement("h3");
    title.className = "course-title";
    title.textContent = course.course_name || course.name || "Course";
    const code = document.createElement("p");
    code.className = "course-code";
    code.textContent = course.course_code || course.code || "";
    const teacher = document.createElement("p");
    teacher.textContent = `Teacher: ${course.teacher_name || "Not assigned"}`;
    const period = document.createElement("p");
    period.textContent = `Academic period: ${course.year_sem_name || "Not specified"}`;
    const attendance = document.createElement("p");
    attendance.textContent = `Attendance: ${course.attendance_percentage ?? 0}%`;

    const actions = document.createElement("div");
    actions.className = "course-actions";
    [["Materials", "materials"], ["Marks", "marks"]].forEach(([label, action]) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn btn-sm btn-primary";
      button.dataset.courseId = course.course_id;
      button.dataset.action = action;
      button.textContent = label;
      actions.append(button);
    });
    card.append(title, code, teacher, period, attendance, actions);
    grid.append(card);
  });
}

function openDataModal(title, rows) {
  document.querySelector(".modal-backdrop.student-data-modal")?.remove();
  const backdrop = document.createElement("div");
  backdrop.className = "modal-backdrop open student-data-modal";
  const dialog = document.createElement("section");
  dialog.className = "modal";
  const header = document.createElement("div");
  header.className = "modal-header";
  const heading = document.createElement("h2");
  heading.textContent = title;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "modal-close";
  close.textContent = "Close";
  close.addEventListener("click", () => backdrop.remove());
  header.append(heading, close);
  const content = document.createElement("div");
  content.className = "modal-body";
  if (!rows.length) {
    content.textContent = "No records available.";
  } else {
    const list = document.createElement("div");
    list.className = "table-scroll";
    rows.forEach((record) => {
      const row = document.createElement("p");
      row.textContent = record.join(" | ");
      list.append(row);
    });
    content.append(list);
  }
  dialog.append(header, content);
  backdrop.append(dialog);
  backdrop.addEventListener("click", (event) => {
    if (event.target === backdrop) backdrop.remove();
  });
  document.body.append(backdrop);
}

async function viewMaterials(courseId) {
  showLoader();
  try {
    const response = await authFetch(`${API}/student/course-materials/${encodeURIComponent(courseId)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Failed to load materials.");
    openResourcesModal(data.resources || []);
  } catch (error) {
    showToast(error.message || "Failed to load materials.", "error");
  } finally {
    hideLoader();
  }
}

function openResourcesModal(resources) {
  document.querySelector(".modal-backdrop.student-data-modal")?.remove();
  const backdrop = document.createElement("div");
  backdrop.className = "modal-backdrop open student-data-modal";
  const dialog = document.createElement("section");
  dialog.className = "modal";
  const header = document.createElement("div");
  header.className = "modal-header";
  const heading = document.createElement("h2");
  heading.textContent = "Course materials";
  const close = document.createElement("button");
  close.type = "button";
  close.className = "modal-close";
  close.textContent = "Close";
  close.addEventListener("click", () => backdrop.remove());
  header.append(heading, close);
  const content = document.createElement("div");
  content.className = "modal-body";
  if (!resources.length) {
    content.textContent = "No materials are available for this course.";
  }
  resources.forEach((resource) => {
    const row = document.createElement("div");
    row.className = "course-material-row";
    const details = document.createElement("span");
    details.textContent = `${resource.original_filename || resource.title || "Resource"} - ${resource.description || resource.resource_type || resource.category || "File"}`;
    const download = document.createElement("button");
    download.type = "button";
    download.className = "btn btn-sm btn-primary";
    download.textContent = "Download";
    download.addEventListener("click", () => downloadMaterial(resource.file_id));
    row.append(details, download);
    content.append(row);
  });
  dialog.append(header, content);
  backdrop.append(dialog);
  backdrop.addEventListener("click", (event) => {
    if (event.target === backdrop) backdrop.remove();
  });
  document.body.append(backdrop);
}

async function downloadMaterial(fileId) {
  showLoader();
  try {
    const response = await authFetch(`${API}/student/download-material/${encodeURIComponent(fileId)}`);
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || "Failed to download material.");
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = "course-resource";
    link.click();
    URL.revokeObjectURL(url);
  } catch (error) {
    showToast(error.message || "Failed to download material.", "error");
  } finally {
    hideLoader();
  }
}

async function viewMarks(courseId) {
  showLoader();
  try {
    const response = await authFetch(`${API}/student/course-marks/${encodeURIComponent(courseId)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Failed to load marks.");
    const rows = (data.marks || []).map((mark) => [
      mark.assessment || mark.assessment_type || "Assessment",
      `${mark.marks_obtained ?? mark.obtained_marks ?? 0} / ${mark.total_marks ?? 0}`,
      `${mark.percentage ?? 0}%`,
    ]);
    openDataModal("Course marks", rows);
  } catch (error) {
    showToast(error.message || "Failed to load marks.", "error");
  } finally {
    hideLoader();
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-course-id][data-action]");
  if (!button) return;
  if (button.dataset.action === "materials") viewMaterials(button.dataset.courseId);
  if (button.dataset.action === "marks") viewMarks(button.dataset.courseId);
});

document.addEventListener("DOMContentLoaded", loadCourses);
