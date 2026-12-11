import { apiPost, clearErrors, handleForm, safeNext, setBusy, setupPasswordToggle, showErrors } from "./api.js";

const form = document.querySelector("#login-form");
const mfaForm = document.querySelector("#mfa-form");
const resetHint = form.querySelector("[data-reset-hint]");

setupPasswordToggle(form.elements.password);

// After a correct password, accounts with 2FA need a code before they're in.
// Google/GitHub/magic-link logins land here with ?mfa=1 for the same reason.
function showMfaStep() {
  document.querySelectorAll(".oauth-stack, .divider-text, #login-form, .auth-switch").forEach((el) => (el.hidden = true));
  document.querySelector(".auth-head h1").textContent = "Two-factor authentication";
  document.querySelector(".auth-head p").textContent = "One more step to keep your account safe.";
  mfaForm.hidden = false;
  mfaForm.elements.code.focus();
}

if (new URLSearchParams(window.location.search).get("mfa") === "1") showMfaStep();

handleForm(form, {
  busyText: "Logging in…",
  send: () => {
    resetHint.hidden = true;
    return apiPost("/api/auth/login/", {
      email: form.elements.email.value,
      password: form.elements.password.value,
      remember: form.elements.remember.checked,
    });
  },
  onSuccess: (data) => {
    if (data.mfa_required) return showMfaStep();
    // Unverified accounts are sent on to verify-email by the server.
    window.location.href = safeNext();
  },
  onError: (data, { status }) => {
    // Wrong credentials: offer the reset link and select the password to retype.
    if (status === 400 && data.detail) {
      resetHint.hidden = false;
      form.elements.password.select();
    }
  },
});

handleForm(mfaForm, {
  busyText: "Verifying…",
  send: () => apiPost("/api/auth/login/2fa/", { code: mfaForm.elements.code.value }),
  onSuccess: () => (window.location.href = safeNext()),
});

// "Email me a magic link instead" uses the email typed above.
document.querySelector("[data-magic-link]").addEventListener("click", async (event) => {
  clearErrors(form);
  const email = form.elements.email;
  if (!email.value || !email.checkValidity()) {
    showErrors(form, { email: ["Enter your email first, then we'll send you a link."] });
    return;
  }
  setBusy(event.currentTarget, true, "Sending…");
  const { ok, data } = await apiPost("/api/auth/magic-link/", { email: email.value });
  setBusy(event.currentTarget, false);
  if (!ok) return showErrors(form, data);
  // Pass the address to the next page in sessionStorage rather than the URL,
  // so it doesn't end up in browser history or server logs.
  sessionStorage.setItem("checkEmail", JSON.stringify({ email: email.value, kind: "magic" }));
  window.location.href = "check-email.html";
});
