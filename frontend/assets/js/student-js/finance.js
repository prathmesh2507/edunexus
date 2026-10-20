document.addEventListener("DOMContentLoaded", async () => {
  const status = document.getElementById("financeStatus");
  const tbody = document.getElementById("studentFinanceRows");
  try {
    const res = await authFetch(`${API}/student/finance/account`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to load fee account");
    tbody.replaceChildren();
    for (const account of data.accounts || []) {
      const row = document.createElement("tr");
      for (const value of [
        account.fee_name,
        account.payable_amount,
        account.paid_amount,
        account.outstanding_amount,
        account.due_on || "-",
        account.status,
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      }
      tbody.appendChild(row);
    }
    status.textContent = data.accounts && data.accounts.length
      ? ""
      : "No fees are assigned.";

    const [paymentRes, installmentRes] = await Promise.all([
      authFetch(`${API}/student/finance/payments`),
      authFetch(`${API}/student/finance/installments`),
    ]);
    const paymentData = await paymentRes.json();
    const installmentData = await installmentRes.json();

    const paymentBody = document.getElementById("studentPaymentRows");
    paymentBody.replaceChildren();
    for (const payment of paymentData.payments || []) {
      const row = document.createElement("tr");
      for (const value of [
        payment.payment_id,
        payment.amount,
        payment.method,
        payment.reference || "-",
        payment.received_at,
        "Manual record",
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      }
      paymentBody.appendChild(row);
    }

    const installmentBody = document.getElementById("studentInstallmentRows");
    installmentBody.replaceChildren();
    for (const installment of installmentData.installments || []) {
      const row = document.createElement("tr");
      for (const value of [
        installment.name,
        installment.amount,
        installment.due_on || "-",
        installment.status,
      ]) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      }
      installmentBody.appendChild(row);
    }
  } catch (error) {
    status.textContent = error.message || "Failed to load fee account";
  }
});
