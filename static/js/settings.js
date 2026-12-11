// The Settings page: account, password, email, 2FA, sessions, connected
// accounts and deleting the account. The page itself is rendered with live
// data by the server; after a change we reload to show the new state.
import { api, apiPost, handleForm, showAlert } from "./api.js";

const $ = (selector) => document.querySelector(selector);
const reloadAt = (hash) => {
  window.location.hash = hash;
  window.location.reload();
};

// --- Display name -----------------------------------------------------------------

const profileForm = $("#profile-form");
handleForm(profileForm, {
  busyText: "Saving…",
  send: () => api("PATCH", "/api/auth/me/", { name: profileForm.elements.name.value }),
  onSuccess: (data) => {
    showAlert(profileForm, "Saved.", "success");
    document.querySelectorAll(".user-btn .name").forEach((el) => (el.textContent = data.user.name));
    document.querySelectorAll(".user-btn .avatar").forEach((el) => (el.textContent = data.user.initials));
  },
});

// --- Password ---------------------------------------------------------------------

const passwordForm = $("#password-form");
handleForm(passwordForm, {
  busyText: "Saving…",
  send: async () => {
    const f = passwordForm.elements;
    if (f.new_password.value !== f.confirm.value) {
      return { ok: false, data: { confirm: ["Passwords don't match."] } };
    }
    return apiPost("/api/auth/password/change/", {
      current_password: f.current_password ? f.current_password.value : "",
      new_password: f.new_password.value,
    });
  },
  onSuccess: (data) => {
    passwordForm.reset();
    showAlert(passwordForm, data.detail, "success");
  },
});

// --- Change email (two steps in one dialog) -------------------------------------------

const emailForm = $("#change-email-form");
const emailStep = (name) => {
  emailForm.querySelectorAll("[data-step]").forEach((el) => (el.hidden = el.dataset.step !== name));
  emailForm.dataset.step = name;
};
emailStep("request");
handleForm(emailForm, {
  busyText: "Working…",
  send: () => {
    const f = emailForm.elements;
    if (emailForm.dataset.step === "request") {
      return apiPost("/api/auth/email/change/", {
        email: f.email.value,
        current_password: f.current_password ? f.current_password.value : "",
      });
    }
    return apiPost("/api/auth/email/change/confirm/", { code: f.code.value });
  },
  onSuccess: (data) => {
    if (emailForm.dataset.step === "request") {
      emailForm.querySelector("[data-new-email]").textContent = data.email;
      emailStep("confirm");
      emailForm.elements.code.focus();
    } else {
      reloadAt("#account");
    }
  },
});

// --- Delete account -------------------------------------------------------------------

const deleteForm = $("#delete-account-form");
handleForm(deleteForm, {
  busyText: "Deleting…",
  send: () =>
    apiPost("/api/auth/account/delete/", {
      confirm: deleteForm.elements.confirm.value,
      current_password: deleteForm.elements.current_password ? deleteForm.elements.current_password.value : "",
    }),
  onSuccess: () => (window.location.href = "/"),
});

// --- Two-factor authentication ----------------------------------------------------------

const setupForm = $("#twofa-setup-form");
const setupStep = (name) => {
  setupForm.querySelectorAll("[data-step]").forEach((el) => (el.hidden = el.dataset.step !== name));
};
setupStep("scan");

$("[data-twofa-setup]")?.addEventListener("click", async (event) => {
  const { ok, data } = await apiPost("/api/auth/2fa/setup/");
  if (!ok) return showPageError(data.detail);
  setupForm.querySelector("[data-qr]").src = data.qr;
  setupForm.querySelector("[data-secret]").textContent = data.secret.match(/.{1,4}/g).join(" ");
  window.location.hash = "#twofa-setup"; // opens the dialog (CSS :target)
  setupForm.elements.code.focus();
});

handleForm(setupForm, {
  busyText: "Checking…",
  send: () => apiPost("/api/auth/2fa/enable/", { code: setupForm.elements.code.value }),
  onSuccess: (data) => {
    setupForm.querySelector("[data-recovery-codes]").textContent = data.recovery_codes.join("\n");
    setupStep("codes");
  },
});
setupForm.querySelector("[data-reload]").addEventListener("click", (event) => {
  event.preventDefault();
  reloadAt("#security");
});

const disableForm = $("#twofa-disable-form");
handleForm(disableForm, {
  busyText: "Turning off…",
  send: () => apiPost("/api/auth/2fa/disable/", { code: disableForm.elements.code.value }),
  onSuccess: () => reloadAt("#security"),
});

// --- Sessions and connected accounts -------------------------------------------------------

function showPageError(message) {
  const alert = $("[data-page-alert]");
  alert.querySelector("[data-page-alert-text]").textContent = message || "Something went wrong.";
  alert.hidden = false;
  alert.scrollIntoView({ block: "center" });
}

document.addEventListener("click", async (event) => {
  const revoke = event.target.closest("[data-revoke-session]");
  const others = event.target.closest("[data-logout-others]");
  const disconnect = event.target.closest("[data-disconnect]");
  let result;
  if (revoke) result = await api("DELETE", `/api/auth/sessions/${revoke.dataset.revokeSession}/`);
  else if (others) result = await apiPost("/api/auth/sessions/logout-others/");
  else if (disconnect) result = await api("DELETE", `/api/auth/social/${disconnect.dataset.disconnect}/`);
  else return;
  if (result.ok) reloadAt(disconnect ? "#connected" : "#security");
  else showPageError(result.data.detail);
});
