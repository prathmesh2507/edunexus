document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("messageForm");
  const recipient = document.getElementById("messageRecipient");
  const table = document.getElementById("messagesTable");
  const search = document.getElementById("messageSearch");
  let messages = [];

  const loadRecipients = async () => {
    const [teachersResponse, studentsResponse] = await Promise.all([
      authFetch(`${API}/admin/teachers`),
      authFetch(`${API}/admin/students`),
    ]);
    const [teachersData, studentsData] = await Promise.all([
      teachersResponse.json(), studentsResponse.json(),
    ]);
    if (!teachersResponse.ok) throw new Error(teachersData.msg || "Could not load teachers.");
    if (!studentsResponse.ok) throw new Error(studentsData.msg || "Could not load students.");

    recipient.replaceChildren(new Option("Choose a recipient", ""));
    [
      ...(teachersData.teachers || []).map((user) => ({ ...user, role: "Teacher" })),
      ...(studentsData.students || []).map((user) => ({ ...user, role: "Student" })),
    ].forEach((user) => {
      if (!user.user_id) return;
      const label = `${user.full_name || user.user_id} - ${user.role}`;
      recipient.append(new Option(label, user.user_id));
    });
  };

  const renderMessages = () => {
    const term = search.value.trim().toLowerCase();
    const rows = messages.filter((message) =>
      `${message.subject || ""} ${message.body || ""} ${message.contact_name || ""}`
        .toLowerCase().includes(term));
    table.replaceChildren();
    if (!rows.length) {
      const tr = table.insertRow();
      const td = tr.insertCell();
      td.colSpan = 5;
      td.className = "empty-row";
      td.textContent = messages.length ? "No messages match your search." : "No messages yet.";
      return;
    }

    rows.forEach((message) => {
      const row = table.insertRow();
      const direction = row.insertCell();
      direction.append(document.createTextNode(message.direction === "sent" ? "Sent" : "Received"));
      const subject = row.insertCell();
      subject.textContent = message.subject || "(No subject)";
      const body = row.insertCell();
      body.textContent = message.body || "";
      const contact = row.insertCell();
      contact.textContent = message.contact_name || "-";
      const sentAt = row.insertCell();
      const date = new Date(message.sent_at);
      sentAt.textContent = Number.isNaN(date.getTime()) ? "-" : date.toLocaleString();
    });
  };

  const loadMessages = async () => {
    table.innerHTML = '<tr><td class="empty-row" colspan="5">Loading messages...</td></tr>';
    try {
      const response = await authFetch(`${API}/admin/messages/inbox`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || data.error || "Could not load messages.");
      messages = data.messages || [];
      renderMessages();
    } catch (error) {
      table.innerHTML = '<tr><td class="empty-row module-error" colspan="5">Could not load messages.</td></tr>';
      showToast(error.message, "error");
    }
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector('[type="submit"]');
    button.disabled = true;
    try {
      const response = await authFetch(`${API}/admin/messages/send`, {
        method: "POST",
        body: JSON.stringify({
          to_user_id: recipient.value,
          subject: document.getElementById("messageSubject").value.trim(),
          body: document.getElementById("messageBody").value.trim(),
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.msg || data.error || "Could not send message.");
      showToast(data.msg || "Message sent.", "success");
      form.reset();
      await loadMessages();
    } catch (error) {
      showToast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  });

  search.addEventListener("input", renderMessages);
  document.getElementById("refreshMessages").addEventListener("click", loadMessages);
  Promise.all([loadRecipients(), loadMessages()]).catch((error) => showToast(error.message, "error"));
});
