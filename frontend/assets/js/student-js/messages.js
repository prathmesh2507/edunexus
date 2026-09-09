async function loadTeachers() {
  const select = document.getElementById("teacherSelect");
  try {
    const response = await authFetch(`${API}/student/my-teachers`);
    const teachers = await response.json();
    if (!response.ok) throw new Error(teachers.error || "Failed to load teachers.");
    select.replaceChildren(new Option("Select teacher", ""));
    teachers.forEach((teacher) => {
      select.append(new Option(
        `${teacher.full_name} - ${teacher.course_name}`,
        teacher.teacher_id,
      ));
    });
  } catch (error) {
    showToast(error.message || "Failed to load teachers.", "error");
  }
}

async function sendMessage(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const submit = form.querySelector('[type="submit"]');
  submit.disabled = true;
  showLoader();
  try {
    const response = await authFetch(`${API}/student/messages`, {
      method: "POST",
      body: JSON.stringify({
        teacher_id: document.getElementById("teacherSelect").value,
        subject: document.getElementById("subject").value.trim(),
        message: document.getElementById("messageContent").value.trim(),
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || data.message || "Failed to send message.");
    showToast(data.message || "Message sent.", "success");
    form.reset();
    await loadSentMessages();
  } catch (error) {
    showToast(error.message || "Failed to send message.", "error");
  } finally {
    submit.disabled = false;
    hideLoader();
  }
}

function renderMessages(tableId, messages, sent) {
  const table = document.getElementById(tableId);
  table.replaceChildren();
  if (!messages.length) {
    const row = table.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 4;
    cell.className = "empty-state";
    cell.textContent = "No messages found.";
    return;
  }
  messages.forEach((message) => {
    const row = table.insertRow();
    if (!sent && !message.is_read) row.classList.add("unread");
    row.insertCell().textContent = sent ? message.recipient_name : message.sender_name;
    row.insertCell().textContent = message.subject || "(No subject)";
    const date = new Date(message.created_at);
    row.insertCell().textContent = Number.isNaN(date.getTime()) ? "-" : date.toLocaleString();
    const actions = row.insertCell();
    const view = document.createElement("button");
    view.type = "button";
    view.className = "btn btn-sm btn-text";
    view.textContent = "View";
    view.addEventListener("click", () => viewMessage(message.message_id));
    actions.append(view);
    if (!sent) {
      const reply = document.createElement("button");
      reply.type = "button";
      reply.className = "btn btn-sm btn-text";
      reply.textContent = "Reply";
      reply.addEventListener("click", () => replyMessage(message.sender_id, message.sender_name));
      actions.append(reply);
    }
  });
}

async function loadInboxMessages() {
  try {
    const response = await authFetch(`${API}/student/messages/inbox`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not load inbox.");
    renderMessages("inboxTable", data, false);
  } catch (error) {
    renderMessages("inboxTable", []);
    showToast(error.message || "Could not load inbox.", "error");
  }
}

async function loadSentMessages() {
  try {
    const response = await authFetch(`${API}/student/messages/sent`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not load sent messages.");
    renderMessages("sentTable", data, true);
  } catch (error) {
    renderMessages("sentTable", []);
    showToast(error.message || "Could not load sent messages.", "error");
  }
}

async function viewMessage(messageId) {
  try {
    const response = await authFetch(`${API}/student/messages/${encodeURIComponent(messageId)}`);
    const message = await response.json();
    if (!response.ok) throw new Error(message.error || "Failed to load message.");
    const modal = document.createElement("div");
    modal.className = "modal-backdrop open";
    const dialog = document.createElement("section");
    dialog.className = "modal";
    const title = document.createElement("h2");
    title.textContent = message.subject || "(No subject)";
    const body = document.createElement("p");
    body.textContent = message.content || "";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "modal-close";
    close.textContent = "Close";
    close.addEventListener("click", () => modal.remove());
    dialog.append(title, body, close);
    modal.append(dialog);
    modal.addEventListener("click", (event) => {
      if (event.target === modal) modal.remove();
    });
    document.body.append(modal);
    await loadInboxMessages();
  } catch (error) {
    showToast(error.message || "Failed to load message.", "error");
  }
}

function replyMessage(teacherId, teacherName) {
  document.getElementById("teacherSelect").value = teacherId;
  document.getElementById("subject").value = `Re: ${teacherName || "your message"}`;
  document.getElementById("messageContent").focus();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function switchTab(tab, event) {
  document.querySelectorAll(".tab").forEach((item) => item.classList.remove("active"));
  document.querySelectorAll(".tab-content").forEach((item) => item.classList.remove("active"));
  event?.currentTarget?.classList.add("active");
  const content = document.getElementById(tab === "inbox" ? "inboxContent" : "sentContent");
  content?.classList.add("active");
  if (tab === "inbox") loadInboxMessages();
  else loadSentMessages();
}

document.addEventListener("DOMContentLoaded", () => {
  loadTeachers();
  loadInboxMessages();
  loadSentMessages();
});
