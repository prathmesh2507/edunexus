(() => {
  const status = (id, message) => {
    const element = document.getElementById(id);
    if (element) element.textContent = message;
  };

  async function loadOverview() {
    const res = await authFetch(`${API}/manager/finance/overview`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to load finance overview");

    const select = document.getElementById("feeStructureSelect");
    const structures = await authFetch(`${API}/manager/finance/fee-structures`);
    const structureData = await structures.json();
    select.replaceChildren(new Option("Select fee", ""));
    for (const item of structureData.fee_structures || []) {
      select.add(new Option(`${item.name} - ${item.amount}`, item.id));
    }

    const tbody = document.getElementById("financeAccounts");
    tbody.replaceChildren();
    for (const account of data.accounts || []) {
      const row = document.createElement("tr");
      for (const value of [
        `${account.student_name} (${account.student_id})`,
        account.fee_name,
        account.payable_amount,
        account.paid_amount,
        account.outstanding_amount,
        account.status,
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      }
      tbody.appendChild(row);
    }

    const historyRes = await authFetch(`${API}/manager/finance/payments/history`);
    const historyData = await historyRes.json();
    if (historyRes.ok) {
      const historyBody = document.getElementById("financePaymentHistory");
      historyBody.replaceChildren();
      for (const payment of historyData.payments || []) {
        const row = document.createElement("tr");
        for (const value of [
          payment.payment_id,
          `${payment.student_name} (${payment.student_id})`,
          payment.fee_name || "-",
          payment.amount,
          payment.method,
          payment.reference || "-",
          payment.received_at,
        ]) {
          const cell = document.createElement("td");
          cell.textContent = value;
          row.appendChild(cell);
        }
        historyBody.appendChild(row);
      }
    }
  }

  document.getElementById("feeStructureForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      name: document.getElementById("feeName").value,
      amount: document.getElementById("feeAmount").value,
      due_on: document.getElementById("feeDueOn").value || null,
    };
    const res = await authFetch(`${API}/manager/finance/fee-structures`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    status("feeStatus", res.ok ? "Fee structure created." : (data.error || "Fee creation failed."));
    if (res.ok) {
      event.target.reset();
      await loadOverview();
    }
  });

  document.getElementById("feeAssignmentForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      student_id: document.getElementById("studentId").value,
      fee_structure_id: document.getElementById("feeStructureSelect").value,
      concession_amount: document.getElementById("concessionAmount").value,
    };
    const res = await authFetch(`${API}/manager/finance/assignments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    status(
      "assignmentStatus",
      res.ok ? `Fee assigned: ${data.assignment_id}` : (data.error || "Fee assignment failed."),
    );
    if (res.ok) {
      event.target.reset();
      await loadOverview();
    }
  });

  document.getElementById("feePaymentForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      assignment_id: document.getElementById("assignmentId").value,
      amount: document.getElementById("paymentAmount").value,
      method: document.getElementById("paymentMethod").value,
      reference: document.getElementById("paymentReference").value,
    };
    const res = await authFetch(`${API}/manager/finance/payments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    status(
      "paymentStatus",
      res.ok
        ? `Payment recorded: ${data.payment_id}. This is a manual record and is not gateway-confirmed.`
        : (data.error || "Payment recording failed."),
    );
    if (res.ok) {
      event.target.reset();
      await loadOverview();
    }
  });

  document.getElementById("concessionForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const res = await authFetch(`${API}/manager/finance/concessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        assignment_id: document.getElementById("concessionAssignmentId").value,
        amount: document.getElementById("concessionRecordAmount").value,
        reason: document.getElementById("concessionReason").value,
      }),
    });
    const data = await res.json();
    status("concessionStatus", res.ok ? "Concession recorded." : (data.error || "Concession failed."));
    if (res.ok) {
      event.target.reset();
      await loadOverview();
    }
  });

  document.getElementById("installmentForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const res = await authFetch(`${API}/manager/finance/installments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        assignment_id: document.getElementById("installmentAssignmentId").value,
        name: document.getElementById("installmentName").value,
        amount: document.getElementById("installmentAmount").value,
        due_on: document.getElementById("installmentDueOn").value || null,
      }),
    });
    const data = await res.json();
    status("installmentStatus", res.ok ? "Installment created." : (data.error || "Installment failed."));
  });

  document.getElementById("waiverForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const assignmentId = document.getElementById("waiverAssignmentId").value;
    const res = await authFetch(`${API}/manager/finance/assignments/${encodeURIComponent(assignmentId)}/waive`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        reason: document.getElementById("waiverReason").value,
      }),
    });
    const data = await res.json();
    status("waiverStatus", res.ok ? "Fee assignment waived." : (data.error || "Waiver failed."));
    if (res.ok) {
      event.target.reset();
      await loadOverview();
    }
  });

  loadOverview().catch((error) => status("feeStatus", error.message));
})();
