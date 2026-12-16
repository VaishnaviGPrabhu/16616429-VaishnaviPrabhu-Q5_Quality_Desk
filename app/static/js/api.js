/**
 * Centralized API helper, toast notifications, confirmation modal, and formatters.
 */

let onUnauthorizedCallback = null;

export function setUnauthorizedHandler(fn) {
  onUnauthorizedCallback = fn;
}

export function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function formatTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString();
}

export function statusBadge(status) {
  const s = String(status || "UNKNOWN");
  const cls = s.toLowerCase();
  return `<span class="badge badge-${esc(cls)}">${esc(s)}</span>`;
}

export function showToast(message, type = "info") {
  const region = document.getElementById("toast-region");
  if (!region) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.innerHTML = `<span>${esc(message)}</span><button type="button" aria-label="Dismiss">&times;</button>`;
  el.querySelector("button").addEventListener("click", () => el.remove());
  region.appendChild(el);
  setTimeout(() => {
    if (el.parentNode) el.remove();
  }, 5500);
}

export function confirmAction({
  title = "Confirm Action",
  message = "Are you sure you want to continue?",
  confirmLabel = "Confirm",
  confirmClass = "btn-danger",
}) {
  return new Promise((resolve) => {
    const modal = document.getElementById("confirm-modal");
    const titleEl = document.getElementById("confirm-title");
    const msgEl = document.getElementById("confirm-message");
    const cancelBtn = document.getElementById("confirm-cancel");
    const acceptBtn = document.getElementById("confirm-accept");

    titleEl.textContent = title;
    msgEl.textContent = message;
    acceptBtn.textContent = confirmLabel;
    acceptBtn.className = `btn ${confirmClass}`;

    const cleanup = (result) => {
      modal.classList.add("hidden");
      cancelBtn.removeEventListener("click", onCancel);
      acceptBtn.removeEventListener("click", onAccept);
      modal.removeEventListener("click", onBackdrop);
      resolve(result);
    };

    const onCancel = () => cleanup(false);
    const onAccept = () => cleanup(true);
    const onBackdrop = (e) => {
      if (e.target === modal) cleanup(false);
    };

    cancelBtn.addEventListener("click", onCancel);
    acceptBtn.addEventListener("click", onAccept);
    modal.addEventListener("click", onBackdrop);
    modal.classList.remove("hidden");
    acceptBtn.focus();
  });
}

function extractErrorDetail(data, status) {
  if (!data) return `Request failed (HTTP ${status})`;
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) {
    return data.detail
      .map((item) => {
        const loc = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
        return loc ? `${loc}: ${item.msg}` : item.msg;
      })
      .join("; ");
  }
  if (data.detail && typeof data.detail === "object" && data.detail.message) {
    return data.detail.message;
  }
  return `Request failed (HTTP ${status})`;
}

export class ApiError extends Error {
  constructor(status, message, data = null) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

export async function apiRequest(
  path,
  {
    method = "GET",
    body = undefined,
    headers = {},
    handleUnauthorized = true,
  } = {}
) {
  const fetchHeaders = { ...headers };
  let payload;
  if (body !== undefined) {
    fetchHeaders["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers: fetchHeaders,
      body: payload,
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, "Network error: unable to reach the local server.");
  }

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const message = extractErrorDetail(data, response.status);
    if (response.status === 401 && handleUnauthorized && onUnauthorizedCallback) {
      onUnauthorizedCallback(message);
    }
    throw new ApiError(response.status, message, data);
  }

  return data;
}

export function hasPerm(user, perm) {
  return Boolean(user && Array.isArray(user.permissions) && user.permissions.includes(perm));
}

export function withSubmitLock(button, fn) {
  return async (...args) => {
    if (button && button.disabled) return;
    const origText = button ? button.textContent : "";
    if (button) {
      button.disabled = true;
      button.textContent = "Working...";
    }
    try {
      return await fn(...args);
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = origText;
      }
    }
  };
}
