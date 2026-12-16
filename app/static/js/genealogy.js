/**
 * Lot Genealogy: visual hierarchical tree derived strictly from /api/lots/{id}/genealogy.
 */

import { apiRequest, esc, statusBadge } from "/static/js/api.js";

function renderTreeNode(node, currentId, childrenByParent) {
  const kids = childrenByParent.get(node.id) || [];
  const isCurrent = node.id === currentId;
  return `
    <div class="tree-root">
      <div class="tree-node ${isCurrent ? "current" : ""}">
        <div>
          <div class="mono strong">
            ${esc(node.lot_code)} <span class="small muted">(#${node.id})</span>
            ${isCurrent ? `<span class="badge badge-open">SELECTED</span>` : ""}
          </div>
          <div class="small muted" style="margin-top: 3px;">
            Type: <span class="mono">${esc(node.lot_type)}</span> &middot;
            Cycle: <span class="mono">${node.rework_cycle}</span> &middot;
            Total: <span class="mono strong">${node.total_qty}</span>
            (Uninsp ${node.uninspected_qty}, Pass ${node.available_pass_qty}, Packed ${node.packed_good_qty}, Released ${node.released_good_qty}, Rework ${node.rework_qty}, Scrap ${node.scrap_qty})
          </div>
        </div>
        <div class="btn-group">
          ${statusBadge(node.quality_status)}
          <button class="btn btn-outline btn-sm" data-tree-detail="${node.id}" type="button">Detail</button>
          <button class="btn btn-outline btn-sm" data-tree-focus="${node.id}" type="button">Focus</button>
        </div>
      </div>
      ${
        kids.length > 0
          ? `<div class="tree-branch">
              ${kids.map((k) => renderTreeNode(k, currentId, childrenByParent)).join("")}
            </div>`
          : ""
      }
    </div>
  `;
}

export async function renderGenealogy(container, ctx) {
  const lots = await apiRequest("/api/lots");
  if (lots.length === 0) {
    container.innerHTML = `<div class="empty-state">No lots exist yet.</div>`;
    return;
  }

  let selectedId = ctx.param ? Number(ctx.param) : lots[0].id;
  if (!lots.some((l) => l.id === selectedId)) {
    selectedId = lots[0].id;
  }

  const genealogy = await apiRequest(`/api/lots/${selectedId}/genealogy`);
  const childrenByParent = new Map();
  for (const item of genealogy.family) {
    if (item.parent_lot_id !== null) {
      if (!childrenByParent.has(item.parent_lot_id)) {
        childrenByParent.set(item.parent_lot_id, []);
      }
      childrenByParent.get(item.parent_lot_id).push(item);
    }
  }

  container.innerHTML = `
    <div class="card">
      <div class="card-header">
        <h3>Lot Family Hierarchy</h3>
        <span class="badge badge-pass">Family Conserved Qty: ${genealogy.family_total_qty}</span>
      </div>

      <div class="form-row">
        <div class="form-field">
          <label for="gen-lot-select">Select Lot</label>
          <select id="gen-lot-select">
            ${lots
              .map(
                (l) => `
                <option value="${l.id}" ${l.id === selectedId ? "selected" : ""}>
                  ${esc(l.lot_code)} (${esc(l.lot_type)}, Cycle ${l.rework_cycle}, ${esc(l.quality_status)})
                </option>`
              )
              .join("")}
          </select>
        </div>
        <div class="form-field">
          <label>Lineage Path</label>
          <div class="small" style="padding: 8px 0;">
            ${
              genealogy.ancestors.length === 0
                ? `<span class="mono strong">${esc(genealogy.lot.lot_code)}</span> (Root)`
                : `${genealogy.ancestors
                    .map((a) => `<span class="mono">${esc(a.lot_code)}</span>`)
                    .join(" &rarr; ")} &rarr; <span class="mono strong">${esc(genealogy.lot.lot_code)}</span>`
            }
          </div>
        </div>
      </div>
    </div>

    <section class="card">
      <div class="card-header">
        <h3>Connected Tree (Root: <span class="mono">${esc(genealogy.root.lot_code)}</span>)</h3>
        <span class="small muted">${genealogy.family.length} lot(s) in family</span>
      </div>
      ${renderTreeNode(genealogy.root, genealogy.lot.id, childrenByParent)}
    </section>
  `;

  document.getElementById("gen-lot-select").addEventListener("change", (e) => {
    ctx.navigate(`genealogy/${e.target.value}`);
  });
  container.querySelectorAll("[data-tree-detail]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(`lots/${btn.dataset.treeDetail}`));
  });
  container.querySelectorAll("[data-tree-focus]").forEach((btn) => {
    btn.addEventListener("click", () => ctx.navigate(`genealogy/${btn.dataset.treeFocus}`));
  });
}
