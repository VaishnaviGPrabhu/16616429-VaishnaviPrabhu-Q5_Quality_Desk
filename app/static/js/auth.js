/**
 * Session-cookie authentication controller (login, current user, logout).
 */

import { ApiError, apiRequest } from "/static/js/api.js";

export async function fetchCurrentUser() {
  try {
    return await apiRequest("/auth/me", { handleUnauthorized: false });
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) {
      return null;
    }
    throw err;
  }
}

export function initLoginForm({ onSuccess }) {
  const form = document.getElementById("login-form");
  const nameInput = document.getElementById("login-name");
  const pinInput = document.getElementById("login-pin");
  const alertBox = document.getElementById("login-alert");
  const submitBtn = document.getElementById("login-submit");

  const showError = (msg) => {
    alertBox.textContent = msg;
    alertBox.classList.remove("hidden");
  };

  const clearError = () => {
    alertBox.textContent = "";
    alertBox.classList.add("hidden");
  };

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearError();

    const name = nameInput.value.trim();
    const pin = pinInput.value;
    if (!name) {
      showError("Please enter your operator name.");
      nameInput.focus();
      return;
    }
    if (!pin) {
      showError("Please enter your PIN.");
      pinInput.focus();
      return;
    }

    submitBtn.disabled = true;
    const prevText = submitBtn.textContent;
    submitBtn.textContent = "Signing in...";

    try {
      const user = await apiRequest("/auth/login", {
        method: "POST",
        body: { name, pin },
        handleUnauthorized: false,
      });
      pinInput.value = "";
      onSuccess(user);
    } catch (err) {
      pinInput.value = "";
      showError(err.message || "Authentication failed.");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = prevText;
    }
  });
}

export async function performLogout() {
  try {
    await apiRequest("/auth/logout", {
      method: "POST",
      handleUnauthorized: false,
    });
  } catch {
    // Clear UI session regardless of transient errors.
  }
}
