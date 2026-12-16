/**
 * Dispatch Verification: safe interface to GET /dispatch/check/{lot_id} using an ephemeral
 * in-memory X-API-Key (never stored in HTML, JS, env exposed to browser, or web storage).
 */

import {
  apiRequest,
  esc,
  formatTime,
  showToast,
  withSubmitLock,
} from "/static/js/api.js";

export async function renderDispatch(container) {
  const lots = await apiRequest("/api/lots");

  container.innerHTML = `
    <div class="inline-alert info">
      <strong>Security Boundary:</strong> The <code>GET /dispatch/check/{lot_id}</code> gate authenticates external dock scanners via <code>X-API-Key</code> (scope <code>dispatch:check</code>), not human browser sessions. No scanner API key is embedded in or persisted by the browser. To verify a lot from this screen, paste a scanner key into the ephemeral in-memory field below (Vikram can provision one in Administration).
    </div>

    <div class="split-layout">
      <section class="card">
        <div class="card-header">
          <h3>Run Dispatch Check</h3>
        </div>
        <form id="dispatch-check-form" class="stack-form">
          <div class="form-field">
            <label for="dispatch-lot-picker">Quick-Pick Existing Lot (optional)</label>
            <select id="dispatch-lot-picker">
              <option value="">-- Enter manually or select a lot --</option>
              ${lots
                .map(
                  (l) => `
                  <option value="${esc(l.id)}">
                    #${l.id} &middot; ${esc(l.lot_code)} (${esc(l.lot_type)}, ${esc(l.quality_status)}, packed=${l.packed_good_qty})
                  </option>`
                )
                .join("")}
            </select>
          </div>

          <div class="form-field">
            <label for="dispatch-lot-input">Lot ID or Lot Code</label>
            <input id="dispatch-lot-input" type="text" required placeholder="e.g. 12 or L-100-G1" />
          </div>

          <div class="form-field">
            <label for="dispatch-api-key">Scanner X-API-Key (in-memory only)</label>
            <input
              id="dispatch-api-key"
              type="password"
              autocomplete="off"
              required
              placeholder="Paste qd_scan_... key"
            />
          </div>

          <div class="btn-group">
            <button id="dispatch-check-btn" class="btn btn-primary" type="submit">
              Verify Dispatch Eligibility
            </button>
            <button id="dispatch-clear-key-btn" class="btn btn-outline" type="button">
              Clear Key
            </button>
          </div>
        </form>
      </section>

      <section class="card">
        <div class="card-header">
          <h3>Gate Response</h3>
          <span class="small muted">Strictly read-only &middot; Fail-closed</span>
        </div>
        <div id="dispatch-result-region">
          <div class="empty-state">Submit a lot ID and scanner API key to run the fail-closed check.</div>
        </div>
      </section>
    </div>
  `;

  const picker = document.getElementById("dispatch-lot-picker");
  const lotInput = document.getElementById("dispatch-lot-input");
  const keyInput = document.getElementById("dispatch-api-key");
  const resultRegion = document.getElementById("dispatch-result-region");
  const submitBtn = document.getElementById("dispatch-check-btn");

  picker.addEventListener("change", () => {
    if (picker.value) lotInput.value = picker.value;
  });

  document.getElementById("dispatch-clear-key-btn").addEventListener("click", () => {
    keyInput.value = "";
    showToast("Cleared in-memory API key field.", "info");
  });

  document.getElementById("dispatch-check-form").addEventListener(
    "submit",
    withSubmitLock(submitBtn, async (e) => {
      e.preventDefault();
      const lotId = lotInput.value.trim();
      const apiKey = keyInput.value.trim();
      if (!lotId || !apiKey) {
        showToast("Both Lot ID/Code and X-API-Key are required.", "error");
        return;
      }

      try {
        const res = await apiRequest(
          `/dispatch/check/${encodeURIComponent(lotId)}`,
          {
            headers: { "X-API-Key": apiKey },
            handleUnauthorized: false,
          }
        );

        const verdictClass = res.allowed ? "allowed" : "denied";
        const verdictText = res.allowed ? "ALLOWED" : "DENIED";
        resultRegion.innerHTML = `
          <div class="dispatch-result ${verdictClass}">
            <div class="dispatch-verdict">${verdictText}</div>
            <p style="margin-top: 8px;"><strong>Reason:</strong> ${esc(res.reason)}</p>
            <div class="bucket-grid" style="margin-top: 14px;">
              <div class="bucket-tile">
                <div class="label">Lot ID</div>
                <div class="val">${esc(res.lot_id ?? "—")}</div>
              </div>
              <div class="bucket-tile">
                <div class="label">Lot Code</div>
                <div class="val" style="font-size:14px;">${esc(res.lot_code || "—")}</div>
              </div>
              <div class="bucket-tile">
                <div class="label">Dispatchable Qty</div>
                <div class="val">${res.dispatchable_qty}</div>
              </div>
              <div class="bucket-tile">
                <div class="label">Released Qty</div>
                <div class="val">${res.released_good_qty}</div>
              </div>
            </div>
            ${
              res.blocking_conditions && res.blocking_conditions.length > 0
                ? `<div style="margin-top: 12px;">
                    <div class="small strong">Blocking Conditions:</div>
                    <div class="btn-group" style="margin-top: 6px;">
                      ${res.blocking_conditions
                        .map((c) => `<span class="badge badge-scrap">${esc(c)}</span>`)
                        .join("")}
                    </div>
                  </div>`
                : ""
            }
            <div class="small muted" style="margin-top: 10px;">Checked at: ${esc(formatTime(res.checked_at))}</div>
          </div>
        `;
      } catch (err) {
        resultRegion.innerHTML = `
          <div class="dispatch-result denied">
            <div class="dispatch-verdict">DENIED (HTTP ${err.status || "ERROR"})</div>
            <p style="margin-top: 8px;"><strong>Fail-Closed Response:</strong> ${esc(err.message)}</p>
          </div>
        `;
      }
    })
  );
}
