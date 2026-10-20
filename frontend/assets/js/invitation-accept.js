const invitationForm = document.getElementById("invitationForm");
const invitationMessage = document.getElementById("invitationMessage");
const loginLink = document.getElementById("loginLink");
const mfaEnrollment = document.getElementById("mfaEnrollment");
const mfaConfirmForm = document.getElementById("mfaConfirmForm");
let invitationToken = new URLSearchParams(window.location.hash.slice(1)).get("token");
let managerEmail = "";
let managerPassword = "";

window.history.replaceState(null, document.title, window.location.pathname);

invitationForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  invitationMessage.textContent = "";
  if (!invitationToken) {
    invitationMessage.textContent = "This invitation link is missing or invalid.";
    return;
  }

  const form = new FormData(invitationForm);
  const button = invitationForm.querySelector("button[type='submit']");
  button.disabled = true;
  try {
    const response = await fetch("/auth/invitations/accept", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        invitation: invitationToken,
        full_name: form.get("full_name"),
        password: form.get("password"),
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      invitationMessage.textContent = result.error || "The invitation could not be accepted.";
      return;
    }
    managerEmail = result.email;
    managerPassword = form.get("password");
    invitationToken = null;
    invitationForm.hidden = true;
    document.getElementById("mfaSecret").textContent = result.mfa_setup.secret;
    document.getElementById("mfaUri").textContent = result.mfa_setup.otpauth_uri;
    document.getElementById("recoveryCodes").textContent =
      result.mfa_setup.recovery_codes.join("\n");
    mfaEnrollment.hidden = false;
    invitationMessage.textContent = "Account created. Finish MFA enrollment to continue.";
  } catch {
    invitationMessage.textContent = "The institution could not be reached. Try again later.";
  } finally {
    button.disabled = false;
  }
});

mfaConfirmForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  invitationMessage.textContent = "";
  const submitButton = mfaConfirmForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  try {
    const response = await fetch("/auth/mfa/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: managerEmail,
        password: managerPassword,
        totp_code: new FormData(mfaConfirmForm).get("totp_code"),
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      invitationMessage.textContent = result.error || "MFA enrollment could not be confirmed.";
      return;
    }
    managerPassword = "";
    mfaConfirmForm.hidden = true;
    invitationMessage.textContent = "Manager account and MFA are ready.";
    loginLink.hidden = false;
  } catch {
    invitationMessage.textContent = "The institution could not be reached. Try again later.";
  } finally {
    submitButton.disabled = false;
  }
});
