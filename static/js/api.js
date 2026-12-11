// Small helpers shared by every page that talks to the API.

export function getCookie(name) {
  const match = document.cookie.split("; ").find((row) => row.startsWith(name + "="));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

// Call the API with JSON. Resolves to { ok, status, data } and never throws
// for HTTP errors, so callers can show the server's error messages.
export async function api(method, url, body) {
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: {
        "Content-Type": "application/json",
        // Django checks this header against the csrftoken cookie. The cookie
        // is read fresh each time because Django rotates it at login.
        "X-CSRFToken": getCookie("csrftoken") || "",
      },
      credentials: "same-origin", // send and receive the session cookie
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, data: { detail: "Can't reach the server. Check your connection and try again." } };
  }
  let data = {};
  try {
    data = await response.json();
  } catch {
    // e.g. a 204 with no body, or a 500 error page that isn't JSON
  }
  if (response.status >= 500 && !data.detail) {
    data = { detail: "Something went wrong on our side. Try again." };
  }
  return { ok: response.ok, status: response.status, data };
}

export const apiPost = (url, body = {}) => api("POST", url, body);

const ERROR_ICON =
  '<svg class="icon icon-sm" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/></svg>';

export function clearErrors(form) {
  form.querySelectorAll(".field-error[data-generated]").forEach((el) => el.remove());
  form.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
  const alert = form.querySelector("[data-form-alert]");
  if (alert) alert.hidden = true;
}

// Show a message in the form's alert box. kind: "error" or "success".
export function showAlert(form, message, kind = "error") {
  const alert = form.querySelector("[data-form-alert]");
  if (!alert) return;
  alert.classList.toggle("alert-error", kind === "error");
  alert.classList.toggle("alert-success", kind === "success");
  alert.querySelector("[data-form-alert-text]").textContent = message;
  alert.hidden = false;
}

// Show DRF's validation errors: {"email": ["..."], "detail": "..."}.
// Errors for a named input appear under it; anything else goes in the alert.
export function showErrors(form, errors) {
  const general = [];
  for (const [field, messages] of Object.entries(errors || {})) {
    if (field === "retry_after") continue;
    const list = Array.isArray(messages) ? messages : [messages];
    const input = form.elements[field];
    if (input && input.closest && input.closest(".field")) {
      input.classList.add("is-invalid");
      const span = document.createElement("span");
      span.className = "field-error";
      span.dataset.generated = "";
      span.innerHTML = ERROR_ICON;
      span.append(list.join(" "));
      input.closest(".field").append(span);
    } else {
      general.push(...list);
    }
  }
  if (general.length) showAlert(form, general.join(" "));
  const firstInvalid = form.querySelector(".is-invalid");
  if (firstInvalid) firstInvalid.focus();
}

// Remove a field's error as soon as the user edits that field.
export function clearErrorsOnInput(form) {
  form.addEventListener("input", (event) => {
    const input = event.target;
    if (!input.classList.contains("is-invalid")) return;
    input.classList.remove("is-invalid");
    input.closest(".field")?.querySelector(".field-error[data-generated]")?.remove();
  });
}

export function setBusy(button, busy, busyText) {
  if (!button) return;
  if (busy) {
    button.dataset.label = button.textContent;
    button.textContent = busyText;
    button.disabled = true;
  } else {
    button.textContent = button.dataset.label || button.textContent;
    button.disabled = false;
  }
}

// Wire up a password field's eye button to show / hide the password.
export function setupPasswordToggle(input) {
  const toggle = input.parentElement.querySelector(".input-suffix");
  if (!toggle) return;
  toggle.addEventListener("click", () => {
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
}

// Only same-site paths, so ?next=https://evil.example can't bounce users away.
export function safeNext(fallback = "/app/index.html") {
  const next = new URLSearchParams(window.location.search).get("next");
  if (next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\")) return next;
  return fallback;
}

// Submit handler boilerplate: clear errors, disable the button, call `send`,
// then either run `onSuccess` or show the errors.
export function handleForm(form, { busyText, send, onSuccess, onError }) {
  clearErrorsOnInput(form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearErrors(form);
    const button = form.querySelector('button[type="submit"]:not([hidden])') || document.querySelector(`button[form="${form.id}"]`);
    setBusy(button, true, busyText);
    const result = await send();
    setBusy(button, false);
    if (result.ok) {
      await onSuccess(result.data, result);
    } else {
      showErrors(form, result.data);
      onError?.(result.data, result);
    }
  });
}
