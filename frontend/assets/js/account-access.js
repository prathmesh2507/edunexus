(() => {
  const api = window.API_BASE || window.location.origin;
  const params = new URLSearchParams(window.location.hash.slice(1));
  const token = params.get("token");
  const purpose = params.get("purpose");
  window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}`);

  const title = document.getElementById("actionTitle");
  const description = document.getElementById("actionDescription");
  const message = document.getElementById("actionMessage");
  const passwordForm = document.getElementById("passwordForm");
  const verifyButton = document.getElementById("verifyButton");
  const submitUrl = {
    activation: "/auth/account/activate",
    email_verification: "/auth/email-verification/confirm",
    password_reset: "/auth/password-reset/confirm",
  }[purpose];

  if (!token || !submitUrl) {
    message.textContent = "This link is invalid or incomplete. Request a new email and try again.";
    return;
  }

  const verifyOnly = purpose === "email_verification";
  title.textContent = purpose === "activation"
    ? "Activate your account"
    : verifyOnly ? "Verify your email" : "Reset your password";
  description.textContent = verifyOnly
    ? "Confirm that you control this email address."
    : "Choose a new password with at least 12 characters.";
  if (verifyOnly) verifyButton.hidden = false;
  else passwordForm.hidden = false;

  async function submit(payload) {
    message.textContent = "Please wait...";
    const response = await fetch(`${api}${submitUrl}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ token, ...payload }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.msg || result.error || "The link could not be used.");
    message.textContent = result.msg || "Your request is complete. You can now sign in.";
    passwordForm.hidden = true;
    verifyButton.hidden = true;
  }

  verifyButton.addEventListener("click", async () => {
    try {
      await submit({});
    } catch (error) {
      message.textContent = error.message;
    }
  });

  passwordForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const password = document.getElementById("newPassword").value;
    const confirmation = document.getElementById("confirmPassword").value;
    if (password !== confirmation) {
      message.textContent = "The passwords do not match.";
      return;
    }
    try {
      await submit({ password });
    } catch (error) {
      message.textContent = error.message;
    }
  });
})();
