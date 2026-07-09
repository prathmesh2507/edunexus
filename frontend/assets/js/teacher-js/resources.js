let allResources = [];
let selectedFile = null;

async function loadCourses() {
  try {
    const res = await authFetch(`${API}/teacher/my-courses`);

    if (!res.ok) throw new Error();

    const courses = await res.json();

    const select = document.getElementById("courseSelect");
    select.innerHTML = '<option value="">Select Course</option>' +
      courses.map(c => `<option value="${c.course_id}">${c.course_name} (${c.course_code})</option>`).join('');
  } catch (err) {
    showToast("Failed to load courses", "error");
  }
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

// File upload drag & drop
const fileUploadArea = document.getElementById("fileUploadArea");
const fileInput = document.getElementById("fileInput");

fileUploadArea.addEventListener("click", () => {
  fileInput.click();
});

fileUploadArea.addEventListener("dragover", (e) => {
  e.preventDefault();
  fileUploadArea.style.borderColor = "var(--gold)";
  fileUploadArea.style.backgroundColor = "rgba(216, 184, 119, 0.05)";
});

fileUploadArea.addEventListener("dragleave", () => {
  fileUploadArea.style.borderColor = "var(--border)";
  fileUploadArea.style.backgroundColor = "transparent";
});

fileUploadArea.addEventListener("drop", (e) => {
  e.preventDefault();
  fileUploadArea.style.borderColor = "var(--border)";
  fileUploadArea.style.backgroundColor = "transparent";

  const files = e.dataTransfer.files;
  if (files.length > 0) {
    handleFileSelect(files[0]);
  }
});

fileInput.addEventListener("change", (e) => {
  if (e.target.files.length > 0) {
    handleFileSelect(e.target.files[0]);
  }
});

function handleFileSelect(file) {
  selectedFile = file;
  document.getElementById("fileName").textContent = `Selected: ${file.name} (${formatFileSize(file.size)})`;
}

function formatFileSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

// Resource type change handler
document.getElementById("resourceType").addEventListener("change", (e) => {
  if (e.target.value === "video") {
    document.getElementById("fileUploadGroup").style.display = "none";
    document.getElementById("videoLinkGroup").style.display = "block";
    selectedFile = null;
  } else {
    document.getElementById("fileUploadGroup").style.display = "block";
    document.getElementById("videoLinkGroup").style.display = "none";
  }
});

async function uploadResource(e) {
  e.preventDefault();

  const courseId = document.getElementById("courseSelect").value;
  const title = document.getElementById("resourceTitle").value;
  const description = document.getElementById("resourceDescription").value;
  const type = document.getElementById("resourceType").value;

  if (!courseId || !title) {
    showToast("Please fill all required fields", "error");
    return;
  }

  if (type === "video") {
    const videoUrl = document.getElementById("videoUrl").value;
    if (!videoUrl) {
      showToast("Please enter video URL", "error");
      return;
    }

    await uploadVideoLink(courseId, title, description, videoUrl);
  } else {
    if (!selectedFile) {
      showToast("Please select a file", "error");
      return;
    }

    await uploadFile(courseId, title, description, type);
  }
}

async function uploadFile(courseId, title, description, type) {
  try {
    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("course_id", courseId);
    formData.append("title", title);
    formData.append("description", description);
    formData.append("resource_type", type);

    const progressBar = document.getElementById("uploadProgress");
    const progressFill = document.getElementById("progressFill");
    const progressText = document.getElementById("progressText");

    progressBar.style.display = "block";

    progressText.textContent = "Uploading...";
    const res = await authFetch(`${API}/teacher/upload-resource`, {
      method: "POST",
      body: formData
    });
    progressBar.style.display = "none";
    if (!res.ok) {
      const error = await res.json().catch(() => ({}));
      throw new Error(error.message || "Upload failed");
    }

    showToast("Resource uploaded successfully", "success");
    document.getElementById("uploadForm").reset();
    document.getElementById("fileName").textContent = "";
    selectedFile = null;
    await loadResources();

  } catch (err) {
    document.getElementById("uploadProgress").style.display = "none";
    showToast(err.message || "Failed to upload resource", "error");
  }
}

async function uploadVideoLink(courseId, title, description, videoUrl) {
  try {
    showLoader();

    const res = await authFetch(`${API}/teacher/upload-resource`, {
      method: "POST",
      body: JSON.stringify({
        course_id: courseId,
        title: title,
        description: description,
        type: "video",
        video_url: videoUrl
      })
    });

    if (!res.ok) throw new Error();

    showToast("Video link added successfully", "success");
    document.getElementById("uploadForm").reset();
    loadResources();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to add video link", "error");
  }
}

async function loadResources() {
  try {
    const res = await authFetch(`${API}/teacher/resources`);

    if (!res.ok) throw new Error();

    const payload = await res.json();
    allResources = payload.data?.resources || [];

    renderResources(allResources);
  } catch (err) {
    const table = document.getElementById("resourcesTable");
    table.innerHTML = `
      <tr>
        <td colspan="5" style="text-align: center; color: var(--text-muted);">
          No resources uploaded yet
        </td>
      </tr>
    `;
  }
}

function renderResources(resources) {
  const table = document.getElementById("resourcesTable");

  if (!resources || resources.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="5" style="text-align: center; color: var(--text-muted);">
          No resources uploaded yet
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = resources.map(r => `
    <tr>
      <td>
        <div style="display: flex; align-items: center; gap: 0.5rem;">
          <i class="ph ph-${getResourceIcon(r.type)}" style="color: var(--gold);"></i>
          <strong>${escapeHtml(r.title)}</strong>
        </div>
        ${r.description ? `<div style="font-size: 0.875rem; color: var(--text-muted); margin-top: 0.25rem;">${escapeHtml(r.description)}</div>` : ''}
      </td>
      <td>${escapeHtml(r.course_name)}</td>
      <td><span class="badge badge-info">${escapeHtml(r.type)}</span></td>
      <td>${new Date(r.upload_date).toLocaleDateString()}</td>
      <td>
        ${r.type === 'video' ?
          `<a class="btn btn-sm btn-text" href="${escapeHtml(r.video_url)}" target="_blank" rel="noopener noreferrer">
            <i class="ph ph-play-circle"></i> Watch
          </a>` :
          `<button class="btn btn-sm btn-text" onclick="downloadResource('${encodeURIComponent(r.resource_id)}')">
            <i class="ph ph-download"></i> Download
          </button>`
        }
        <button class="btn btn-sm btn-text" onclick="deleteResource('${encodeURIComponent(r.resource_id)}')">
          <i class="ph ph-trash"></i> Delete
        </button>
      </td>
    </tr>
  `).join('');
}

function getResourceIcon(type) {
  const icons = {
    notes: "note",
    slides: "presentation",
    assignment: "file-text",
    reading: "book-open",
    video: "video",
    other: "file"
  };
  return icons[type] || "file";
}

function filterResources() {
  const searchTerm = document.getElementById("searchInput").value.toLowerCase();

  const filtered = allResources.filter(r =>
    r.title.toLowerCase().includes(searchTerm) ||
    r.course_name.toLowerCase().includes(searchTerm) ||
    r.type.toLowerCase().includes(searchTerm)
  );

  renderResources(filtered);
}

async function downloadResource(resourceId) {
  try {
    const res = await authFetch(`${API}/teacher/download-resource/${encodeURIComponent(resourceId)}`);
    if (!res.ok) throw new Error("Unable to download resource");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    showToast(err.message || "Failed to download resource", "error");
  }
}

async function deleteResource(resourceId) {
  if (!confirm("Are you sure you want to delete this resource?")) {
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/teacher/resource/${encodeURIComponent(resourceId)}`, {
      method: "DELETE"
    });

    if (!res.ok) throw new Error();

    showToast("Resource deleted successfully", "success");
    loadResources();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to delete resource", "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadCourses();
  loadResources();
});
