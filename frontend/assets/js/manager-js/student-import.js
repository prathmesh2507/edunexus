(() => {
  const form = document.getElementById("studentImportForm");
  if (!form) return;

  const fileInput = document.getElementById("studentImportFile");
  const previewButton = document.getElementById("studentImportPreview");
  const importButton = document.getElementById("studentImportCommit");
  const status = document.getElementById("studentImportStatus");
  const tableBody = document.querySelector("#studentImportTable tbody");
  let previewFingerprint = null;
  let canImport = false;

  function fingerprint(file) {
    return `${file.name}:${file.size}:${file.lastModified}`;
  }

  function renderRows(rows, errors) {
    tableBody.replaceChildren();
    const errorByRow = new Map((errors || []).map((item) => [item.row, item.errors]));
    const renderedRows = new Set();
    for (const row of rows || []) {
      renderedRows.add(row.row);
      const tr = document.createElement("tr");
      const values = [
        row.row,
        row.full_name || "",
        row.email || "",
        row.department_key || "",
        (errorByRow.get(row.row) || []).join("; ") || (row.valid ? "Valid" : "Invalid"),
      ];
      for (const value of values) {
        const cell = document.createElement("td");
        cell.textContent = String(value);
        tr.appendChild(cell);
      }
      tableBody.appendChild(tr);
    }
    for (const item of errors || []) {
      if (renderedRows.has(item.row)) continue;
      const tr = document.createElement("tr");
      for (const value of [item.row, "", "", "", (item.errors || []).join("; ")]) {
        const cell = document.createElement("td");
        cell.textContent = String(value);
        tr.appendChild(cell);
      }
      tableBody.appendChild(tr);
    }
  }

  async function send(mode) {
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      status.textContent = "Choose a CSV or XLSX file first.";
      return;
    }
    const payload = new FormData();
    payload.append("file", file);
    payload.append("mode", mode);
    status.textContent = mode === "preview" ? "Validating rows..." : "Importing students...";
    importButton.disabled = true;
    try {
      const response = await authFetch(`${API}/admin/students/import`, {
        method: "POST",
        body: payload,
      });
      const result = await response.json();
      if (!response.ok) {
        renderRows([], result.errors);
        status.textContent = result.msg || "Student import failed.";
        previewFingerprint = null;
        canImport = false;
        return;
      }
      if (mode === "preview") {
        renderRows(result.rows, result.errors);
        canImport = result.invalid_rows === 0 && result.valid_rows > 0;
        previewFingerprint = canImport ? fingerprint(file) : null;
        status.textContent = `${result.valid_rows} valid, ${result.invalid_rows} invalid, ${result.total_rows} total.`;
        importButton.disabled = !canImport;
        return;
      }
      const failures = result.activation_email_failures || [];
      status.textContent =
        `${result.imported} students imported; ${result.activation_emails_sent} activation emails sent.` +
        (failures.length ? ` Email delivery failed for ${failures.length} account(s).` : "");
      renderRows([], failures.map((failure) => ({
        row: failure.row,
        errors: [`Activation email delivery failed for ${failure.email}`],
      })));
      fileInput.value = "";
      previewFingerprint = null;
      canImport = false;
    } catch (error) {
      status.textContent = error.message || "Student import request failed.";
      previewFingerprint = null;
      canImport = false;
    } finally {
      importButton.disabled = !canImport;
    }
  }

  fileInput.addEventListener("change", () => {
    previewFingerprint = null;
    canImport = false;
    importButton.disabled = true;
    tableBody.replaceChildren();
    status.textContent = "";
  });
  previewButton.addEventListener("click", () => send("preview"));
  importButton.addEventListener("click", () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file || !canImport || fingerprint(file) !== previewFingerprint) {
      status.textContent = "Preview the selected file again before importing.";
      importButton.disabled = true;
      return;
    }
    if (window.confirm("Import these students and send account activation emails?")) {
      send("import");
    }
  });
})();
