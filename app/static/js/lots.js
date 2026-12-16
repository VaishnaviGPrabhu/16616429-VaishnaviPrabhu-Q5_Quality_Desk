/**
 * Lot Management: Create Lot, search/filter list, and full 6-bucket detail + event log.
 */

import {
  apiRequest,
  esc,
  formatTime,
  hasPerm,
  showToast,
  statusBadge,
  withSubmitLock,
} from "/static/js/api.js";

const lotFilters = {
  lot_code: "",
  part_number: "",
  lot_type: "",
  status: "",
};

function renderConservationBadge(lot) {
  const bucketSum =
    lot.uninspected_qty +
    lot.available_pass_qty +
    lot.packed_good_qty +
    lot.released_good_qty +
    lot.rework_qty +
    lot.scrap_qty;
  const valid =
    bucketSum === lot.total_qty &&
    [
      lot.total_qty,
      lot.uninspected_qty,
      lot.available_pass_qty,
      lot.packed_good_qty,
      lot.released_good_qty,
      lot.rework_qty,
      lot.scrap_qty,
    ].every((n) => n >= 0);
  return valid
    ? `<span class="badge badge-pass">CONSERVED (${bucketSum} = ${lot.total_qty})</span>`
    : `<span class="badge badge-scrap">CONSERVATION MISMATCH</span>`;
}

