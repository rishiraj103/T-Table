import { apiPost, handleForm, setupPasswordToggle, showErrors } from "./api.js";

const form = document.querySelector("#reset-form");
const params = new URLSearchParams(window.location.search);
const link = { uid: params.get("uid") || "", token: params.get("token") || "" };

setupPasswordToggle(form.elements.password);

// The reset link's token is a secret. Take it out of the address bar (and so
// out of history and any Referer header) now that we have it in memory.
history.replaceState(null, "", window.location.pathname);

function showLinkError() {
  form.hidden = true;
  document.querySelector("[data-link-error]").hidden = false;
}

// Check the link first, so nobody types a new password into a dead link.
const check = await apiPost("/api/auth/password/reset/check/", link);
if (check.ok) document.querySelector("[data-email]").textContent = check.data.email;
else showLinkError();

// The tick list under the password updates as you type.
const reqs = [...form.querySelectorAll(".req")];
const rules = [(v) => v.length >= 8, (v) => /\d/.test(v), (v) => /[^A-Za-z0-9]/.test(v)];
form.elements.password.addEventListener("input", () => {
  const value = form.elements.password.value;
  reqs.forEach((req, i) => req.classList.toggle("ok", rules[i](value)));
});

handleForm(form, {
  busyText: "Saving…",
  send: async () => {
    if (form.elements.password.value !== form.elements.confirm.value) {
      return { ok: false, data: { confirm: ["Passwords don't match."] } };
    }
    return apiPost("/api/auth/password/reset/", { ...link, password: form.elements.password.value });
  },
  onSuccess: () => (window.location.href = "reset-success.html"),
  onError: (data) => {
    if (data.detail) showLinkError();
  },
});
