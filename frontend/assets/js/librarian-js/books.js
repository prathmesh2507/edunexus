let allBooks = [];

async function loadBooks() {
  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/books`);

    if (!res.ok) throw new Error();

    const payload = await res.json();
    allBooks = payload.data?.items || [];

    renderBooks(allBooks);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load books", "error");
  }
}

function renderBooks(books) {
  const table = document.getElementById("booksTable");

  if (!books || books.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="7" style="text-align: center; color: var(--text-muted);">
          No books found
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = books.map(book => `
    <tr>
      <td><strong>${escapeHtml(book.title)}</strong></td>
      <td>${escapeHtml(book.author)}</td>
      <td>${book.isbn || 'N/A'}</td>
      <td><span class="badge badge-info">${escapeHtml(book.category || 'General')}</span></td>
      <td>${book.total_copies}</td>
      <td>
        <span class="badge ${book.available_copies > 0 ? 'badge-success' : 'badge-error'}">
          ${book.available_copies}
        </span>
      </td>
      <td>
        <button class="btn btn-sm btn-text" onclick="editBook('${encodeURIComponent(book.book_id)}')">
          <i class="ph ph-pencil-simple"></i> Edit
        </button>
        <button class="btn btn-sm btn-text" onclick="deleteBook('${encodeURIComponent(book.book_id)}')">
          <i class="ph ph-trash"></i> Delete
        </button>
      </td>
    </tr>
  `).join('');
}

function filterBooks() {
  const searchTerm = document.getElementById("searchInput").value.toLowerCase();

  const filtered = allBooks.filter(book =>
    book.title.toLowerCase().includes(searchTerm) ||
    book.author.toLowerCase().includes(searchTerm) ||
    (book.isbn && book.isbn.toLowerCase().includes(searchTerm))
  );

  renderBooks(filtered);
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

async function addBook(e) {
  e.preventDefault();

  const bookData = {
    title: document.getElementById("title").value,
    author: document.getElementById("author").value,
    isbn: document.getElementById("isbn").value,
    category: document.getElementById("category").value,
    publisher: document.getElementById("publisher").value,
    publication_year: parseInt(document.getElementById("publicationYear").value),
    total_copies: parseInt(document.getElementById("totalCopies").value),
    location: document.getElementById("shelfLocation").value
  };

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/books/add`, {
      method: "POST",
      body: JSON.stringify(bookData)
    });

    if (!res.ok) throw new Error();

    showToast("Book added successfully", "success");

    document.getElementById("addBookForm").reset();
    document.getElementById("addBookSection").style.display = "none";

    loadBooks();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to add book", "error");
  }
}

function showAddForm() {
  const section = document.getElementById("addBookSection");
  section.style.display = section.style.display === "none" ? "block" : "none";
}

async function editBook(bookId) {
  const decodedId = decodeURIComponent(bookId);
  const book = allBooks.find(item => item.book_id === decodedId);
  if (!book) {
    showToast("Book details are no longer available. Reload the catalog.", "error");
    return;
  }
  showEditModal(book);
}

function showEditModal(book) {
  const modal = document.createElement('div');
  modal.className = 'modal-backdrop open';
  modal.innerHTML = `
    <div class="modal">
      <div class="modal-header">
        <h2>Edit Book</h2>
        <button class="modal-close" onclick="this.closest('.modal-backdrop').remove()">&times;</button>
      </div>
      <div class="modal-body">
        <form id="editBookForm" class="form" onsubmit="updateBook(event, '${encodeURIComponent(book.book_id)}')">
          <div class="form-grid">
            <div class="form-group">
              <label>Title</label>
              <input type="text" id="editTitle" value="${escapeHtml(book.title)}" required />
            </div>
            <div class="form-group">
              <label>Author</label>
              <input type="text" id="editAuthor" value="${escapeHtml(book.author)}" required />
            </div>
            <div class="form-group">
              <label>ISBN</label>
              <input type="text" id="editIsbn" value="${escapeHtml(book.isbn || '')}" />
            </div>
            <div class="form-group">
              <label>Category</label>
              <select id="editCategory">
                <option value="Fiction" ${book.category === 'Fiction' ? 'selected' : ''}>Fiction</option>
                <option value="Non-Fiction" ${book.category === 'Non-Fiction' ? 'selected' : ''}>Non-Fiction</option>
                <option value="Science" ${book.category === 'Science' ? 'selected' : ''}>Science</option>
                <option value="Technology" ${book.category === 'Technology' ? 'selected' : ''}>Technology</option>
                <option value="History" ${book.category === 'History' ? 'selected' : ''}>History</option>
                <option value="Other" ${book.category === 'Other' ? 'selected' : ''}>Other</option>
              </select>
            </div>
            <div class="form-group">
              <label>Total Copies</label>
              <input type="number" id="editTotalCopies" value="${book.total_copies}" required min="1" />
            </div>
            <div class="form-group">
              <label>Shelf Location</label>
              <input type="text" id="editShelfLocation" value="${escapeHtml(book.location || '')}" />
            </div>
          </div>
          <button type="submit" class="btn btn-primary">
            <i class="ph ph-floppy-disk"></i> Update Book
          </button>
        </form>
      </div>
    </div>
  `;
  document.body.appendChild(modal);
}

async function updateBook(e, bookId) {
  e.preventDefault();

  const bookData = {
    title: document.getElementById("editTitle").value,
    author: document.getElementById("editAuthor").value,
    isbn: document.getElementById("editIsbn").value,
    category: document.getElementById("editCategory").value,
    total_copies: parseInt(document.getElementById("editTotalCopies").value),
    location: document.getElementById("editShelfLocation").value
  };

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/books/update/${encodeURIComponent(decodeURIComponent(bookId))}`, {
      method: "PUT",
      body: JSON.stringify(bookData)
    });

    if (!res.ok) throw new Error();

    showToast("Book updated successfully", "success");

    document.querySelector('.modal-backdrop')?.remove();

    await loadBooks();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to update book", "error");
  }
}

async function deleteBook(bookId) {
  if (!confirm("Are you sure you want to delete this book?")) {
    return;
  }

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/books/delete/${encodeURIComponent(decodeURIComponent(bookId))}`, {
      method: "DELETE"
    });

    if (!res.ok) throw new Error();

    showToast("Book deleted successfully", "success");

    await loadBooks();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to delete book", "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadBooks();
});
