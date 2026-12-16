/**
 * Rework & Packing: split REWORK children (cycles 1-2), pack GOOD_PACKED, external release.
 */

import {
  apiRequest,
  confirmAction,
  esc,
  hasPerm,
  showToast,
  statusBadge,
  withSubmitLock,
} from "/static/js/api.js";

export async function renderOperations(container, ctx) {
  const lots = await apiRequest("/api/lots");

  const canSplit = hasPerm(ctx.user, "split_lot");
  const canPack = hasPerm(ctx.user, "pack_good_sub_lot");
  const canRelease = hasPerm(ctx.user, "record_external_release");

  const reworkEligible = lots.filter(
    (l) =>
      l.quality_status === "OPEN" &&
      (l.lot_type === "INCOMING" || l.lot_type === "REWORK") &&
      l.rework_qty > 0
  );
  const packEligible = lots.filter(
    (l) =>
      l.quality_status === "OPEN" &&
      (l.lot_type === "INCOMING" || l.lot_type === "REWORK") &&
      l.available_pass_qty > 0
  );
  const releaseEligible = lots.filter(
    (l) =>
      l.quality_status === "OPEN" &&
      l.lot_type === "GOOD_PACKED" &&
      l.packed_good_qty > 0
  );
  const packedOverview = lots.filter((l) => l.lot_type === "GOOD_PACKED");

  container.innerHTML = `
    <div class="grid-2">
      <!-- Rework Split -->
      <section class="card">
        <div class="card-header">
          <h3>Split Rework Child Lot</h3>
          <span class="small muted">Permitted: Deepa, Sanjay</span>
        </div>

        <div class="inline-alert info">
          Maximum two rework cycles (Cycle 1 and Cycle 2). Lots already at Cycle 2 cannot split into Cycle 3; any REWORK-band failure after Cycle 2 becomes mandatory terminal SCRAP.
        </div>

        ${
          !canSplit
            ? `<div class="inline-alert warning">Signed in as <strong>${esc(ctx.user.role)}</strong>. Rework splitting requires Inspector or Production Lead permission.</div>`
            : reworkEligible.length === 0
            ? `<div class="empty-state">No OPEN lots currently hold rework_qty &gt; 0.</div>`
            : `<form id="split-rework-form" class="stack-form">
                <div class="form-field">
                  <label for="split-parent-id">Parent Lot</label>
                  <select id="split-parent-id" required>
                    ${reworkEligible
                      .map(
                        (l) => `
                        <option value="${l.id}" data-cycle="${l.rework_cycle}" data-max="${l.rework_qty}" ${ctx.param && Number(ctx.param) === l.id ? "selected" : ""}>
                          ${esc(l.lot_code)} (${esc(l.part_number)}, Cycle ${l.rework_cycle}, rework_qty=${l.rework_qty})
                        </option>`
                      )
                      .join("")}
                  </select>
                </div>
                <div id="split-cycle-notice" class="small muted"></div>
                <div class="form-row">
                  <div class="form-field">
                    <label for="split-child-code">New Rework Child Code</label>
                    <input id="split-child-code" type="text" required maxlength="100" placeholder="e.g. L-100-RW1" />
                  </div>
                  <div class="form-field">
                    <label for="split-qty">Transfer Quantity</label>
                    <input id="split-qty" type="number" min="1" step="1" required placeholder="3" />
                  </div>
                </div>
                <button id="split-submit-btn" class="btn btn-amber" type="submit">Create Rework Child</button>
              </form>`
        }
      </section>

      <!-- Pack Good Sub-Lot -->
      <section class="card">
        <div class="card-header">
          <h3>Pack Verified Good Sub-Lot</h3>
          <span class="small muted">Permitted: Sanjay, Vikram</span>
        </div>

        <div class="inline-alert info">
          Transfers verified <code>available_pass_qty</code> from an OPEN parent into an independent <code>GOOD_PACKED</code> child lot, inheriting root genealogy and rework cycle without incrementing cycle.
        </div>

        ${
          !canPack
            ? `<div class="inline-alert warning">Signed in as <strong>${esc(ctx.user.role)}</strong>. Packing requires Production Lead or Quality Head permission.</div>`
            : packEligible.length === 0
            ? `<div class="empty-state">No OPEN lots currently hold available_pass_qty &gt; 0.</div>`
            : `<form id="pack-good-form" class="stack-form">
                <div class="form-field">
                  <label for="pack-parent-id">Source Lot</label>
                  <select id="pack-parent-id" required>
                    ${packEligible
                      .map(
                        (l) => `
                        <option value="${l.id}" data-max="${l.available_pass_qty}" ${ctx.param && Number(ctx.param) === l.id ? "selected" : ""}>
                          ${esc(l.lot_code)} (${esc(l.part_number)}, available_pass_qty=${l.available_pass_qty})
                        </option>`
                      )
                      .join("")}
                  </select>
                </div>
                <div class="form-row">
                  <div class="form-field">
                    <label for="pack-child-code">Packed Sub-Lot Code</label>
                    <input id="pack-child-code" type="text" required maxlength="100" placeholder="e.g. L-100-G1" />
                  </div>
                  <div class="form-field">
                    <label for="pack-qty">Pack Quantity</label>
                    <input id="pack-qty" type="number" min="1" step="1" required placeholder="97" />
                  </div>
                </div>
                <button id="pack-submit-btn" class="btn btn-primary" type="submit">Pack GOOD_PACKED Child</button>
              </form>`
        }
      </section>
    </div>

    <!-- External Release -->
    <section class="card">
      <div class="card-header">
        <h3>External Release Recording</h3>
        <span class="small muted">Permitted: Production Lead (Sanjay) only</span>
      </div>

      ${
        !canRelease
          ? `<div class="inline-alert info">Signed in as <strong>${esc(ctx.user.role)}</strong>. Only Production Lead (Sanjay) can record external releases.</div>`
          : releaseEligible.length === 0
          ? `<div class="empty-state">No OPEN GOOD_PACKED lots with packed_good_qty &gt; 0 are ready for release.</div>`
          : `<form id="release-form" class="stack-form" style="margin-bottom: 16px;">
              <div class="form-row">
                <div class="form-field">
                  <label for="release-lot-id">Packed Sub-Lot</label>
                  <select id="release-lot-id" required>
                    ${releaseEligible
                      .map(
                        (l) => `
                        <option value="${l.id}" data-max="${l.packed_good_qty}">
                          ${esc(l.lot_code)} (${esc(l.part_number)}, packed_good_qty=${l.packed_good_qty})
                        </option>`
                      )
                      .join("")}
                  </select>
                </div>
                <div class="form-field">
                  <label for="release-qty">Release Qty (blank = all packed)</label>
                  <input id="release-qty" type="number" min="1" step="1" placeholder="Full packed qty" />
                </div>
                <div class="form-field">
                  <label for="release-ref">Shipment Reference (optional)</label>
                  <input id="release-ref" type="text" maxlength="200" placeholder="e.g. BOL-1042" />
                </div>
                <div class="form-field">
                  <label for="release-notes">Notes (optional)</label>
                  <input id="release-notes" type="text" maxlength="500" placeholder="Carrier / dock notes" />
                </div>
              </div>
              <div>
                <button id="release-submit-btn" class="btn btn-success" type="submit">Record External Release</button>
              </div>
            </form>`
      }

      <div class="card-header">
        <h3>GOOD_PACKED Lots Overview (${packedOverview.length})</h3>
      </div>
      ${
        packedOverview.length === 0
          ? `<div class="empty-state">No GOOD_PACKED lots have been created yet.</div>`
          : `<div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Lot Code</th>
                    <th>Part</th>
                    <th>Cycle</th>
                    <th>Status</th>
                    <th>Packed Good</th>
                    <th>Released Good</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  ${packedOverview
                    .map(
                      (l) => `
                      <tr>
                        <td class="mono strong">${esc(l.lot_code)}</td>
                        <td class="mono">${esc(l.part_number)}</td>
                        <td class="mono">${l.rework_cycle}</td>
                        <td>${statusBadge(l.quality_status)}</td>
                        <td class="mono strong">${l.packed_good_qty}</td>
                        <td class="mono">${l.released_good_qty}</td>
                        <td>
                          <div class="btn-group">
                            <button class="btn btn-outline btn-sm" data-ops-detail="${l.id}" type="button">Detail / Events</button>
                            <button class="btn btn-outline btn-sm" data-ops-tree="${l.id}" type="button">Genealogy</button>
                          </div>
                        </td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
      }
    </section>
  `;

  if (canSplit && reworkEligible.length > 0) {
    const parentSelect = document.getElementById("split-parent-id");
    const notice = document.getElementById("split-cycle-notice");
    const updateNotice = () => {
      const opt = parentSelect.options[parentSelect.selectedIndex];
      const cycle = Number(opt.dataset.cycle);
      notice.innerHTML =
        cycle >= 2
          ? `<span style="color: var(--scrap); font-weight: 600;">Parent is at Cycle ${cycle}. Creating a Cycle 3 child is prohibited by policy and will be rejected.</span>`
          : `Next child will be <strong>Cycle ${cycle + 1}</strong> (max available: <span class="mono">${opt.dataset.max}</span>).`;
    };
    updateNotice();
    parentSelect.addEventListener("change", updateNotice);

    const form = document.getElementById("split-rework-form");
    const btn = document.getElementById("split-submit-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(btn, async (e) => {
        e.preventDefault();
        const lotId = parentSelect.value;
        const lot_code = document.getElementById("split-child-code").value.trim();
        const quantity = Number(document.getElementById("split-qty").value);
        if (!lot_code || !Number.isInteger(quantity) || quantity <= 0) {
          showToast("Valid child lot code and positive integer quantity required.", "error");
          return;
        }
        try {
          const res = await apiRequest(`/api/lots/${lotId}/split-rework`, {
            method: "POST",
            body: { lot_code, quantity },
          });
          showToast(
            `Created REWORK child ${res.child.lot_code} (Cycle ${res.child.rework_cycle}, qty ${res.child.total_qty}). Parent total: ${res.parent.total_qty}.`,
            "success"
          );
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  if (canPack && packEligible.length > 0) {
    const form = document.getElementById("pack-good-form");
    const btn = document.getElementById("pack-submit-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(btn, async (e) => {
        e.preventDefault();
        const lotId = document.getElementById("pack-parent-id").value;
        const lot_code = document.getElementById("pack-child-code").value.trim();
        const quantity = Number(document.getElementById("pack-qty").value);
        if (!lot_code || !Number.isInteger(quantity) || quantity <= 0) {
          showToast("Valid packed lot code and positive integer quantity required.", "error");
          return;
        }
        try {
          const res = await apiRequest(`/api/lots/${lotId}/pack`, {
            method: "POST",
            body: { lot_code, quantity },
          });
          showToast(
            `Packed ${res.child.lot_code} (qty ${res.child.packed_good_qty}). Parent status: ${res.parent.quality_status} (total ${res.parent.total_qty}).`,
            "success"
          );
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  if (canRelease && releaseEligible.length > 0) {
    const form = document.getElementById("release-form");
    const btn = document.getElementById("release-submit-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(btn, async (e) => {
        e.preventDefault();
        const lotSelect = document.getElementById("release-lot-id");
        const lotId = lotSelect.value;
        const qtyStr = document.getElementById("release-qty").value.trim();
        const reference = document.getElementById("release-ref").value.trim() || null;
        const notes = document.getElementById("release-notes").value.trim() || null;

        const body = { reference, notes };
        if (qtyStr) {
          const qty = Number(qtyStr);
          if (!Number.isInteger(qty) || qty <= 0) {
            showToast("Release quantity must be a positive integer.", "error");
            return;
          }
          body.quantity = qty;
        }

        const ok = await confirmAction({
          title: "Record External Release",
          message:
            "Transferring packed_good_qty to released_good_qty is irreversible in audit history. Proceed?",
          confirmLabel: "Record Release",
          confirmClass: "btn-success",
        });
        if (!ok) return;

        try {
          const res = await apiRequest(`/api/lots/${lotId}/release`, {
            method: "POST",
            body,
          });
          showToast(
            `Released ${res.released_qty} units on ${res.lot.lot_code}. Total released: ${res.lot.released_good_qty}.`,
            "success"
          );
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  container.querySelectorAll("[data-ops-detail]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(`lots/${btn.dataset.opsDetail}`));
  });
  container.querySelectorAll("[data-ops-tree]").forEach((btn) => {
    btn.addEventListener("click", () =>
      ctx.navigate(`genealogy/${btn.dataset.opsTree}`)
    );
  });
}