async function renderLotDetail(container, ctx, lotId) {
  const [lot, events, genealogy] = await Promise.all([
    apiRequest(`/api/lots/${lotId}`),
    apiRequest(`/api/lots/${lotId}/events`),
    apiRequest(`/api/lots/${lotId}/genealogy`),
  ]);

  container.innerHTML = `
    <div class="card">
      <div class="card-header">
        <div>
          <h3>Lot <span class="mono">${esc(lot.lot_code)}</span> (ID #${lot.id})</h3>
          <p class="small muted">
            Part <span class="mono">${esc(lot.part_number)}</span> &middot;
            Type <span class="mono">${esc(lot.lot_type)}</span> &middot;
            Rework Cycle <span class="mono">${lot.rework_cycle}</span>
          </p>
        </div>
        <div class="btn-group">
          ${statusBadge(lot.quality_status)}
          ${renderConservationBadge(lot)}
          <button class="btn btn-outline btn-sm" id="back-to-lots" type="button">Back to Lots</button>
        </div>
      </div>

      ${
        lot.quarantine_reason
          ? `<div class="inline-alert error"><strong>Quarantine Reason:</strong> ${esc(lot.quarantine_reason)}</div>`
          : ""
      }

      <div class="bucket-grid">
        <div class="bucket-tile">
          <div class="label">Total Qty</div>
          <div class="val">${lot.total_qty}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Uninspected</div>
          <div class="val">${lot.uninspected_qty}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Available PASS</div>
          <div class="val">${lot.available_pass_qty}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Packed Good</div>
          <div class="val">${lot.packed_good_qty}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Released Good</div>
          <div class="val">${lot.released_good_qty}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Rework</div>
          <div class="val">${lot.rework_qty}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Scrap</div>
          <div class="val">${lot.scrap_qty}</div>
        </div>
      </div>

      <div class="btn-group" style="margin-top: 14px;">
        <button class="btn btn-primary btn-sm" id="detail-inspect-btn" type="button">Inspection Desk</button>
        <button class="btn btn-outline btn-sm" id="detail-ops-btn" type="button">Rework &amp; Packing</button>
        <button class="btn btn-outline btn-sm" id="detail-contain-btn" type="button">Containment</button>
        <button class="btn btn-outline btn-sm" id="detail-gen-btn" type="button">Full Genealogy</button>
      </div>
    </div>

    <div class="grid-2">
      <section class="card">
        <div class="card-header">
          <h3>Lineage Links</h3>
          <span class="small muted">Family Total: <strong class="mono">${genealogy.family_total_qty}</strong></span>
        </div>
        <div class="stack-form">
          <div>
            <span class="muted small">Root Lot:</span>
            <button class="btn btn-outline btn-sm mono" data-lot-link="${genealogy.root.id}" type="button">
              ${esc(genealogy.root.lot_code)} (#${genealogy.root.id})
            </button>
          </div>
          <div>
            <span class="muted small">Parent Lot:</span>
            ${
              genealogy.parent
                ? `<button class="btn btn-outline btn-sm mono" data-lot-link="${genealogy.parent.id}" type="button">
                     ${esc(genealogy.parent.lot_code)} (#${genealogy.parent.id})
                   </button>`
                : `<span class="muted">None (Root lot)</span>`
            }
          </div>
          <div>
            <div class="muted small" style="margin-bottom: 6px;">Direct Children (${genealogy.children.length}):</div>
            ${
              genealogy.children.length === 0
                ? `<div class="muted small">No child lots created from this lot.</div>`
                : `<div class="btn-group">
                    ${genealogy.children
                      .map(
                        (c) => `
                        <button class="btn btn-outline btn-sm mono" data-lot-link="${c.id}" type="button">
                          ${esc(c.lot_code)} (${esc(c.lot_type)}, qty ${c.total_qty})
                        </button>`
                      )
                      .join("")}
                  </div>`
            }
          </div>
        </div>
      </section>

      <section class="card">
        <div class="card-header">
          <h3>Timestamps &amp; Metadata</h3>
        </div>
        <div class="stack-form small">
          <div><strong>Created:</strong> ${esc(formatTime(lot.created_at))}</div>
          <div><strong>Updated:</strong> ${esc(formatTime(lot.updated_at))}</div>
          <div><strong>Conservation:</strong> ${renderConservationBadge(lot)}</div>
        </div>
      </section>
    </div>

    <section class="card">
      <div class="card-header">
        <h3>Audit Event History (${events.length})</h3>
      </div>
      ${
        events.length === 0
          ? `<div class="empty-state">No events recorded.</div>`
          : `<div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Timestamp</th>
                    <th>Event Type</th>
                    <th>Actor</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  ${events
                    .map(
                      (ev) => `
                      <tr>
                        <td class="mono">#${ev.id}</td>
                        <td class="small muted">${esc(formatTime(ev.created_at))}</td>
                        <td><span class="badge badge-neutral">${esc(ev.event_type)}</span></td>
                        <td>${esc(ev.actor_name || "System")}</td>
                        <td class="mono small">${esc(JSON.stringify(ev.details))}</td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
      }
    </section>
  `;

  document.getElementById("back-to-lots").addEventListener("click", () => ctx.navigate("lots"));
  document.getElementById("detail-inspect-btn").addEventListener("click", () =>
    ctx.navigate(`inspections/${lot.id}`)
  );
  document.getElementById("detail-ops-btn").addEventListener("click", () =>
    ctx.navigate(`operations/${lot.id}`)
  );
  document.getElementById("detail-contain-btn").addEventListener("click", () =>
    ctx.navigate(`containment/${lot.id}`)
  );
  document.getElementById("detail-gen-btn").addEventListener("click", () =>
    ctx.navigate(`genealogy/${lot.id}`)
  );
  container.querySelectorAll("[data-lot-link]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(`lots/${btn.dataset.lotLink}`));
  });
}

export async function renderLots(container, ctx) {
  if (ctx.param) {
    await renderLotDetail(container, ctx, ctx.param);
    return;
  }

  const specs = await ctx.getSpecs();
  const canCreate = hasPerm(ctx.user, "create_lot");

  const params = new URLSearchParams();
  if (lotFilters.lot_code.trim()) params.set("lot_code", lotFilters.lot_code.trim());
  if (lotFilters.part_number) params.set("part_number", lotFilters.part_number);
  if (lotFilters.status) params.set("status", lotFilters.status);

  const queryString = params.toString();
  const lots = await apiRequest(`/api/lots${queryString ? `?${queryString}` : ""}`);
  const filteredLots = lotFilters.lot_type
    ? lots.filter((l) => l.lot_type === lotFilters.lot_type)
    : lots;

  container.innerHTML = `
    <div class="card">
      <div class="card-header">
        <h3>Create Production Lot</h3>
        <span class="small muted">Permitted roles: Inspector (Deepa), Production Lead (Sanjay)</span>
      </div>
      ${
        canCreate
          ? `<form id="create-lot-form" class="form-row">
              <div class="form-field">
                <label for="create-lot-code">Lot Code</label>
                <input id="create-lot-code" name="lot_code" type="text" required maxlength="100" placeholder="e.g. L-2026-001" />
              </div>
              <div class="form-field">
                <label for="create-part-number">Part Number</label>
                <select id="create-part-number" name="part_number" required>
                  ${specs
                    .map(
                      (s) =>
                        `<option value="${esc(s.part_number)}">${esc(s.part_number)}${s.nominal_mm ? ` (${esc(s.nominal_mm)} mm)` : ""}</option>`
                    )
                    .join("")}
                </select>
              </div>
              <div class="form-field">
                <label for="create-total-qty">Initial Quantity</label>
                <input id="create-total-qty" name="total_qty" type="number" min="1" step="1" required placeholder="100" />
              </div>
              <div>
                <button id="create-lot-btn" class="btn btn-primary" type="submit">Create Lot</button>
              </div>
            </form>`
          : `<div class="inline-alert info">Signed in as <strong>${esc(ctx.user.role)}</strong>. Lot creation requires Inspector or Production Lead permission.</div>`
      }
    </div>

    <div class="card">
      <div class="card-header">
        <h3>Production Lots (${filteredLots.length})</h3>
      </div>

      <form id="lot-filter-form" class="form-row" style="margin-bottom: 14px;">
        <div class="form-field">
          <label for="filter-lot-code">Search Lot Code</label>
          <input id="filter-lot-code" type="text" value="${esc(lotFilters.lot_code)}" placeholder="Substring match..." />
        </div>
        <div class="form-field">
          <label for="filter-part">Part Number</label>
          <select id="filter-part">
            <option value="">All Parts</option>
            ${specs
              .map(
                (s) =>
                  `<option value="${esc(s.part_number)}" ${lotFilters.part_number === s.part_number ? "selected" : ""}>${esc(s.part_number)}</option>`
              )
              .join("")}
          </select>
        </div>
        <div class="form-field">
          <label for="filter-type">Lot Type</label>
          <select id="filter-type">
            <option value="">All Types</option>
            ${["INCOMING", "REWORK", "GOOD_PACKED"]
              .map(
                (t) =>
                  `<option value="${t}" ${lotFilters.lot_type === t ? "selected" : ""}>${t}</option>`
              )
              .join("")}
          </select>
        </div>
        <div class="form-field">
          <label for="filter-status">Quality Status</label>
          <select id="filter-status">
            <option value="">All Statuses</option>
            ${["OPEN", "ON_HOLD", "QUARANTINED", "CLOSED"]
              .map(
                (st) =>
                  `<option value="${st}" ${lotFilters.status === st ? "selected" : ""}>${st}</option>`
              )
              .join("")}
          </select>
        </div>
        <div class="btn-group">
          <button class="btn btn-primary btn-sm" type="submit">Apply Filters</button>
          <button id="filter-reset-btn" class="btn btn-outline btn-sm" type="button">Reset</button>
        </div>
      </form>

      ${
        filteredLots.length === 0
          ? `<div class="empty-state">No lots match the current filters.</div>`
          : `<div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Lot Code</th>
                    <th>Part</th>
                    <th>Type</th>
                    <th>Cycle</th>
                    <th>Status</th>
                    <th>Total</th>
                    <th>Uninsp</th>
                    <th>Pass</th>
                    <th>Packed</th>
                    <th>Released</th>
                    <th>Rework</th>
                    <th>Scrap</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  ${filteredLots
                    .map(
                      (l) => `
                      <tr>
                        <td class="mono">#${l.id}</td>
                        <td class="mono strong">${esc(l.lot_code)}</td>
                        <td class="mono">${esc(l.part_number)}</td>
                        <td class="mono small">${esc(l.lot_type)}</td>
                        <td class="mono">${l.rework_cycle}</td>
                        <td>${statusBadge(l.quality_status)}</td>
                        <td class="mono strong">${l.total_qty}</td>
                        <td class="mono">${l.uninspected_qty}</td>
                        <td class="mono">${l.available_pass_qty}</td>
                        <td class="mono">${l.packed_good_qty}</td>
                        <td class="mono">${l.released_good_qty}</td>
                        <td class="mono">${l.rework_qty}</td>
                        <td class="mono">${l.scrap_qty}</td>
                        <td>
                          <div class="btn-group">
                            <button class="btn btn-outline btn-sm" data-view-lot="${l.id}" type="button">Detail</button>
                            <button class="btn btn-outline btn-sm" data-gen-lot="${l.id}" type="button">Tree</button>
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
  `;

  if (canCreate) {
    const createForm = document.getElementById("create-lot-form");
    const createBtn = document.getElementById("create-lot-btn");
    createForm.addEventListener(
      "submit",
      withSubmitLock(createBtn, async (e) => {
        e.preventDefault();
        const lot_code = document.getElementById("create-lot-code").value.trim();
        const part_number = document.getElementById("create-part-number").value;
        const qtyRaw = Number(document.getElementById("create-total-qty").value);
        if (!lot_code) {
          showToast("Lot code is required.", "error");
          return;
        }
        if (!Number.isInteger(qtyRaw) || qtyRaw <= 0) {
          showToast("Initial quantity must be a positive integer.", "error");
          return;
        }
        try {
          const created = await apiRequest("/api/lots", {
            method: "POST",
            body: { lot_code, part_number, total_qty: qtyRaw },
          });
          showToast(`Lot ${created.lot_code} created (#${created.id}).`, "success");
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  document.getElementById("lot-filter-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    lotFilters.lot_code = document.getElementById("filter-lot-code").value;
    lotFilters.part_number = document.getElementById("filter-part").value;
    lotFilters.lot_type = document.getElementById("filter-type").value;
    lotFilters.status = document.getElementById("filter-status").value;
    await ctx.refreshRoute();
  });

  document.getElementById("filter-reset-btn").addEventListener("click", async () => {
    lotFilters.lot_code = "";
    lotFilters.part_number = "";
    lotFilters.lot_type = "";
    lotFilters.status = "";
    await ctx.refreshRoute();
  });

  container.querySelectorAll("[data-view-lot]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(`lots/${btn.dataset.viewLot}`));
  });
  container.querySelectorAll("[data-gen-lot]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(`genealogy/${btn.dataset.genLot}`));
  });
}
