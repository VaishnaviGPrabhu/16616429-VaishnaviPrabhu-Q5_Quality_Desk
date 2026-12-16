/**
 * Data-driven Dashboard derived strictly from backend /api/lots and /api/activity.
 */

import { apiRequest, esc, formatTime, statusBadge } from "/static/js/api.js";

export async function renderDashboard(container, ctx) {
  const [lots, activity] = await Promise.all([
    apiRequest("/api/lots"),
    apiRequest("/api/activity?limit=12"),
  ]);

  const totalLots = lots.length;
  const openLots = lots.filter((l) => l.quality_status === "OPEN").length;
  const quarantinedLots = lots.filter((l) => l.quality_status === "QUARANTINED").length;
  const onHoldLots = lots.filter((l) => l.quality_status === "ON_HOLD").length;
  const reworkLots = lots.filter(
    (l) => l.lot_type === "REWORK" || l.rework_qty > 0
  ).length;
  const packedLots = lots.filter(
    (l) => l.lot_type === "GOOD_PACKED" && l.packed_good_qty > 0
  ).length;
  const totalReleasedQty = lots.reduce((sum, l) => sum + l.released_good_qty, 0);

  const attentionLots = lots.filter(
    (l) => l.quality_status === "QUARANTINED" || l.quality_status === "ON_HOLD"
  );

  container.innerHTML = `
    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">Total Lots</div>
        <div class="kpi-value">${totalLots}</div>
      </div>
      <div class="kpi-card status-open">
        <div class="kpi-label">Open Lots</div>
        <div class="kpi-value">${openLots}</div>
      </div>
      <div class="kpi-card status-scrap">
        <div class="kpi-label">Quarantined Lots</div>
        <div class="kpi-value">${quarantinedLots}</div>
      </div>
      <div class="kpi-card status-rework">
        <div class="kpi-label">Lots On Hold</div>
        <div class="kpi-value">${onHoldLots}</div>
      </div>
      <div class="kpi-card status-rework">
        <div class="kpi-label">Rework Lots / Active</div>
        <div class="kpi-value">${reworkLots}</div>
      </div>
      <div class="kpi-card status-pass">
        <div class="kpi-label">Packed Good Lots</div>
        <div class="kpi-value">${packedLots}</div>
      </div>
      <div class="kpi-card status-pass">
        <div class="kpi-label">Released Good Units</div>
        <div class="kpi-value">${totalReleasedQty}</div>
      </div>
    </div>

    <div class="grid-2">
      <section class="card">
        <div class="card-header">
          <h3>Lots Requiring Attention (${attentionLots.length})</h3>
          <button class="btn btn-outline btn-sm" type="button" id="dash-go-containment">
            Open Containment Desk
          </button>
        </div>
        ${
          attentionLots.length === 0
            ? `<div class="empty-state">No lots are currently quarantined or on hold.</div>`
            : `<div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Lot</th>
                      <th>Part</th>
                      <th>Status</th>
                      <th>Reason / Blocked Qty</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${attentionLots
                      .map((l) => {
                        const blocked =
                          l.uninspected_qty +
                          l.available_pass_qty +
                          l.packed_good_qty +
                          l.rework_qty;
                        return `
                          <tr>
                            <td class="mono strong">${esc(l.lot_code)}</td>
                            <td class="mono">${esc(l.part_number)}</td>
                            <td>${statusBadge(l.quality_status)}</td>
                            <td>
                              <div>${esc(l.quarantine_reason || "Hold / Review active")}</div>
                              <div class="small muted">Blocked on-hand: <span class="mono">${blocked}</span></div>
                            </td>
                            <td>
                              <div class="btn-group">
                                <button class="btn btn-outline btn-sm" data-nav-lot="${l.id}" type="button">Detail</button>
                                <button class="btn btn-primary btn-sm" data-nav-containment="${l.id}" type="button">Resolve</button>
                              </div>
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

      <section class="card">
        <div class="card-header">
          <h3>Pending Containment Sorts &amp; Approvals (${activity.pending_sorts.length})</h3>
          <button class="btn btn-outline btn-sm" type="button" id="dash-go-lots">
            View All Lots
          </button>
        </div>
        ${
          activity.pending_sorts.length === 0
            ? `<div class="empty-state">No in-progress or pending-approval containment sorts.</div>`
            : `<div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Sort</th>
                      <th>Lot</th>
                      <th>Coverage</th>
                      <th>Status</th>
                      <th>Performer</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${activity.pending_sorts
                      .map(
                        (s) => `
                        <tr>
                          <td class="mono">#${s.id}</td>
                          <td class="mono strong">${esc(s.lot_code)}</td>
                          <td class="mono">${s.inspected_qty} / ${s.affected_qty}</td>
                          <td>${statusBadge(s.status)}</td>
                          <td>${esc(s.performed_by_name)}</td>
                        </tr>
                      `
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
        }
      </section>
    </div>

    <div class="grid-2">
      <section class="card">
        <div class="card-header">
          <h3>Recent Inspection Activity</h3>
          <button class="btn btn-outline btn-sm" type="button" id="dash-go-inspect">
            Inspection Desk
          </button>
        </div>
        ${
          activity.recent_readings.length === 0
            ? `<div class="empty-state">No inspection readings recorded yet.</div>`
            : `<div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Lot</th>
                      <th>Seq</th>
                      <th>Value (mm)</th>
                      <th>Result</th>
                      <th>Qty</th>
                      <th>Inspector</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${activity.recent_readings
                      .map(
                        (r) => `
                        <tr>
                          <td class="mono">${esc(r.lot_code)}</td>
                          <td class="mono">#${r.sequence_no}</td>
                          <td class="mono">${esc(r.measured_value)}</td>
                          <td>
                            ${statusBadge(r.classification)}
                            ${r.is_terminal_scrap ? `<span class="badge badge-scrap">TERMINAL</span>` : ""}
                            ${!r.is_valid ? `<span class="badge badge-voided">VOIDED</span>` : ""}
                          </td>
                          <td class="mono">${r.quantity}</td>
                          <td>${esc(r.inspector_name)}</td>
                        </tr>
                      `
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
        }
      </section>

      <section class="card">
        <div class="card-header">
          <h3>Recent Lot Events</h3>
        </div>
        ${
          activity.recent_events.length === 0
            ? `<div class="empty-state">No audit events recorded yet.</div>`
            : `<div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Lot</th>
                      <th>Event</th>
                      <th>Actor</th>
                    </tr>
                  </thead>
                  <tbody>
                    ${activity.recent_events
                      .map(
                        (ev) => `
                        <tr>
                          <td class="small muted">${esc(formatTime(ev.created_at))}</td>
                          <td class="mono">${esc(ev.lot_code)}</td>
                          <td><span class="badge badge-neutral">${esc(ev.event_type)}</span></td>
                          <td>${esc(ev.actor_name || "System")}</td>
                        </tr>
                      `
                      )
                      .join("")}
                  </tbody>
                </table>
              </div>`
        }
      </section>
    </div>
  `;

  document.getElementById("dash-go-containment").addEventListener("click", () => {
    ctx.navigate("containment");
  });
  document.getElementById("dash-go-lots").addEventListener("click", () => {
    ctx.navigate("lots");
  });
  document.getElementById("dash-go-inspect").addEventListener("click", () => {
    ctx.navigate("inspections");
  });
  container.querySelectorAll("[data-nav-lot]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(`lots/${btn.dataset.navLot}`));
  });
  container.querySelectorAll("[data-nav-containment]").forEach((btn) => {
    btn.addEventListener("click", () =>
      ctx.navigate(`containment/${btn.dataset.navContainment}`)
    );
  });
}
