// Small helpers shared by every page that talks to the API.

export function getCookie(name) {
  const match = document.cookie.split("; ").find((row) => row.startsWith(name + "="));
  return match ? decodeURIComponent(match.split("=")[1]) : null;
}

// POST JSON to the API. Resolves to { ok, status, data } and never throws for
// HTTP errors, so callers can show the server's error messages.
export async function apiPost(url, body) {
  let response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        // Django checks this header against the csrftoken cookie.
        "X-CSRFToken": getCookie("csrftoken") || "",
      },
      credentials: "same-origin", // send and receive the session cookie
      body: JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, data: { detail: "Can't reach the server. Check your connection and try again." } };
  }
  let data = {};
  try {
    data = await response.json();
  } catch {
    // e.g. a 500 error page that isn't JSON
  }
  return { ok: response.ok, status: response.status, data };
}

const ERROR_ICON =
  '<svg class="icon icon-sm" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/></svg>';

export function clearErrors(form) {
  form.querySelectorAll(".field-error[data-generated]").forEach((el) => el.remove());
  form.querySelectorAll(".is-invalid").forEach((el) => el.classList.remove("is-invalid"));
  const alert = form.querySelector("[data-form-alert]");
  if (alert) alert.hidden = true;
}

// Show DRF's validation errors: {"email": ["..."], "detail": "..."}.
// Errors for a named input appear under it; anything else goes in the alert.
export function showErrors(form, errors) {
  const general = [];
  for (const [field, messages] of Object.entries(errors || {})) {
    const list = Array.isArray(messages) ? messages : [messages];
    const input = form.elements[field];
    if (input && input.closest) {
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
  const alert = form.querySelector("[data-form-alert]");
  if (alert && general.length) {
    alert.querySelector("[data-form-alert-text]").textContent = general.join(" ");
    alert.hidden = false;
  }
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
