import { apiPost } from "./api.js";

const token = new URLSearchParams(window.location.search).get("token") || "";
// Remove the secret token from the address bar and history straight away.
history.replaceState(null, "", window.location.pathname);

const { ok, data } = await apiPost("/api/auth/magic-link/login/", { token });
if (ok) {
  window.location.href = data.mfa_required ? "/auth/login.html?mfa=1" : "/app/index.html";
} else {
  document.querySelector('[data-state="loading"]').hidden = true;
  document.querySelector('[data-state="error"]').hidden = false;
  if (data.detail) document.querySelector("[data-error-text]").textContent = data.detail;
}
