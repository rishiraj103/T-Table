import { apiPost, handleForm } from "./api.js";

const form = document.querySelector("#forgot-form");

handleForm(form, {
  busyText: "Sending…",
  send: () => apiPost("/api/auth/password/forgot/", { email: form.elements.email.value }),
  onSuccess: () => {
    // The next page shows the address; sessionStorage keeps it out of the URL.
    sessionStorage.setItem("checkEmail", JSON.stringify({ email: form.elements.email.value, kind: "reset" }));
    window.location.href = "check-email.html";
  },
});
