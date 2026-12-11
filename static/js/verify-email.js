import { apiPost, handleForm, showErrors } from "./api.js";

const form = document.querySelector("#verify-form");
const boxes = [...form.querySelectorAll(".otp input")];

// --- Six one-digit boxes that behave like one input ---------------------------

boxes.forEach((box, i) => {
  box.addEventListener("input", () => {
    // Usually one digit, but phone autofill and fast typing can put the whole
    // code into one box: spread the digits over this box and the ones after.
    const digits = box.value.replace(/\D/g, "");
    box.value = "";
    digits.split("").slice(0, boxes.length - i).forEach((d, j) => (boxes[i + j].value = d));
    const next = Math.min(i + Math.max(digits.length, 1), boxes.length - 1);
    if (digits) boxes[next].focus();
    if (boxes.every((b) => b.value)) form.requestSubmit();
  });
  box.addEventListener("keydown", (event) => {
    if (event.key === "Backspace" && !box.value && i > 0) boxes[i - 1].focus();
  });
  // Pasting "123456" into any box fills all six.
  box.addEventListener("paste", (event) => {
    const digits = (event.clipboardData.getData("text") || "").replace(/\D/g, "").slice(0, 6);
    if (!digits) return;
    event.preventDefault();
    digits.split("").forEach((d, j) => (boxes[j] ? (boxes[j].value = d) : null));
    boxes[Math.min(digits.length, 5)].focus();
    if (digits.length === 6) form.requestSubmit();
  });
});

handleForm(form, {
  busyText: "Verifying…",
  send: () => apiPost("/api/auth/verify-email/", { code: boxes.map((b) => b.value).join("") }),
  onSuccess: () => (window.location.href = "/app/index.html"),
  onError: () => {
    boxes.forEach((b) => (b.value = ""));
    boxes[0].focus();
  },
});

// --- Resend, with a countdown --------------------------------------------------

const wait = document.querySelector("[data-resend-wait]");
const countdown = document.querySelector("[data-countdown]");
const resend = document.querySelector("[data-resend]");
const status = document.querySelector("[data-resend-status]");
let timer;

function startCountdown(seconds) {
  clearInterval(timer);
  wait.hidden = false;
  resend.hidden = true;
  let left = seconds;
  const tick = () => {
    countdown.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    if (left-- <= 0) {
      clearInterval(timer);
      wait.hidden = true;
      resend.hidden = false;
    }
  };
  tick();
  timer = setInterval(tick, 1000);
}

startCountdown(60);

resend.addEventListener("click", async () => {
  const { ok, data } = await apiPost("/api/auth/verify-email/resend/");
  status.textContent = data.detail || "";
  status.hidden = !data.detail;
  if (data.retry_after) startCountdown(data.retry_after);
  if (!ok && !data.retry_after) showErrors(form, data);
});

// --- Log out (wrong email) -----------------------------------------------------

document.querySelectorAll("[data-logout]").forEach((link) =>
  link.addEventListener("click", async (event) => {
    event.preventDefault();
    await apiPost("/api/auth/logout/");
    window.location.href = link.href;
  }),
);
