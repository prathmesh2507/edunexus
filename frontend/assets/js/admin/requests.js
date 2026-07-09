document.addEventListener("DOMContentLoaded", () => {
  const table = document.getElementById("requestsTable");
  const count = document.getElementById("requestCount");
  let requests = [];
  let students = new Map();

  const loadRequests = async () => {
    table.innerHTML = '<tr><td class="empty-row" colspan="4">Loading requests...</td></tr>';
    try {
      const [requestsResponse, studentsResponse] = await Promise.all([
        authFetch(`${API}/admin/update-requests`),
        authFetch(`${API}/admin/students`),
      ]);
      const [requestData, studentData] = await Promise.all([
        requestsResponse.json(), studentsResponse.json(),
      ]);
      if (!requestsResponse.ok) throw new Error(requestData.msg || requestData.error || "Could not load requests.");
      if (!studentsResponse.ok) throw new Error(studentData.msg || "Could not load student details.");
      requests = requestData.requests || [];
      students = new Map((studentData.students || []).map((student) => [student.user_id, student]));
      count.textContent = String(requests.length);
      render();
    } catch (error) {
      table.innerHTML = '<tr><td class="empty-row module-error" colspan="4">Could not load requests.</td></tr>';
      showToast(error.message, "error");
    }
  };

  const render = () => {
    table.replaceChildren();
    if (!requests.length) {
      const row = table.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 4;
      cell.className = "empty-row";
      cell.textContent = "There are no pending profile requests.";
      return;
    }

    requests.forEach((request) => {
      const row = table.insertRow();
      const student = students.get(request.requester_id);
      row.insertCell().textContent = student?.full_name || request.requester_id || "Unknown student";

      const changeCell = row.insertCell();
      const list = document.createElement("ul");
      Object.entries(request.changes || {}).forEach(([key, value]) => {
        const item = document.createElement("li");
        item.textContent = `${key.replaceAll("_", " ")}: ${value}`;
        list.append(item);
      });
      changeCell.append(list);
      if (request.reason) {
        const reason = document.createElement("p");
        reason.textContent = `Reason: ${request.reason}`;
        changeCell.append(reason);
      }

      const date = new Date(request.requested_at);
      row.insertCell().textContent = Number.isNaN(date.getTime()) ? "-" : date.toLocaleString();
      const actions = row.insertCell();
      const approve = document.createElement("button");
      approve.type = "button";
      approve.className = "btn-gold";
      approve.textContent = "Approve";
      approve.addEventListener("click", () => resolveRequest(request, "approve"));
      const reject = document.createElement("button");
      reject.type = "button";
      reject.className = "btn-soft";
      reject.textContent = "Reject";
      reject.addEventListener("click", () => resolveRequest(request, "reject"));
      actions.append(approve, document.createTextNode(" "), reject);
    });
  };

  const resolveRequest = async (request, action) => {
    if (!window.confirm(`${action === "approve" ? "Approve" : "Reject"} this profile update request?`)) return;
    const reason = action === "reject" ? window.prompt("Reason for rejection (optional):", "") : "";
    if (reason === null) return;
    try {
      const response = await authFetch(`${API}/admin/${action}-request`, {
        method: "POST",
        body: JSON.stringify({ request_id: request.request_id, reason }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || data.error || `Could not ${action} request.`);
      showToast(data.msg || `Request ${action}d.`, "success");
      await loadRequests();
    } catch (error) {
      showToast(error.message, "error");
    }
  };

  document.getElementById("refreshRequests").addEventListener("click", loadRequests);
  loadRequests();
});
