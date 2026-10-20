const setupForm = document.getElementById("mfaSetupForm");
const confirmForm = document.getElementById("mfaConfirmForm");
const details = document.getElementById("mfaDetails");
const message = document.getElementById("message");
let account = null;

setupForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  message.textContent = "";
  const form = new FormData(setupForm);
  account = {
    email: form.get("email"),
    password: form.get("password"),
  };
  try {
    const response = await fetch("/auth/mfa/setup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...account,
        totp_code: form.get("totp_code"),
        recovery_code: form.get("recovery_code"),
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      message.textContent = result.error || "MFA setup could not be started.";
      return;
    }
    document.getElementById("secret").textContent = result.secret;
    document.getElementById("uri").textContent = result.otpauth_uri;
    document.getElementById("recoveryCodes").textContent = result.recovery_codes.join("\n");
    setupForm.hidden = true;
    details.hidden = false;
  } catch {
    message.textContent = "The institution could not be reached. Try again later.";
  }
});

confirmForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!account) return;
  message.textContent = "";
  try {
    const response = await fetch("/auth/mfa/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        ...account,
        totp_code: new FormData(confirmForm).get("totp_code"),
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      message.textContent = result.error || "MFA could not be confirmed.";
      return;
    }
    account.password = "";
    document.getElementById("password").value = "";
    confirmForm.hidden = true;
    message.textContent = "MFA is active. Continue to sign in.";
  } catch {
    message.textContent = "The institution could not be reached. Try again later.";
  }
});
