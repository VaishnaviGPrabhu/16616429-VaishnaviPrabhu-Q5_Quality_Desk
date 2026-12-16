/**
 * Application bootstrap, hash routing, shell state, and session expiry handling.
 */

import { apiRequest, hasPerm, setUnauthorizedHandler, showToast } from "/static/js/api.js";
import { fetchCurrentUser, initLoginForm, performLogout } from "/static/js/auth.js";
import { renderDashboard } from "/static/js/dashboard.js";
import { renderLots } from "/static/js/lots.js";
import { renderInspections } from "/static/js/inspections.js";
import { renderOperations } from "/static/js/operations.js";
import { renderContainment } from "/static/js/containment.js";
import { renderGenealogy } from "/static/js/genealogy.js";
import { renderDispatch } from "/static/js/dispatch.js";
import { renderAdmin } from "/static/js/admin.js";

const ROUTE_TITLES = {
  dashboard: ["Quality Desk", "Dashboard"],
  lots: ["Quality Desk / Lots", "Lot Management"],
  inspections: ["Quality Desk / Inspections", "Inspection Desk"],
  operations: ["Quality Desk / Operations", "Rework & Packing"],
  containment: ["Quality Desk / Containment", "Containment Desk"],
  genealogy: ["Quality Desk / Traceability", "Lot Genealogy"],
  dispatch: ["Quality Desk / Gate", "Dispatch Verification"],
  admin: ["Quality Desk / System", "Administration"],
};

const appState = {
  user: null,
  specs: null,
};

async function loadSpecs() {
  if (!appState.specs) {
    appState.specs = await apiRequest("/api/part-specs");
  }
  return appState.specs;
}

function showLoginScreen(reasonMessage = "") {
  appState.user = null;
  appState.specs = null;
  document.getElementById("app-shell").classList.add("hidden");
  document.getElementById("login-view").classList.remove("hidden");
  const alertBox = document.getElementById("login-alert");
  if (reasonMessage) {
    alertBox.textContent = reasonMessage;
    alertBox.classList.remove("hidden");
  } else {
    alertBox.classList.add("hidden");
  }
  document.getElementById("login-name").focus();
}

function updateUserChrome(user) {
  document.getElementById("sidebar-user-name").textContent = user.name;
  document.getElementById("sidebar-user-role").textContent = user.role;
  document.getElementById("header-user-name").textContent = user.name;
  document.getElementById("header-user-role").textContent = user.role;

  const adminNav = document.getElementById("nav-admin");
  if (hasPerm(user, "manage_api_clients")) {
    adminNav.classList.remove("hidden");
  } else {
    adminNav.classList.add("hidden");
  }
}

function closeMobileSidebar() {
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebar-backdrop").classList.add("hidden");
}

function parseRoute() {
  const raw = (window.location.hash || "#dashboard").replace(/^#/, "");
  const [section, param] = raw.split("/");
  if (ROUTE_TITLES[section]) {
    return { section, param: param || null };
  }
  return { section: "dashboard", param: null };
}

export function navigate(route) {
  window.location.hash = `#${route}`;
}

async function renderCurrentRoute() {
  if (!appState.user) return;
  const { section, param } = parseRoute();

  if (section === "admin" && !hasPerm(appState.user, "manage_api_clients")) {
    showToast("Administration is restricted to Quality Head (Vikram).", "warning");
    navigate("dashboard");
    return;
  }

  document.querySelectorAll("#sidebar-nav .nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.route === section);
  });

  const [crumbs, title] = ROUTE_TITLES[section] || ROUTE_TITLES.dashboard;
  document.getElementById("breadcrumbs").textContent = param
    ? `${crumbs} / #${param}`
    : crumbs;
  document.getElementById("page-title").textContent = title;

  const container = document.getElementById("main-content");
  container.innerHTML = `<div class="loading-box">Loading ${title}...</div>`;

  const ctx = {
    user: appState.user,
    param,
    navigate,
    getSpecs: loadSpecs,
    refreshRoute: renderCurrentRoute,
  };

  try {
    if (section === "dashboard") await renderDashboard(container, ctx);
    else if (section === "lots") await renderLots(container, ctx);
    else if (section === "inspections") await renderInspections(container, ctx);
    else if (section === "operations") await renderOperations(container, ctx);
    else if (section === "containment") await renderContainment(container, ctx);
    else if (section === "genealogy") await renderGenealogy(container, ctx);
    else if (section === "dispatch") await renderDispatch(container, ctx);
    else if (section === "admin") await renderAdmin(container, ctx);
  } catch (err) {
    if (err.status === 401) return;
    container.innerHTML = `<div class="inline-alert error">Error loading view: ${err.message || "Unexpected error"}</div>`;
  }
}

function enterApp(user) {
  appState.user = user;
  document.getElementById("login-view").classList.add("hidden");
  document.getElementById("app-shell").classList.remove("hidden");
  updateUserChrome(user);
  if (!window.location.hash) {
    window.location.hash = "#dashboard";
  }
  renderCurrentRoute();
}

async function bootstrap() {
  setUnauthorizedHandler((msg) => {
    showLoginScreen(msg || "Your session expired. Please sign in again.");
  });

  initLoginForm({
    onSuccess: (user) => {
      showToast(`Signed in as ${user.name} (${user.role}).`, "success");
      enterApp(user);
    },
  });

  document.querySelectorAll("#sidebar-nav .nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      closeMobileSidebar();
      navigate(btn.dataset.route);
    });
  });

  const handleLogout = async () => {
    await performLogout();
    closeMobileSidebar();
    showLoginScreen("");
    showToast("Signed out.", "info");
  };

  document.getElementById("sidebar-logout-btn").addEventListener("click", handleLogout);
  document.getElementById("header-logout-btn").addEventListener("click", handleLogout);

  document.getElementById("mobile-menu-btn").addEventListener("click", () => {
    document.getElementById("sidebar").classList.add("open");
    document.getElementById("sidebar-backdrop").classList.remove("hidden");
  });
  document.getElementById("sidebar-backdrop").addEventListener("click", closeMobileSidebar);

  window.addEventListener("hashchange", renderCurrentRoute);

  try {
    const user = await fetchCurrentUser();
    if (user) {
      enterApp(user);
    } else {
      showLoginScreen();
    }
  } catch (err) {
    showLoginScreen(err.message || "Unable to connect to server.");
  }
}

bootstrap();
