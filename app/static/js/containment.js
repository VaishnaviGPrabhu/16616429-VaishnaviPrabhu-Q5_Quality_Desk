/**
 * Containment Desk: final inspections, manual holds/quarantine, 100% sorts, approvals, voids.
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

function blockedQty(lot) {
  return (
    lot.uninspected_qty +
    lot.available_pass_qty +
    lot.packed_good_qty +
    lot.rework_qty
  );
}

function canVoidReading(user, reading) {
  if (!reading.is_valid || !hasPerm(user, "void_reading")) return false;
  if (user.role === "QUALITY_HEAD") return true;
  if (user.role === "INSPECTOR") return reading.inspector_user_id === user.id;
  return false;
}

function collectAffectedDescendants(lotId, family) {
  const byParent = new Map();
  for (const m of family) {
    if (m.parent_lot_id !== null) {
      if (!byParent.has(m.parent_lot_id)) byParent.set(m.parent_lot_id, []);
      byParent.get(m.parent_lot_id).push(m);
    }
  }
  const result = [];
  const queue = [lotId];
  const seen = new Set([lotId]);
  while (queue.length > 0) {
    const cur = queue.shift();
    for (const child of byParent.get(cur) || []) {
      if (seen.has(child.id)) continue;
      seen.add(child.id);
      result.push(child);
      queue.push(child.id);
    }
  }
  return result.filter(
    (d) =>
      d.quality_status === "QUARANTINED" ||
      (d.lot_type !== "GOOD_PACKED" &&
        (d.uninspected_qty > 0 || d.available_pass_qty > 0 || d.rework_qty > 0))
  );
}

export async function renderContainment(container, ctx) {
  const [lots, activity] = await Promise.all([
    apiRequest("/api/lots"),
    apiRequest("/api/activity?limit=20"),
  ]);

  if (lots.length === 0) {
    container.innerHTML = `<div class="empty-state">No lots exist yet.</div>`;
    return;
  }

  let selectedId = ctx.param ? Number(ctx.param) : null;
  if (!selectedId || !lots.some((l) => l.id === selectedId)) {
    const preferred =
      lots.find((l) => l.quality_status === "QUARANTINED") ||
      lots.find((l) => l.quality_status === "ON_HOLD") ||
      lots[0];
    selectedId = preferred.id;
  }

  const [lot, holdSummary, sorts, finalInspections, genealogy, readings] =
    await Promise.all([
      apiRequest(`/api/lots/${selectedId}`),
      apiRequest(`/api/lots/${selectedId}/holds`),
      apiRequest(`/api/lots/${selectedId}/containment-sorts`),
      apiRequest(`/api/lots/${selectedId}/final-inspections`),
      apiRequest(`/api/lots/${selectedId}/genealogy`),
      apiRequest(`/api/lots/${selectedId}/readings`),
    ]);

  const quarantinedQueue = lots.filter((l) => l.quality_status === "QUARANTINED");
  const holdQueue = lots.filter((l) => l.quality_status === "ON_HOLD");
  const failedFinals = activity.recent_final_inspections.filter(
    (f) => f.result === "FAIL"
  );
  const affectedDescendants = collectAffectedDescendants(lot.id, genealogy.family);

  const currentBlocked = blockedQty(lot);
  const latestSort = sorts.length > 0 ? sorts[sorts.length - 1] : null;
  const latestInspected = latestSort ? latestSort.inspected_qty : 0;
  const remainingSortQty = Math.max(0, currentBlocked - latestInspected);
  const sortIsStale =
    latestSort &&
    (latestSort.status === "IN_PROGRESS" ||
      latestSort.status === "COMPLETED_PENDING_APPROVAL") &&
    (latestSort.affected_qty !== currentBlocked ||
      latestSort.inspected_qty !== currentBlocked);

  const canFinal = hasPerm(ctx.user, "record_final_inspection");
  const canHold = hasPerm(ctx.user, "place_manual_hold");
  const canReleaseHold = hasPerm(ctx.user, "release_on_hold");
  const canManualQuar = hasPerm(ctx.user, "place_manual_quarantine");
  const canRecordSort = hasPerm(ctx.user, "record_containment_sort");
  const canApproveSort = hasPerm(ctx.user, "approve_containment_sort");

  const warnings = [];
  if (lot.quality_status === "QUARANTINED") {
    warnings.push(
      `Lot is QUARANTINED (${lot.quarantine_reason || "Active quarantine"}). Quarantine clears only after Vikram approves a valid 100% containment sort (voiding readings never clears quarantine).`
    );
  }
  if (latestSort && latestSort.status === "IN_PROGRESS") {
    warnings.push(
      `Sort #${latestSort.id} is IN_PROGRESS (${latestSort.inspected_qty}/${latestSort.affected_qty}). Partial sorts cannot clear quarantine.`
    );
  }
  if (latestSort && latestSort.status === "COMPLETED_PENDING_APPROVAL" && !sortIsStale) {
    warnings.push(
      `Sort #${latestSort.id} is COMPLETED_PENDING_APPROVAL and awaits Vikram's approval.`
    );
  }
  if (sortIsStale) {
    warnings.push(
      `Sort #${latestSort.id} is STALE (covered ${latestSort.inspected_qty}/${latestSort.affected_qty}, current blocked quantity is ${currentBlocked}). Complete or record a new 100% sort before approval.`
    );
  }
  if (holdSummary.active_holds.length > 0) {
    warnings.push(
      `${holdSummary.active_holds.length} independent manual hold(s) active. Approving a containment sort will not clear manual holds (lot transitions to ON_HOLD until holds are released).`
    );
  }
  if (holdSummary.unresolved_review_count > 0) {
    warnings.push(
      `${holdSummary.unresolved_review_count} unresolved REVIEW_REQUIRED reading(s) remain. Void erroneous review readings where authorized before expecting OPEN status.`
    );
  }

  const voidableReadings = readings.filter((r) => canVoidReading(ctx.user, r));

  container.innerHTML = `
    <!-- Containment Queues Overview -->
    <div class="grid-3">
      <section class="card">
        <div class="card-header">
          <h3>Quarantined Lots (${quarantinedQueue.length})</h3>
        </div>
        ${
          quarantinedQueue.length === 0
            ? `<div class="empty-state">No quarantined lots.</div>`
            : `<div class="stack-form">
                ${quarantinedQueue
                  .map(
                    (q) => `
                    <button class="btn btn-outline btn-sm" style="justify-content:space-between;" data-contain-select="${q.id}" type="button">
                      <span class="mono strong">${esc(q.lot_code)}</span>
                      <span class="small muted">${esc(q.quarantine_reason || "QUARANTINED")}</span>
                    </button>`
                  )
                  .join("")}
              </div>`
        }
      </section>

      <section class="card">
        <div class="card-header">
          <h3>Lots On Hold (${holdQueue.length})</h3>
        </div>
        ${
          holdQueue.length === 0
            ? `<div class="empty-state">No lots on hold.</div>`
            : `<div class="stack-form">
                ${holdQueue
                  .map(
                    (h) => `
                    <button class="btn btn-outline btn-sm" style="justify-content:space-between;" data-contain-select="${h.id}" type="button">
                      <span class="mono strong">${esc(h.lot_code)}</span>
                      <span>${statusBadge("ON_HOLD")}</span>
                    </button>`
                  )
                  .join("")}
              </div>`
        }
      </section>

      <section class="card">
        <div class="card-header">
          <h3>Pending Sorts &amp; Final Fails</h3>
        </div>
        ${
          activity.pending_sorts.length === 0 && failedFinals.length === 0
            ? `<div class="empty-state">No pending sorts or final failures.</div>`
            : `<div class="stack-form">
                ${activity.pending_sorts
                  .map(
                    (s) => `
                    <button class="btn btn-outline btn-sm" style="justify-content:space-between;" data-contain-select="${s.lot_id}" type="button">
                      <span class="mono">Sort #${s.id} (${esc(s.lot_code)})</span>
                      ${statusBadge(s.status)}
                    </button>`
                  )
                  .join("")}
                ${failedFinals
                  .slice(0, 5)
                  .map(
                    (f) => `
                    <button class="btn btn-outline btn-sm" style="justify-content:space-between;" data-contain-select="${f.lot_id}" type="button">
                      <span class="mono">Final FAIL (${esc(f.lot_code)})</span>
                      ${statusBadge("FAIL")}
                    </button>`
                  )
                  .join("")}
              </div>`
        }
      </section>
    </div>

    <!-- Selected Lot Control Header -->
    <section class="card">
      <div class="card-header">
        <div>
          <h3>Containment Workspace — <span class="mono">${esc(lot.lot_code)}</span> (#${lot.id})</h3>
          <p class="small muted">Part <span class="mono">${esc(lot.part_number)}</span> &middot; Type <span class="mono">${esc(lot.lot_type)}</span> &middot; Cycle ${lot.rework_cycle}</p>
        </div>
        <div class="btn-group">
          ${statusBadge(lot.quality_status)}
          <button class="btn btn-outline btn-sm" id="contain-lot-detail" type="button">Lot Detail</button>
          <button class="btn btn-outline btn-sm" id="contain-lot-tree" type="button">Genealogy</button>
        </div>
      </div>

      <div class="form-row" style="margin-bottom: 12px;">
        <div class="form-field">
          <label for="contain-lot-select">Switch Lot</label>
          <select id="contain-lot-select">
            ${lots
              .map(
                (l) => `
                <option value="${l.id}" ${l.id === lot.id ? "selected" : ""}>
                  ${esc(l.lot_code)} — ${esc(l.quality_status)} (${esc(l.lot_type)})
                </option>`
              )
              .join("")}
          </select>
        </div>
        <div class="bucket-tile">
          <div class="label">Affected Blocked Qty</div>
          <div class="val">${currentBlocked}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Latest Inspected Qty</div>
          <div class="val">${latestInspected}</div>
        </div>
        <div class="bucket-tile">
          <div class="label">Remaining To Sort</div>
          <div class="val">${remainingSortQty}</div>
        </div>
      </div>

      ${warnings
        .map(
          (w) =>
            `<div class="inline-alert ${lot.quality_status === "QUARANTINED" ? "error" : "warning"}">${esc(w)}</div>`
        )
        .join("")}

      ${
        affectedDescendants.length > 0
          ? `<div style="margin-top: 10px;">
              <div class="small strong" style="margin-bottom: 6px;">Affected Descendants (${affectedDescendants.length}) — each quarantined descendant requires its own approved sort:</div>
              <div class="btn-group">
                ${affectedDescendants
                  .map(
                    (d) => `
                    <button class="btn btn-outline btn-sm mono" data-contain-select="${d.id}" type="button">
                      ${esc(d.lot_code)} (${esc(d.quality_status)}, blocked=${blockedQty(d)})
                    </button>`
                  )
                  .join("")}
              </div>
            </div>`
          : ""
      }
    </section>

    <!-- 100% Containment Sort & Approval -->
    <section class="card">
      <div class="card-header">
        <h3>100% Containment Sorts (${sorts.length})</h3>
        <span class="small muted">Performers: Deepa, Vikram &middot; Approver/Rejecter: Vikram only</span>
      </div>

      ${
        lot.quality_status !== "QUARANTINED"
          ? `<div class="inline-alert info">Lot is currently <strong>${esc(lot.quality_status)}</strong>. Containment sorts are recorded when a lot is QUARANTINED.</div>`
          : !canRecordSort
          ? `<div class="inline-alert warning">Signed in as <strong>${esc(ctx.user.role)}</strong>. Only Deepa and Vikram can record containment sorts.</div>`
          : `<form id="record-sort-form" class="stack-form" style="margin-bottom: 16px;">
              ${
                currentBlocked === 0
                  ? `<div class="inline-alert info">This quarantined lot has <strong>0</strong> remaining blocked on-hand units (all units are already scrap/released). Record a 0-quantity sort with outcome verification so Vikram can formally clear quarantine.</div>`
                  : ""
              }
              <div class="form-row">
                <div class="form-field">
                  <label for="sort-inspected-qty">Inspected Qty (100% target: ${currentBlocked})</label>
                  <input id="sort-inspected-qty" type="number" min="0" max="${currentBlocked}" step="1" value="${currentBlocked}" required />
                </div>
                <div class="form-field">
                  <label for="sort-outcome">Sort Outcome / Findings</label>
                  <input id="sort-outcome" type="text" maxlength="1000" placeholder="Required when completing 100% sort" />
                </div>
              </div>
              <div>
                <button id="record-sort-btn" class="btn btn-primary" type="submit">Record Containment Sort</button>
              </div>
            </form>`
      }

      ${
        sorts.length === 0
          ? `<div class="empty-state">No containment sorts recorded for this lot.</div>`
          : `<div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Coverage</th>
                    <th>Status</th>
                    <th>Outcome</th>
                    <th>Performer</th>
                    <th>Approval / Reason</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  ${sorts
                    .map((s) => {
                      const canCompleteRow =
                        canRecordSort &&
                        lot.quality_status === "QUARANTINED" &&
                        (s.status === "IN_PROGRESS" ||
                          (s.status === "COMPLETED_PENDING_APPROVAL" &&
                            (s.affected_qty !== currentBlocked ||
                              s.inspected_qty !== currentBlocked)));
                      const canDecideRow =
                        canApproveSort && s.status === "COMPLETED_PENDING_APPROVAL";
                      return `
                        <tr>
                          <td class="mono">#${s.id}</td>
                          <td class="mono">${s.inspected_qty} / ${s.affected_qty}</td>
                          <td>${statusBadge(s.status)}</td>
                          <td>${esc(s.outcome || "—")}</td>
                          <td>
                            <div>${esc(s.performed_by_name)}</div>
                            <div class="small muted">${esc(formatTime(s.performed_at))}</div>
                          </td>
                          <td>
                            ${
                              s.approved_by_name
                                ? `<div><strong>${esc(s.approved_by_name)}</strong>: ${esc(s.approval_reason)}</div>
                                   <div class="small muted">${esc(formatTime(s.approved_at))}</div>`
                                : `<span class="muted small">Pending</span>`
                            }
                          </td>
                          <td>
                            <div class="btn-group">
                              ${
                                canCompleteRow
                                  ? `<button class="btn btn-outline btn-sm" data-complete-sort="${s.id}" type="button">Complete (${currentBlocked})</button>`
                                  : ""
                              }
                              ${
                                canDecideRow
                                  ? `<button class="btn btn-success btn-sm" data-approve-sort="${s.id}" type="button">Approve</button>
                                     <button class="btn btn-danger btn-sm" data-reject-sort="${s.id}" type="button">Reject</button>`
                                  : ""
                              }
                            </div>
                          </td>
                        </tr>`;
                    })
                    .join("")}
                </tbody>
              </table>
            </div>`
      }
    </section>

    <div class="grid-2">
      <!-- Final Inspection -->
      <section class="card">
        <div class="card-header">
          <h3>Final Inspections (${finalInspections.length})</h3>
          <span class="small muted">Permitted: Deepa, Vikram</span>
        </div>

        ${
          !canFinal
            ? `<div class="inline-alert info">Signed in as <strong>${esc(ctx.user.role)}</strong>. Only Deepa and Vikram can record final inspections.</div>`
            : `<form id="final-insp-form" class="stack-form" style="margin-bottom: 14px;">
                <div class="form-row">
                  <div class="form-field">
                    <label for="fi-result">Outcome</label>
                    <select id="fi-result" required>
                      <option value="PASS">PASS</option>
                      <option value="FAIL">FAIL (Triggers Quarantine)</option>
                    </select>
                  </div>
                  <div class="form-field">
                    <label for="fi-reason">Reason / Notes (required on FAIL)</label>
                    <input id="fi-reason" type="text" maxlength="500" placeholder="Inspection notes or failure reason" />
                  </div>
                </div>
                <div>
                  <button id="fi-submit-btn" class="btn btn-primary" type="submit">Record Final Inspection</button>
                </div>
              </form>`
        }

        ${
          finalInspections.length === 0
            ? `<div class="empty-state">No final inspections recorded for this lot.</div>`
            : `<div class="table-wrap">
                <table>
                  <thead><tr><th>ID</th><th>Result</th><th>Reason</th><th>By</th><th>Time</th></tr></thead>
                  <tbody>
                    ${finalInspections
                      .map(
                        (f) => `
                        <tr>
                          <td class="mono">#${f.id}</td>
                          <td>${statusBadge(f.result)}</td>
                          <td>${esc(f.reason || "—")}</td>
                          <td>${esc(f.performed_by_name)}</td>
                          <td class="small muted">${esc(formatTime(f.created_at))}</td>
                        </tr>`
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
        }
      </section>

      <!-- Manual Holds & Manual Quarantine -->
      <section class="card">
        <div class="card-header">
          <h3>Manual Holds &amp; Quarantine</h3>
          <span class="small muted">Permitted: Vikram only</span>
        </div>

        ${
          holdSummary.active_holds.length > 0
            ? `<div style="margin-bottom: 12px;">
                <div class="small strong" style="margin-bottom: 6px;">Active Manual Holds (${holdSummary.active_holds.length}):</div>
                ${holdSummary.active_holds
                  .map(
                    (h) => `
                    <div class="inline-alert warning" style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                      <span><strong>#${h.event_id}</strong>: ${esc(h.reason)} <span class="small">(${esc(h.actor_name || "")})</span></span>
                      ${
                        canReleaseHold
                          ? `<button class="btn btn-outline btn-sm" data-release-hold="${h.event_id}" type="button">Release Hold</button>`
                          : ""
                      }
                    </div>`
                  )
                  .join("")}
              </div>`
            : `<div class="muted small" style="margin-bottom: 12px;">No active manual holds on this lot.</div>`
        }

        ${
          canHold || canManualQuar
            ? `<div class="stack-form">
                ${
                  canHold
                    ? `<form id="manual-hold-form" class="form-row">
                        <div class="form-field">
                          <label for="hold-reason">Place Manual ON_HOLD Reason</label>
                          <input id="hold-reason" type="text" required maxlength="500" placeholder="Mandatory hold reason" />
                        </div>
                        <button id="manual-hold-btn" class="btn btn-amber" type="submit">Place Hold</button>
                      </form>`
                    : ""
                }
                ${
                  canManualQuar
                    ? `<form id="manual-quar-form" class="form-row">
                        <div class="form-field">
                          <label for="quar-reason">Place Manual QUARANTINE Reason</label>
                          <input id="quar-reason" type="text" required maxlength="500" placeholder="Mandatory quarantine reason" />
                        </div>
                        <button id="manual-quar-btn" class="btn btn-danger" type="submit">Quarantine Lot</button>
                      </form>`
                    : ""
                }
              </div>`
            : `<div class="inline-alert info">Signed in as <strong>${esc(ctx.user.role)}</strong>. Manual holds and manual quarantine require Quality Head (Vikram).</div>`
        }
      </section>
    </div>

    <!-- Audited Reading Voids for Selected Lot -->
    <section class="card">
      <div class="card-header">
        <h3>Reading Void Actions (${voidableReadings.length} voidable by ${esc(ctx.user.name)})</h3>
        <span class="small muted">Deepa voids own readings &middot; Vikram voids any &middot; Never clears quarantine</span>
      </div>
      ${
        voidableReadings.length === 0
          ? `<div class="empty-state">No readings on this lot are eligible for you to void.</div>`
          : `<div class="table-wrap">
              <table>
                <thead>
                  <tr><th>Seq</th><th>Measured</th><th>Classification</th><th>Qty</th><th>Inspector</th><th>Action</th></tr>
                </thead>
                <tbody>
                  ${voidableReadings
                    .map(
                      (r) => `
                      <tr>
                        <td class="mono">#${r.sequence_no}</td>
                        <td class="mono">${esc(r.measured_value)}</td>
                        <td>${statusBadge(r.classification)} ${r.review_reason ? `<span class="small muted">${esc(r.review_reason)}</span>` : ""}</td>
                        <td class="mono">${r.quantity}</td>
                        <td>${esc(r.inspector_name)}</td>
                        <td><button class="btn btn-danger btn-sm" data-cvoid-id="${r.id}" data-cvoid-val="${esc(r.measured_value)}" type="button">Void Reading</button></td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>
            </div>`
      }
    </section>
  `;

  document.getElementById("contain-lot-select").addEventListener("change", (e) => {
    ctx.navigate(`containment/${e.target.value}`);
  });
  document.getElementById("contain-lot-detail").addEventListener("click", () => {
    ctx.navigate(`lots/${lot.id}`);
  });
  document.getElementById("contain-lot-tree").addEventListener("click", () => {
    ctx.navigate(`genealogy/${lot.id}`);
  });
  container.querySelectorAll("[data-contain-select]").forEach((btn) => {
    btn.addEventListener("click", () =>
      ctx.navigate(`containment/${btn.dataset.containSelect}`)
    );
  });

  if (canRecordSort && lot.quality_status === "QUARANTINED") {
    const form = document.getElementById("record-sort-form");
    const btn = document.getElementById("record-sort-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(btn, async (e) => {
        e.preventDefault();
        const inspected_qty = Number(
          document.getElementById("sort-inspected-qty").value
        );
        const outcomeRaw = document.getElementById("sort-outcome").value.trim();
        if (!Number.isInteger(inspected_qty) || inspected_qty < 0) {
          showToast("Inspected quantity must be a non-negative integer.", "error");
          return;
        }
        try {
          const res = await apiRequest(`/api/lots/${lot.id}/containment-sorts`, {
            method: "POST",
            body: {
              inspected_qty,
              affected_qty: currentBlocked,
              outcome: outcomeRaw || null,
            },
          });
          showToast(
            `Containment sort #${res.containment_sort.id} recorded (${res.containment_sort.status}).`,
            "success"
          );
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  container.querySelectorAll("[data-complete-sort]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sortId = btn.dataset.completeSort;
      const outcomeInput = window.prompt(
        `Complete Sort #${sortId} for 100% coverage (${currentBlocked} units). Enter sort outcome:`
      );
      if (outcomeInput === null) return;
      const outcome = outcomeInput.trim();
      if (!outcome) {
        showToast("Outcome is required to complete a containment sort.", "error");
        return;
      }
      try {
        await apiRequest(`/api/containment-sorts/${sortId}/complete`, {
          method: "POST",
          body: { inspected_qty: currentBlocked, outcome },
        });
        showToast(`Sort #${sortId} completed for approval.`, "success");
        await ctx.refreshRoute();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  container.querySelectorAll("[data-approve-sort]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sortId = btn.dataset.approveSort;
      const reasonInput = window.prompt(
        `Enter mandatory Quality Head approval reason for Sort #${sortId}:`
      );
      if (reasonInput === null) return;
      const reason = reasonInput.trim();
      if (!reason) {
        showToast("Approval reason is required.", "error");
        return;
      }
      try {
        const res = await apiRequest(`/api/containment-sorts/${sortId}/approve`, {
          method: "POST",
          body: { reason },
        });
        showToast(
          `Sort #${sortId} approved. Lot status is now ${res.lot.quality_status}.`,
          "success"
        );
        await ctx.refreshRoute();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  container.querySelectorAll("[data-reject-sort]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sortId = btn.dataset.rejectSort;
      const reasonInput = window.prompt(
        `Enter mandatory rejection reason for Sort #${sortId}:`
      );
      if (reasonInput === null) return;
      const reason = reasonInput.trim();
      if (!reason) {
        showToast("Rejection reason is required.", "error");
        return;
      }
      const ok = await confirmAction({
        title: "Reject Containment Sort",
        message: `Reject Sort #${sortId}? The lot will remain QUARANTINED until a new 100% sort is completed and approved.`,
        confirmLabel: "Reject Sort",
        confirmClass: "btn-danger",
      });
      if (!ok) return;
      try {
        await apiRequest(`/api/containment-sorts/${sortId}/reject`, {
          method: "POST",
          body: { reason },
        });
        showToast(`Sort #${sortId} rejected. Lot remains QUARANTINED.`, "warning");
        await ctx.refreshRoute();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  if (canFinal) {
    const form = document.getElementById("final-insp-form");
    const btn = document.getElementById("fi-submit-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(btn, async (e) => {
        e.preventDefault();
        const result = document.getElementById("fi-result").value;
        const reason = document.getElementById("fi-reason").value.trim() || null;
        if (result === "FAIL" && !reason) {
          showToast("A reason is mandatory when final inspection is FAIL.", "error");
          return;
        }
        if (result === "FAIL") {
          const ok = await confirmAction({
            title: "Record Final Inspection FAIL",
            message: `Recording FAIL on ${lot.lot_code} will automatically QUARANTINE the lot and propagate to affected descendants.`,
            confirmLabel: "Record FAIL & Quarantine",
            confirmClass: "btn-danger",
          });
          if (!ok) return;
        }
        try {
          const res = await apiRequest(`/api/lots/${lot.id}/final-inspections`, {
            method: "POST",
            body: { result, reason },
          });
          showToast(
            `Final inspection ${res.final_inspection.result} recorded. Status: ${res.lot.quality_status}.`,
            res.quarantine_triggered ? "error" : "success"
          );
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  if (canHold) {
    const form = document.getElementById("manual-hold-form");
    const btn = document.getElementById("manual-hold-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(btn, async (e) => {
        e.preventDefault();
        const reason = document.getElementById("hold-reason").value.trim();
        if (!reason) {
          showToast("Hold reason is required.", "error");
          return;
        }
        try {
          const res = await apiRequest(`/api/lots/${lot.id}/hold`, {
            method: "POST",
            body: { reason },
          });
          showToast(`Manual hold placed. Status: ${res.lot.quality_status}.`, "warning");
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  container.querySelectorAll("[data-release-hold]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const holdId = Number(btn.dataset.releaseHold);
      const reasonInput = window.prompt(
        `Enter mandatory reason to release manual hold #${holdId}:`
      );
      if (reasonInput === null) return;
      const reason = reasonInput.trim();
      if (!reason) {
        showToast("Release reason is required.", "error");
        return;
      }
      try {
        const res = await apiRequest(`/api/lots/${lot.id}/release-hold`, {
          method: "POST",
          body: { reason, hold_event_id: holdId },
        });
        showToast(
          `Hold #${holdId} released. Lot status: ${res.lot.quality_status}.`,
          "success"
        );
        await ctx.refreshRoute();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  if (canManualQuar) {
    const form = document.getElementById("manual-quar-form");
    const btn = document.getElementById("manual-quar-btn");
    form.addEventListener(
      "submit",
      withSubmitLock(btn, async (e) => {
        e.preventDefault();
        const reason = document.getElementById("quar-reason").value.trim();
        if (!reason) {
          showToast("Quarantine reason is required.", "error");
          return;
        }
        const ok = await confirmAction({
          title: "Place Manual Quarantine",
          message: `Quarantine ${lot.lot_code} and propagate to affected descendants? Clearance will require a 100% containment sort approved by Vikram.`,
          confirmLabel: "Quarantine Lot",
          confirmClass: "btn-danger",
        });
        if (!ok) return;
        try {
          const res = await apiRequest(`/api/lots/${lot.id}/quarantine`, {
            method: "POST",
            body: { reason },
          });
          showToast(
            `Lot ${res.lot.lot_code} quarantined (${res.propagated_lot_ids.length} affected descendant(s) propagated).`,
            "error"
          );
          await ctx.refreshRoute();
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );
  }

  container.querySelectorAll("[data-cvoid-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const readingId = btn.dataset.cvoidId;
      const val = btn.dataset.cvoidVal;
      const reasonInput = window.prompt(
        `Enter mandatory reason to void reading ${val} (#${readingId}):`
      );
      if (reasonInput === null) return;
      const reason = reasonInput.trim();
      if (!reason) {
        showToast("Void reason is required.", "error");
        return;
      }
      const ok = await confirmAction({
        title: "Void Inspection Reading",
        message: `Void reading ${val} (#${readingId})? Voiding never clears QUARANTINED status.`,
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
