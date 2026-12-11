// Loaded on every signed-in app page (templates/app/*.html).
import { apiPost } from "./api.js";

// "Log out" menu items carry data-logout. Logging out is a POST so other
// websites can't trigger it; the link's href stays as a fallback.
document.addEventListener("click", async (event) => {
  const link = event.target.closest("[data-logout]");
  if (!link) return;
  event.preventDefault();
  await apiPost("/api/auth/logout/");
  window.location.href = "/auth/login.html";
});

// "Good morning / afternoon / evening", by the visitor's own clock. The server
// doesn't know their time zone, so this is done in the browser.
const greeting = document.querySelector("[data-greeting]");
if (greeting) {
  const hour = new Date().getHours();
  greeting.textContent = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}
