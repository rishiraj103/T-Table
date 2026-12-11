// Loaded on every signed-in app page (templates/app/*.html).
import { apiPost } from "./api.js";

// "Log out" menu items carry data-logout. Logging out is a POST so other
// websites can't trigger it; the link's href stays as a fallback.
document.addEventListener("click", async (event) => {
  const link = event.target.closest("[data-logout]");
  if (!link) return;
  event.preventDefault();
  await apiPost("/api/auth/logout/", {});
  window.location.href = "/auth/login.html";
});
