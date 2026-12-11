import { apiPost } from "./api.js";

// Set by the forgot-password page (kind "reset") or the login page (kind "magic").
const saved = JSON.parse(sessionStorage.getItem("checkEmail") || "null");
const ENDPOINTS = { reset: "/api/auth/password/forgot/", magic: "/api/auth/magic-link/" };
const WHAT = { reset: "a link to reset your password", magic: "a link to log in" };

const resend = document.querySelector("[data-resend]");
const status = document.querySelector("[data-resend-status]");

if (saved) {
  document.querySelector("[data-email]").textContent = saved.email;
  document.querySelector("[data-what]").textContent = WHAT[saved.kind] || "a link";
} else {
  resend.closest("p").hidden = true; // nothing to resend without an address
}

resend.addEventListener("click", async () => {
  const { data } = await apiPost(ENDPOINTS[saved.kind], { email: saved.email });
  status.textContent = data.detail || "Sent again.";
  status.hidden = false;
});
