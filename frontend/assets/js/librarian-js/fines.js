let outstandingFines = [];

async function loadFines() {
  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/fines`);

    if (!res.ok) throw new Error();

    const payload = await res.json();
    const data = payload.data || {};

    renderStats(data);
    outstandingFines = data.outstanding_fines || [];
    renderFines(outstandingFines);
    renderPaymentHistory(data.payment_history || []);

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to load fines", "error");
  }
}

function renderStats(data) {
  document.getElementById("totalFines").textContent = `$${data.total_outstanding || 0}`;
  document.getElementById("collectedToday").textContent = `$${data.collected_today || 0}`;
  document.getElementById("studentsWithFines").textContent = data.students_with_fines || 0;
}

function renderFines(fines) {
  const table = document.getElementById("finesTable");

  if (!fines || fines.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="7" style="text-align: center; color: var(--text-muted);">
          No outstanding fines
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = fines.map(fine => `
    <tr>
      <td><strong>${escapeHtml(fine.student_name)}</strong><br><small>${escapeHtml(fine.roll_number)}</small></td>
      <td>${escapeHtml(fine.book_title)}</td>
      <td><span class="badge badge-error">${fine.days_overdue}</span></td>
      <td><strong style="color: var(--gold); font-size: 1.1rem;">${formatCurrency(fine.fine_amount)}</strong></td>
      <td>${new Date(fine.issue_date).toLocaleDateString()}</td>
      <td>${new Date(fine.due_date).toLocaleDateString()}</td>
      <td>
        <button class="btn btn-sm btn-success" onclick="collectFine('${encodeURIComponent(fine.fine_id)}')">
          <i class="ph ph-currency-dollar"></i> Collect
        </button>
      </td>
    </tr>
  `).join('');
}

function formatCurrency(value) {
  return new Intl.NumberFormat(undefined, { style: "currency", currency: "USD" }).format(Number(value) || 0);
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

function collectFine(encodedFineId) {
  const fineId = decodeURIComponent(encodedFineId);
  const fine = outstandingFines.find(item => item.fine_id === fineId);
  if (!fine) {
    showToast("Fine details are no longer available. Reload the page.", "error");
    return;
  }
  const amount = Number(fine.fine_amount) || 0;
  const studentName = fine.student_name || "Unknown";
  const modal = document.createElement('div');
  modal.className = 'modal-backdrop open';
  modal.innerHTML = `
    <div class="modal">
      <div class="modal-header">
        <h2>Collect Fine</h2>
        <button class="modal-close" onclick="this.closest('.modal-backdrop').remove()">&times;</button>
      </div>
      <div class="modal-body">
        <div style="padding: 1rem; background: var(--bg-secondary); border-radius: 8px; margin-bottom: 1rem;">
          <div style="margin-bottom: 0.5rem;"><strong>Student:</strong> ${escapeHtml(studentName)}</div>
          <div style="margin-bottom: 0.5rem;"><strong>Fine Amount:</strong> <span style="color: var(--gold); font-size: 1.5rem;">${formatCurrency(amount)}</span></div>
        </div>

        <form id="collectFineForm" class="form" onsubmit="processFinePayment(event, '${encodeURIComponent(fineId)}')">
          <div class="form-group">
            <label>Payment Method</label>
            <select id="paymentMethod" required>
              <option value="cash">Cash</option>
              <option value="card">Card</option>
              <option value="online">Online Transfer</option>
            </select>
          </div>

          <div class="form-group">
            <label>Receipt Number</label>
            <input type="text" id="receiptNumber" placeholder="Enter receipt number" />
          </div>

          <div class="form-group">
            <label>Notes</label>
            <textarea id="paymentNotes" rows="2" placeholder="Optional notes"></textarea>
          </div>

          <button type="submit" class="btn btn-success">
            <i class="ph ph-check-circle"></i> Confirm Payment
          </button>
        </form>
      </div>
    </div>
  `;
  document.body.appendChild(modal);
}

async function processFinePayment(e, encodedFineId) {
  e.preventDefault();

  const paymentData = {
    fine_id: decodeURIComponent(encodedFineId),
    payment_method: document.getElementById("paymentMethod").value,
    receipt_number: document.getElementById("receiptNumber").value,
    notes: document.getElementById("paymentNotes").value
  };

  try {
    showLoader();

    const res = await authFetch(`${API}/librarian/fines/pay`, {
      method: "POST",
      body: JSON.stringify(paymentData)
    });

    if (!res.ok) throw new Error();

    showToast("Fine collected successfully", "success");

    document.querySelector('.modal-backdrop')?.remove();

    await loadFines();

    hideLoader();
  } catch (err) {
    hideLoader();
    showToast("Failed to collect fine", "error");
  }
}

function renderPaymentHistory(payments) {
  const table = document.getElementById("paymentHistoryTable");

  if (!payments || payments.length === 0) {
    table.innerHTML = `
      <tr>
        <td colspan="4" style="text-align: center; color: var(--text-muted);">
          No payment history
        </td>
      </tr>
    `;
    return;
  }

  table.innerHTML = payments.map(payment => `
    <tr>
      <td><strong>${escapeHtml(payment.student_name)}</strong></td>
      <td><strong style="color: var(--success);">${formatCurrency(payment.amount)}</strong></td>
      <td>${new Date(payment.payment_date).toLocaleString()}</td>
      <td><span class="badge badge-info">${escapeHtml(payment.receipt_number || "—")}</span></td>
    </tr>
  `).join('');
}

document.addEventListener("DOMContentLoaded", () => {
  loadFines();
});
