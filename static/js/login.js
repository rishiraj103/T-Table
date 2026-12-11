import { apiPost, clearErrors, clearErrorsOnInput, setBusy, setupPasswordToggle, showErrors } from "./api.js";

const form = document.querySelector("#login-form");
const resetHint = form.querySelector("[data-reset-hint]");

setupPasswordToggle(form.elements.password);
clearErrorsOnInput(form);

// Where to go after logging in. Protected pages send people here with
// ?next=/app/some-page.html; only same-site paths are accepted, so a link
// like ?next=https://evil.example can't bounce users to another website.
function nextUrl() {
  const next = new URLSearchParams(window.location.search).get("next");
  if (next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\")) {
    return next;
  }
  return "/app/index.html";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearErrors(form);
  resetHint.hidden = true;

  const button = form.querySelector('button[type="submit"]');
  setBusy(button, true, "Logging in…");

  const { ok, status, data } = await apiPost("/api/auth/login/", {
    email: form.elements.email.value,
    password: form.elements.password.value,
    remember: form.elements.remember.checked,
  });

  if (ok) {
    window.location.href = nextUrl();
    return;
  }

  setBusy(button, false);
  // Wrong credentials come back as 400 with only a "detail" message.
  resetHint.hidden = !(status === 400 && data.detail);
  showErrors(form, data);
  if (status === 400 && data.detail) form.elements.password.select();
});
