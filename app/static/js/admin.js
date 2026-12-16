/**
 * Administration (Vikram / QUALITY_HEAD only): provision, list, revoke scanner API clients.
 */

import {
  apiRequest,
  confirmAction,
  esc,
  formatTime,
  hasPerm,
  showToast,
  statusBadge,
  withSubmitLock,
} from "/static/js/api.js";

export async function renderAdmin(container, ctx) {
  if (!hasPerm(ctx.user, "manage_api_clients")) {
    container.innerHTML = `<div class="inline-alert error">Access denied: Administration requires Quality Head (Vikram) permissions.</div>`;
    return;
  }

  const clients = await apiRequest("/api/api-clients");

  container.innerHTML = `
    <div class="grid-2">
      <section class="card">
        <div class="card-header">
          <h3>Provision Scanner API Client</h3>
          <span class="small muted">Vikram (QUALITY_HEAD) only</span>
        </div>
        <form id="provision-client-form" class="stack-form">
          <div class="form-field">
            <label for="client-name">Client Name</label>
            <input id="client-name" type="text" required maxlength="100" placeholder="e.g. Dock-Scanner-1" />
          </div>
          <div class="form-field">
            <label for="client-scope">Scope</label>
            <select id="client-scope">
              <option value="dispatch:check">dispatch:check (Dispatch Gate Read-Only)</option>
              <option value="read:only">read:only (Non-Dispatch Scope)</option>
            </select>
          </div>
          <div>
            <button id="provision-client-btn" class="btn btn-primary" type="submit">
              Provision API Key
            </button>
          </div>
        </form>

        <div id="provision-secret-box" class="hidden" style="margin-top: 14px;"></div>
      </section>

      <section class="card">
        <div class="card-header">
          <h3>API Client Audit Events</h3>
        </div>
        <div id="client-events-region">
          <div class="empty-state">Select "Events" on any API client to inspect its provisioning and revocation log.</div>
        </div>
      </section>
    </div>

    <section class="card">
      <div class="card-header">
        <h3 id="clients-heading">Registered Scanner API Clients (${clients.length})</h3>
        <span class="small muted">Stored hashes and plaintext keys are never exposed here.</span>
      </div>
      <div id="clients-table-region">
      ${
        clients.length === 0
          ? `<div class="empty-state">No scanner API clients provisioned yet.</div>`
          : `<div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Name</th>
                    <th>Scope</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>Revoked At</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  ${clients
                    .map(
                      (c) => `
                      <tr>
                        <td class="mono">#${c.id}</td>
                        <td class="strong">${esc(c.name)}</td>
                        <td class="mono">${esc(c.scope)}</td>
                        <td>${statusBadge(c.active && !c.revoked_at ? "ACTIVE" : "REVOKED")}</td>
                        <td class="small muted">${esc(formatTime(c.created_at))}</td>
                        <td class="small muted">${c.revoked_at ? esc(formatTime(c.revoked_at)) : "—"}</td>
                        <td>
                          <div class="btn-group">
                            <button class="btn btn-outline btn-sm" data-client-events="${c.id}" data-client-name="${esc(c.name)}" type="button">Events</button>
                            ${
                              c.active && !c.revoked_at
                                ? `<button class="btn btn-danger btn-sm" data-client-revoke="${c.id}" data-client-name="${esc(c.name)}" type="button">Revoke</button>`
                                : ""
                            }
                          </div>
                        </td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
      }
      </div>
    </section>
  `;

  const provisionForm = document.getElementById("provision-client-form");
  const provisionBtn = document.getElementById("provision-client-btn");
  const secretBox = document.getElementById("provision-secret-box");

  provisionForm.addEventListener(
    "submit",
    withSubmitLock(provisionBtn, async (e) => {
      e.preventDefault();
      const name = document.getElementById("client-name").value.trim();
      const scope = document.getElementById("client-scope").value;
      if (!name) {
        showToast("Client name is required.", "error");
        return;
      }

      try {
        const res = await apiRequest("/api/api-clients", {
          method: "POST",
          body: { name, scope },
        });
        showToast(`Provisioned API client ${res.client.name}.`, "success");
        secretBox.classList.remove("hidden");
        secretBox.innerHTML = `
          <div class="secret-reveal">
            <strong>One-Time Plaintext API Key for ${esc(res.client.name)}</strong>
            <div class="small muted">Copy this key now. Only its SHA-256 hash is stored and this plaintext key cannot be retrieved again.</div>
            <div class="secret-code-row">
              <code id="generated-api-key">${esc(res.api_key)}</code>
              <button id="copy-api-key-btn" class="btn btn-primary btn-sm" type="button">Copy Key</button>
            </div>
          </div>
        `;
        document.getElementById("copy-api-key-btn").addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(res.api_key);
            showToast("API key copied to clipboard.", "success");
          } catch {
            showToast("Copy from the code box above.", "info");
          }
        });
        // Refresh table below without wiping the one-time secret box.
        const updatedClients = await apiRequest("/api/api-clients");
        const heading = document.getElementById("clients-heading");
        if (heading) {
          heading.textContent = `Registered Scanner API Clients (${updatedClients.length})`;
        }
        const tableRegion = document.getElementById("clients-table-region");
        if (tableRegion) {
          tableRegion.innerHTML = `<div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th><th>Name</th><th>Scope</th><th>Status</th><th>Created</th><th>Revoked At</th><th>Actions</th>
                </tr>
              </thead>
              <tbody>
                ${updatedClients
                  .map(
                    (c) => `
                    <tr>
                      <td class="mono">#${c.id}</td>
                      <td class="strong">${esc(c.name)}</td>
                      <td class="mono">${esc(c.scope)}</td>
                      <td>${statusBadge(c.active && !c.revoked_at ? "ACTIVE" : "REVOKED")}</td>
                      <td class="small muted">${esc(formatTime(c.created_at))}</td>
                      <td class="small muted">${c.revoked_at ? esc(formatTime(c.revoked_at)) : "—"}</td>
                      <td>
                        <div class="btn-group">
                          <button class="btn btn-outline btn-sm" data-client-events="${c.id}" data-client-name="${esc(c.name)}" type="button">Events</button>
                          ${
                            c.active && !c.revoked_at
                              ? `<button class="btn btn-danger btn-sm" data-client-revoke="${c.id}" data-client-name="${esc(c.name)}" type="button">Revoke</button>`
                              : ""
                          }
                        </div>
                      </td>
                    </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>`;
          wireClientRowButtons(container, ctx);
        }
        provisionForm.reset();
      } catch (err) {
        showToast(err.message, "error");
      }
    })
  );

  wireClientRowButtons(container, ctx);
}

function wireClientRowButtons(container, ctx) {
  container.querySelectorAll("[data-client-events]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.clientEvents;
      const name = btn.dataset.clientName;
      const region = document.getElementById("client-events-region");
      region.innerHTML = `<div class="loading-box">Loading events for ${esc(name)}...</div>`;
      try {
        const events = await apiRequest(`/api/api-clients/${id}/events`);
        region.innerHTML =
          events.length === 0
            ? `<div class="empty-state">No events found.</div>`
            : `<div class="table-wrap">
                <table>
                  <thead><tr><th>Time</th><th>Event</th><th>Actor</th><th>Details</th></tr></thead>
                  <tbody>
                    ${events
                      .map(
                        (ev) => `
                        <tr>
                          <td class="small muted">${esc(formatTime(ev.created_at))}</td>
                          <td>${statusBadge(ev.event_type === "REVOKED" ? "REVOKED" : "ACTIVE")}</td>
                          <td>${esc(ev.actor_name || "System")}</td>
                          <td class="mono small">${esc(JSON.stringify(ev.details))}</td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`;
      } catch (err) {
        region.innerHTML = `<div class="inline-alert error">${esc(err.message)}</div>`;
      }
    });
  });

  container.querySelectorAll("[data-client-revoke]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.clientRevoke;
      const name = btn.dataset.clientName;
      const reasonInput = window.prompt(
        `Optional revocation reason for ${name} (#${id}):`
      );
      if (reasonInput === null) return;
      const ok = await confirmAction({
        title: "Revoke Scanner API Key",
        message: `Revoke ${name} (#${id})? Any scanner using this key will immediately lose access.`,
        confirmLabel: "Revoke Key",
        confirmClass: "btn-danger",
      });
      if (!ok) return;
      try {
        await apiRequest(`/api/api-clients/${id}/revoke`, {
          method: "POST",
          body: { reason: reasonInput.trim() || null },
        });
        showToast(`Revoked API client ${name}.`, "warning");
        await ctx.refreshRoute();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}
