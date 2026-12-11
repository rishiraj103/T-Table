import { apiPost, clearErrors, clearErrorsOnInput, setBusy, setupPasswordToggle, showErrors } from "./api.js";

const form = document.querySelector("#signup-form");
const password = form.elements.password;
const meter = form.querySelector(".strength");
const meterLabel = form.querySelector(".strength-label b");

setupPasswordToggle(password);
clearErrorsOnInput(form);

// A rough strength estimate to guide the user. The server's password
// validators make the real decision.
const LEVELS = ["", "Weak", "Fair", "Good", "Strong"];

function strength(value) {
  if (!value) return 0;
  let score = 0;
  if (value.length >= 8) score++;
  if (/\d/.test(value)) score++;
  if ((/[a-z]/.test(value) && /[A-Z]/.test(value)) || /[^A-Za-z0-9]/.test(value)) score++;
  if (value.length >= 12) score++;
  return Math.max(score, 1);
}

function updateMeter() {
  const level = strength(password.value);
  meter.className = `strength mt-4${level ? " s" + level : ""}`;
  meterLabel.textContent = LEVELS[level];
  meterLabel.dataset.level = level;
}

password.addEventListener("input", updateMeter);
updateMeter();

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearErrors(form);

  const button = form.querySelector('button[type="submit"]');
  setBusy(button, true, "Creating account…");

  const { ok, data } = await apiPost("/api/auth/signup/", {
    name: form.elements.name.value,
    email: form.elements.email.value,
    password: password.value,
  });

  if (ok) {
    // Signed up and logged in. Next comes email verification (step 5).
    window.location.href = "verify-email.html";
    return;
  }

  setBusy(button, false);
  showErrors(form, data);
});
