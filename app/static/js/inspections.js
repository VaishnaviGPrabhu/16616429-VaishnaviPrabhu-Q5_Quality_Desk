/**
 * Inspection Desk: spec display, exact-string reading capture, classification result, and voids.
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

function canVoidRow(user, reading) {
  if (!reading.is_valid || !hasPerm(user, "void_reading")) return false;
  if (user.role === "QUALITY_HEAD") return true;
  if (user.role === "INSPECTOR") return reading.inspector_user_id === user.id;
  return false;
}

function renderSpecCard(spec) {
  if (!spec) return "";
  const nominalText = spec.nominal_mm
    ? `${esc(spec.nominal_mm)} mm ± ${esc(spec.nominal_tolerance_mm)} mm`
    : "Not stated";
  const scrapParts = [];
  if (spec.scrap_below_mm !== null) scrapParts.push(`< ${esc(spec.scrap_below_mm)}`);
  if (spec.scrap_above_mm !== null) scrapParts.push(`> ${esc(spec.scrap_above_mm)}`);
  return `
    <div style="margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border);">
      <div class="small"><strong>Part Specification:</strong> <span class="mono">${esc(spec.part_number)}</span> &middot; Nominal: <span class="mono">${nominalText}</span></div>
      <div class="spec-bands">
        <div class="spec-band">
          <div class="small muted">PASS (Inclusive)</div>
          <div class="mono strong">${esc(spec.pass_min_mm)} – ${esc(spec.pass_max_mm)}</div>
        </div>
        <div class="spec-band">
          <div class="small muted">REWORK (Inclusive)</div>
          <div class="mono strong">${esc(spec.rework_min_mm)} – ${esc(spec.rework_max_mm)}</div>
        </div>
        <div class="spec-band">
          <div class="small muted">SCRAP</div>
          <div class="mono strong">${scrapParts.join(" or ") || "None"}</div>
        </div>
      </div>
      <div class="small muted" style="margin-top: 6px;">${esc(spec.review_policy)}</div>
    </div>
  `;
}

export async function renderInspections(container, ctx) {
  const [lots, specs] = await Promise.all([
    apiRequest("/api/lots"),
    ctx.getSpecs(),
  ]);

  if (lots.length === 0) {
    container.innerHTML = `<div class="empty-state">No lots exist yet. Create an incoming lot in the Lots screen first.</div>`;
    return;
  }

  let selectedId = ctx.param ? Number(ctx.param) : null;
  if (!selectedId || !lots.some((l) => l.id === selectedId)) {
    const preferred =
      lots.find(
        (l) =>
          l.quality_status === "OPEN" &&
          ((l.lot_type === "INCOMING" && l.uninspected_qty > 0) ||
            (l.lot_type === "REWORK" && l.rework_qty > 0))
      ) || lots[0];
    selectedId = preferred.id;
  }

  const [lot, readings] = await Promise.all([
    apiRequest(`/api/lots/${selectedId}`),
    apiRequest(`/api/lots/${selectedId}/readings`),
  ]);

  const spec = specs.find((s) => s.part_number === lot.part_number);
  const canRecord = hasPerm(ctx.user, "record_reading");
  const inspectableBucketName =
    lot.lot_type === "INCOMING"
      ? "uninspected_qty"
      : lot.lot_type === "REWORK"
      ? "rework_qty"
      : null;
  const inspectableQty = inspectableBucketName ? lot[inspectableBucketName] : 0;
  const lotEligible =
    lot.quality_status === "OPEN" &&
    (lot.lot_type === "INCOMING" || lot.lot_type === "REWORK") &&
    inspectableQty > 0;

  container.innerHTML = `
    <div class="card">
      <div class="card-header">
        <h3>Select Lot &amp; Specification</h3>
        <div class="btn-group">
          ${statusBadge(lot.quality_status)}
          <span class="badge badge-neutral">${esc(lot.lot_type)} &middot; Cycle ${lot.rework_cycle}</span>
        </div>
      </div>

      <div class="form-row">
        <div class="form-field">
          <label for="insp-lot-select">Lot</label>
          <select id="insp-lot-select">
            ${lots
              .map(
                (l) => `
                <option value="${l.id}" ${l.id === lot.id ? "selected" : ""}>
                  ${esc(l.lot_code)} — ${esc(l.part_number)} (${esc(l.lot_type)}, ${esc(l.quality_status)})
                </option>`
              )
              .join("")}
          </select>
        </div>
        <div class="form-field">
          <label>Inspectable Context</label>
          <div class="mono strong" style="padding: 8px 0;">
            ${
              lot.lot_type === "INCOMING"
                ? `INCOMING (uninspected_qty = ${lot.uninspected_qty})`
                : lot.lot_type === "REWORK"
                ? `REWORK Cycle ${lot.rework_cycle} (rework_qty = ${lot.rework_qty})`
                : `${esc(lot.lot_type)} (not inspectable)`
            }
          </div>
        </div>
      </div>

      ${renderSpecCard(spec)}
    </div>

    <div class="split-layout">
      <section class="card">
        <div class="card-header">
          <h3>Record Measurement</h3>
        </div>

        ${
          lot.rework_cycle >= 2 && lot.lot_type === "REWORK"
            ? `<div class="inline-alert warning"><strong>Cycle-2 Rework Ceiling:</strong> Any REWORK-band reading on this cycle-2 lot will automatically become mandatory terminal <strong>SCRAP</strong>.</div>`
            : ""
        }

        ${
          !canRecord
            ? `<div class="inline-alert info">Signed in as <strong>${esc(ctx.user.role)}</strong>. Only Inspector (Deepa) and Quality Head (Vikram) can record readings.</div>`
            : !lotEligible
            ? `<div class="inline-alert warning">Lot cannot currently accept readings (status: <strong>${esc(lot.quality_status)}</strong>, inspectable qty: <strong class="mono">${inspectableQty}</strong>).</div>`
            : `<form id="record-reading-form" class="stack-form">
                <div class="form-field">
                  <label for="reading-value">Measured Value (mm, exact decimal)</label>
                  <input id="reading-value" type="text" inputmode="decimal" required placeholder="e.g. 25.000" />
                </div>
                <div class="form-field">
                  <label for="reading-qty">Quantity (max ${inspectableQty})</label>
                  <input id="reading-qty" type="number" min="1" max="${inspectableQty}" step="1" value="1" required />
                </div>
                <label class="checkbox-row">
                  <input id="reading-suspicious" type="checkbox" />
                  <span>Flag as suspicious for Quality Head review</span>
                </label>
                <div class="form-field">
                  <label for="reading-notes">Notes (optional)</label>
                  <textarea id="reading-notes" rows="2" maxlength="500" placeholder="Operator or gauge notes"></textarea>
                </div>
                <button id="record-reading-btn" class="btn btn-primary" type="submit">Submit Reading</button>
              </form>`
        }

        <div id="last-reading-result" class="hidden" style="margin-top: 14px;"></div>
      </section>

      <section class="card">
        <div class="card-header">
          <h3>Updated Lot Buckets</h3>
          <button class="btn btn-outline btn-sm" id="insp-goto-detail" type="button">Lot Detail</button>
        </div>

        <div class="bucket-grid" style="margin-bottom: 16px;">
          <div class="bucket-tile"><div class="label">Total</div><div class="val">${lot.total_qty}</div></div>
          <div class="bucket-tile"><div class="label">Uninspected</div><div class="val">${lot.uninspected_qty}</div></div>
          <div class="bucket-tile"><div class="label">Avail PASS</div><div class="val">${lot.available_pass_qty}</div></div>
          <div class="bucket-tile"><div class="label">Packed</div><div class="val">${lot.packed_good_qty}</div></div>
          <div class="bucket-tile"><div class="label">Released</div><div class="val">${lot.released_good_qty}</div></div>
          <div class="bucket-tile"><div class="label">Rework</div><div class="val">${lot.rework_qty}</div></div>
          <div class="bucket-tile"><div class="label">Scrap</div><div class="val">${lot.scrap_qty}</div></div>
        </div>

        <div class="card-header">
          <h3>Inspection History (${readings.length})</h3>
        </div>

        ${
          readings.length === 0
            ? `<div class="empty-state">No inspection readings recorded for this lot.</div>`
            : `<div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Seq</th>
                      <th>Value</th>
                      <th>Classification</th>
                      <th>Qty</th>
                      <th>Inspector</th>
                      <th>Status / Void Reason</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${readings
                      .map((r) => {
                        const allowVoid = canVoidRow(ctx.user, r);
                        return `
                          <tr>
                            <td class="mono">#${r.sequence_no}</td>
                            <td class="mono strong">${esc(r.measured_value)}</td>
                            <td>
                              ${statusBadge(r.classification)}
                              ${r.review_reason ? `<div class="small muted">${esc(r.review_reason)}</div>` : ""}
                              ${r.is_terminal_scrap ? `<div class="small" style="color:var(--scrap);">Terminal SCRAP (${esc(r.terminal_scrap_reason)})</div>` : ""}
                            </td>
                            <td class="mono">${r.quantity}</td>
                            <td>
                              <div>${esc(r.inspector_name)}</div>
                              <div class="small muted">${esc(formatTime(r.created_at))}</div>
                            </td>
                            <td>
                              ${
                                r.is_valid
                                  ? `<span class="badge badge-open">VALID</span>`
                                  : `<span class="badge badge-voided">VOIDED</span>
                                     <div class="small muted" style="margin-top:4px;">
                                       By ${esc(r.void?.voided_by_name || "")}: ${esc(r.void?.reason || "")}
                                     </div>`
                              }
                            </td>
                            <td>
                              ${
                                allowVoid
                                  ? `<button class="btn btn-outline btn-sm" data-void-id="${r.id}" data-void-val="${esc(r.measured_value)}" type="button">Void</button>`
                                  : `<span class="muted small">—</span>`
                              }
                            </td>
                          </tr>
                        `;
                      })
                      .join("")}
                  </tbody>
                </table>
              </div>`
        }
      </section>
    </div>
  `;

  document.getElementById("insp-lot-select").addEventListener("change", (e) => {
    ctx.navigate(`inspections/${e.target.value}`);
  });
  document.getElementById("insp-goto-detail").addEventListener("click", () => {
    ctx.navigate(`lots/${lot.id}`);
  });

  if (canRecord && lotEligible) {
    const form = document.getElementById("record-reading-form");
    const submitBtn = document.getElementById("record-reading-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(submitBtn, async (e) => {
        e.preventDefault();
        const measured_value = document.getElementById("reading-value").value.trim();
        const quantity = Number(document.getElementById("reading-qty").value);
        const is_suspicious = document.getElementById("reading-suspicious").checked;
        const notesRaw = document.getElementById("reading-notes").value.trim();

        if (!measured_value) {
          showToast("Measurement value is required.", "error");
          return;
        }
        if (!Number.isInteger(quantity) || quantity <= 0) {
          showToast("Quantity must be a positive integer.", "error");
          return;
        }

        try {
          const res = await apiRequest(`/api/lots/${lot.id}/readings`, {
            method: "POST",
            body: {
              measured_value,
              quantity,
              is_suspicious,
              notes: notesRaw || null,
            },
          });
          const cls = res.reading.classification;
          if (res.quarantine_triggered) {
            showToast(
              `QUARANTINE TRIGGERED on ${res.lot.lot_code} (two consecutive SCRAP readings).`,
              "error"
            );
          } else if (cls === "REVIEW_REQUIRED") {
            showToast(
              `Measurement ${res.reading.measured_value} flagged REVIEW_REQUIRED (${res.reading.review_reason}); lot placed ON_HOLD.`,
              "warning"
            );
          } else {
            showToast(
              `Reading classified as ${cls}${res.reading.is_terminal_scrap ? " (TERMINAL SCRAP)" : ""}.`,
              cls === "PASS" ? "success" : "warning"
            );
          }
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  container.querySelectorAll("[data-void-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const readingId = btn.dataset.voidId;
      const val = btn.dataset.voidVal;
      const reasonInput = window.prompt(
        `Enter mandatory reason to void reading ${val} (#${readingId}):`
      );
      if (reasonInput === null) return;
      const reason = reasonInput.trim();
      if (!reason) {
        showToast("A non-empty void reason is required.", "error");
        return;
      }
      const ok = await confirmAction({
        title: "Void Inspection Reading",
        message: `Void reading ${val} (#${readingId})? The original reading will remain in audit history and reverse quantities only if safe.`,
        confirmLabel: "Void Reading",
        confirmClass: "btn-danger",
      });
      if (!ok) return;

      try {
        const res = await apiRequest(`/api/readings/${readingId}/void`, {
          method: "POST",
          body: { reason },
        });
        showToast(
          `Reading voided. Lot status: ${res.lot.quality_status}.`,
          "success"
        );
        await ctx.refreshRoute();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}
