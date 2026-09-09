async function searchStudent() {
  const query = document.getElementById("studentSearch").value;

  if (!query) {
    showToast("Please enter a search term", "error");
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/students/search?q=${encodeURIComponent(query)}`);

    if (!res.ok) throw new Error();

    const students = await res.json();
    window.studentSearchResults = students;

    if (students.length === 0) {
      showToast("No students found", "error");
      hideLoader();
      return;
    }

    showStudentResults(students);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to search students", "error");
  }
}

function showStudentResults(students) {
  const modal = document.createElement('div');
  modal.className = 'modal-backdrop open';
  modal.innerHTML = `
    <div class="modal">
      <div class="modal-header">
        <h2>Select Student</h2>
        <button class="modal-close" onclick="this.closest('.modal-backdrop').remove()">&times;</button>
      </div>
      <div class="modal-body">
        <div class="table-scroll">
          <table class="table">
            <thead>
              <tr>
                <th>Roll No</th>
                <th>Name</th>
                <th>Email</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              ${students.map(s => `
                <tr>
                          <td>${escapeHtml(s.roll_number)}</td>
                          <td>${escapeHtml(s.full_name)}</td>
                          <td>${escapeHtml(s.email)}</td>
                  <td>
                            <button class="btn btn-sm btn-primary" onclick="selectStudent('${encodeURIComponent(s.student_id)}')">
                      Select
                    </button>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(modal);
}

function selectStudent(encodedStudentId) {
  const studentId = decodeURIComponent(encodedStudentId);
  const student = window.studentSearchResults?.find(item => item.student_id === studentId);
  if (!student) return;
  document.getElementById("selectedStudentId").value = studentId;
  document.getElementById("studentInfo").textContent = `Selected: ${student.full_name} (${student.roll_number})`;
  document.querySelector('.modal-backdrop')?.remove();
}

async function searchBook() {
  const query = document.getElementById("bookSearch").value;

  if (!query) {
    showToast("Please enter a search term", "error");
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/books/search?q=${encodeURIComponent(query)}`);

    if (!res.ok) throw new Error();

    const payload = await res.json();
    const books = payload.data?.items || [];
    window.bookSearchResults = books;

    if (books.length === 0) {
      showToast("No books found", "error");
      hideLoader();
      return;
    }

    showBookResults(books);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to search books", "error");
  }
}

function showBookResults(books) {
  const modal = document.createElement('div');
  modal.className = 'modal-backdrop open';
  modal.innerHTML = `
    <div class="modal">
      <div class="modal-header">
        <h2>Select Book</h2>
        <button class="modal-close" onclick="this.closest('.modal-backdrop').remove()">&times;</button>
      </div>
      <div class="modal-body">
        <div class="table-scroll">
          <table class="table">
            <thead>
              <tr>
                <th>Title</th>
                <th>Author</th>
                <th>Available</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              ${books.map(b => `
                <tr>
                  <td>${escapeHtml(b.title)}</td>
                  <td>${escapeHtml(b.author)}</td>
                  <td><span class="badge ${b.available_copies > 0 ? 'badge-success' : 'badge-error'}">${b.available_copies}</span></td>
                  <td>
                    ${b.available_copies > 0 ?
                      `<button class="btn btn-sm btn-primary" onclick="selectBook('${encodeURIComponent(b.book_id)}')">Select</button>` :
                      '<span style="color: var(--error);">Not Available</span>'
                    }
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(modal);
}

function selectBook(encodedBookId) {
  const bookId = decodeURIComponent(encodedBookId);
  const book = window.bookSearchResults?.find(item => item.book_id === bookId);
  if (!book) return;
  document.getElementById("selectedBookId").value = bookId;
  document.getElementById("bookInfo").textContent = `Selected: ${book.title} by ${book.author}`;
  document.querySelector('.modal-backdrop')?.remove();
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

async function issueBook(e) {
  e.preventDefault();

  const studentId = document.getElementById("selectedStudentId").value;
  const bookId = document.getElementById("selectedBookId").value;
  const issueDate = document.getElementById("issueDate").value;
  const dueDate = document.getElementById("dueDate").value;

  if (!studentId || !bookId) {
    showToast("Please select both student and book", "error");
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/books/issue`, {
      method: "POST",
      body: JSON.stringify({
        student_id: studentId,
        book_id: bookId,
        issue_date: issueDate,
        due_date: dueDate
      })
    });

    if (!res.ok) throw new Error();

    showToast("Book issued successfully", "success");

    document.getElementById("issueForm").reset();
    document.getElementById("studentInfo").textContent = "";
    document.getElementById("bookInfo").textContent = "";

    loadActiveIssues();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to issue book", "error");
  }
}

async function loadIssueDetails() {
  const issueId = document.getElementById("returnSearch").value;

  if (!issueId) {
    showToast("Please enter issue ID", "error");
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/issue-details/${encodeURIComponent(issueId)}`);

    if (!res.ok) throw new Error();

    const issue = await res.json();

    displayReturnDetails(issue);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load issue details", "error");
  }
}

function displayReturnDetails(issue) {
  document.getElementById("returnStudent").textContent = issue.student_name;
  document.getElementById("returnBook").textContent = issue.book_title;
  document.getElementById("returnIssueDate").textContent = new Date(issue.issue_date).toLocaleDateString();
  document.getElementById("returnDueDate").textContent = new Date(issue.due_date).toLocaleDateString();
  document.getElementById("returnOverdue").textContent = issue.days_overdue > 0 ? `${issue.days_overdue} days` : 'On Time';
  document.getElementById("returnFine").textContent = `$${issue.fine || 0}`;
  document.getElementById("returnIssueId").value = issue.issue_id;

  document.getElementById("returnDetails").style.display = "block";
}

async function returnBook(e) {
  e.preventDefault();

  const issueId = document.getElementById("returnIssueId").value;

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/books/return`, {
      method: "POST",
      body: JSON.stringify({
        issue_id: issueId
      })
    });

    if (!res.ok) throw new Error();

    showToast("Book returned successfully", "success");

    document.getElementById("returnForm").reset();
    document.getElementById("returnDetails").style.display = "none";

    loadActiveIssues();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to return book", "error");
  }
}

async function loadActiveIssues() {
  try {
    const res = await authFetch(`${API}/librarian/active-issues`);

    if (!res.ok) throw new Error();

    const issues = await res.json();

    renderActiveIssues(issues);
  } catch (err) {
    const table = document.getElementById("activeIssuesTable");
    table.innerHTML = `
      <tr>
        <td colspan="7" style="text-align: center; color: var(--text-muted);">
          No active issues
        </td>
      </tr>
    `;
  }
}

function renderActiveIssues(issues) {
  const table = document.getElementById("activeIssuesTable");

  if (!issues || issues.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="7" style="text-align: center; color: var(--text-muted);">
          No active issues
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = issues.map(issue => {
    const isOverdue = new Date(issue.due_date) < new Date();

    return `
      <tr>
        <td>${escapeHtml(issue.issue_id)}</td>
        <td>${escapeHtml(issue.student_name)}</td>
        <td>${escapeHtml(issue.book_title)}</td>
        <td>${new Date(issue.issue_date).toLocaleDateString()}</td>
        <td>${new Date(issue.due_date).toLocaleDateString()}</td>
        <td>
          <span class="badge ${isOverdue ? 'badge-error' : 'badge-success'}">
            ${isOverdue ? 'Overdue' : 'Active'}
          </span>
        </td>
        <td>
          <button class="btn btn-sm btn-primary" onclick="quickReturn('${encodeURIComponent(issue.issue_id)}')">
            <i class="ph ph-arrow-square-in"></i> Return
          </button>
        </td>
      </tr>
    `;
  }).join('');
}

function quickReturn(encodedIssueId) {
  const issueId = decodeURIComponent(encodedIssueId);
  document.getElementById("returnSearch").value = issueId;
  loadIssueDetails();
  window.scrollTo({ top: document.getElementById("returnForm").offsetTop - 100, behavior: 'smooth' });
}

document.addEventListener("DOMContentLoaded", () => {
  // Set today's date
  document.getElementById("issueDate").valueAsDate = new Date();

  // Set due date to 14 days from today
  const dueDate = new Date();
  dueDate.setDate(dueDate.getDate() + 14);
  document.getElementById("dueDate").valueAsDate = dueDate;

  loadActiveIssues();
});
