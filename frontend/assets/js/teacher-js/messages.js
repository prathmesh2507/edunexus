let allStudents = [];

async function loadStudents() {
  try {
    const res = await authFetch(`${API}/teacher/all-students`);

    if (!res.ok) throw new Error();

    allStudents = await res.json();

    const select = document.getElementById("studentSelect");
    select.innerHTML = '<option value="">Select Student</option>' +
      allStudents.map(s => `<option value="${escapeHtml(s.user_id)}">${escapeHtml(s.full_name)} (${escapeHtml(s.roll_number)})</option>`).join('');
  } catch (err) {
    showToast("Failed to load students", "error");
  }
}

async function loadCourses() {
  try {
    const res = await authFetch(`${API}/teacher/my-courses`);

    if (!res.ok) throw new Error();

    const courses = await res.json();

    const select = document.getElementById("courseSelect");
    select.innerHTML = '<option value="">Select Course</option>' +
      courses.map(c => `<option value="${escapeHtml(c.course_id)}">${escapeHtml(c.course_name)}</option>`).join('');
  } catch (err) {
    showToast("Failed to load courses", "error");
  }
}

function handleRecipientTypeChange() {
  const type = document.getElementById("recipientType").value;

  if (type === "student") {
    document.getElementById("studentGroup").style.display = "block";
    document.getElementById("courseGroup").style.display = "none";
  } else {
    document.getElementById("studentGroup").style.display = "none";
    document.getElementById("courseGroup").style.display = "block";
  }
}

async function sendMessage(e) {
  e.preventDefault();

  const recipientType = document.getElementById("recipientType").value;
  const subject = document.getElementById("subject").value;
  const content = document.getElementById("messageContent").value;

  let recipientId;

  if (recipientType === "student") {
    recipientId = document.getElementById("studentSelect").value;
  } else {
    recipientId = document.getElementById("courseSelect").value;
  }

  if (!recipientId) {
    showToast("Please select a recipient", "error");
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/teacher/send-message`, {
      method: "POST",
      body: JSON.stringify({
        recipient_type: recipientType,
        recipient_id: recipientId,
        subject: subject,
        content: content
      })
    });

    if (!res.ok) throw new Error();

    showToast("Message sent successfully", "success");

    document.getElementById("messageForm").reset();

    loadSentMessages();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to send message", "error");
  }
}

async function loadInboxMessages() {
  try {
    const res = await authFetch(`${API}/teacher/messages/inbox`);

    if (!res.ok) throw new Error();

    const messages = await res.json();

    renderInbox(messages);
  } catch (err) {
    const table = document.getElementById("inboxTable");
    table.innerHTML = `
      <tr>
        <td colspan="4" style="text-align: center; color: var(--text-muted);">
          No messages found
        </td>
      </tr>
    `;
  }
}

async function loadSentMessages() {
  try {
    const res = await authFetch(`${API}/teacher/messages/sent`);

    if (!res.ok) throw new Error();

    const messages = await res.json();

    renderSent(messages);
  } catch (err) {
    const table = document.getElementById("sentTable");
    table.innerHTML = `
      <tr>
        <td colspan="4" style="text-align: center; color: var(--text-muted);">
          No messages found
        </td>
      </tr>
    `;
  }
}

function renderInbox(messages) {
  const table = document.getElementById("inboxTable");

  if (!messages || messages.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="4" style="text-align: center; color: var(--text-muted);">
          No messages found
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = messages.map(msg => `
    <tr class="${msg.is_read ? '' : 'unread'}">
      <td><strong>${escapeHtml(msg.sender_name)}</strong></td>
      <td>${escapeHtml(msg.subject)}</td>
      <td>${new Date(msg.created_at).toLocaleDateString()}</td>
      <td>
        <button class="btn btn-sm btn-text" onclick="viewMessage('${encodeURIComponent(msg.message_id)}', 'inbox')">
          <i class="ph ph-eye"></i> View
        </button>
        <button class="btn btn-sm btn-text" onclick="replyMessage('${encodeURIComponent(msg.sender_id)}')">
          <i class="ph ph-arrow-bend-up-left"></i> Reply
        </button>
      </td>
    </tr>
  `).join('');
}

function renderSent(messages) {
  const table = document.getElementById("sentTable");

  if (!messages || messages.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="4" style="text-align: center; color: var(--text-muted);">
          No messages found
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = messages.map(msg => `
    <tr>
      <td>${escapeHtml(msg.recipient_name)}</td>
      <td>${escapeHtml(msg.subject)}</td>
      <td>${new Date(msg.created_at).toLocaleDateString()}</td>
      <td>
        <button class="btn btn-sm btn-text" onclick="viewMessage('${encodeURIComponent(msg.message_id)}', 'sent')">
          <i class="ph ph-eye"></i> View
        </button>
      </td>
    </tr>
  `).join('');
}

async function viewMessage(encodedMessageId, type) {
  try {
    showLoader();

    const messageId = decodeURIComponent(encodedMessageId);
    const res = await authFetch(`${API}/teacher/messages/${encodeURIComponent(messageId)}`);

    if (!res.ok) throw new Error();

    const msg = await res.json();

    showMessageModal(msg);

    if (type === 'inbox') {
      loadInboxMessages();
    }

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load message", "error");
  }
}

function showMessageModal(msg) {
  const modal = document.createElement('div');
  modal.className = 'modal-backdrop open';
  modal.innerHTML = `
    <div class="modal">
      <div class="modal-header">
        <h2>${escapeHtml(msg.subject)}</h2>
        <button class="modal-close" onclick="this.closest('.modal-backdrop').remove()">&times;</button>
      </div>
      <div class="modal-body">
        <div style="margin-bottom: 1rem; padding-bottom: 1rem; border-bottom: 1px solid var(--border);">
          <strong>From:</strong> ${escapeHtml(msg.sender_name)}<br>
          <strong>Date:</strong> ${new Date(msg.created_at).toLocaleString()}
        </div>
        <div style="white-space: pre-wrap;">${escapeHtml(msg.content)}</div>
      </div>
    </div>
  `;
  document.body.appendChild(modal);
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

function replyMessage(encodedSenderId) {
  const senderId = decodeURIComponent(encodedSenderId);
  const recipientType = document.getElementById("recipientType");
  recipientType.value = "student";
  handleRecipientTypeChange();
  document.getElementById("studentSelect").value = senderId;
  document.getElementById("subject").focus();
}

function switchTab(tab, button) {
  const tabs = document.querySelectorAll('.tab');
  const contents = document.querySelectorAll('.tab-content');

  tabs.forEach(t => t.classList.remove('active'));
  contents.forEach(c => c.classList.remove('active'));

  button?.classList.add('active');

  if (tab === 'inbox') {
    document.getElementById('inboxContent').classList.add('active');
    loadInboxMessages();
  } else {
    document.getElementById('sentContent').classList.add('active');
    loadSentMessages();
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadStudents();
  loadCourses();
  loadInboxMessages();
  loadSentMessages();
});
