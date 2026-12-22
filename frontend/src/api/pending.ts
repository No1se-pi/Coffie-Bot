// Persist only the command locator, never the request, an access token or a QR.
export type Pending = {
  kind: string;
  key: string;
  diagnostic: string;
  started: number;
};
export const changed = "coffie:pending";
const slot = (actor: string) => "coffie.pending.v1." + actor;
const kinds: Record<string, string> = {
  "/staff/operations/purchase": "purchase_accrual",
  "/staff/operations/accrual": "purchase_accrual",
  "/staff/operations/redemption": "points_redemption",
  "/staff/operations/visits": "visit_mark",
  "/staff/operations/stamps": "stamp_added",
  "/orders": "order",
  "/staff/receipts": "receipt",
  "/me/staff-benefits/purchases": "benefit",
  "/subscription-purchases": "pass_purchase",
  "/admin/subscriptions/issue": "pass_issue",
  "/admin/bulk-bonus/confirm": "bulk",
};
export function kindFor(path: string) {
  if (/^\/staff\/receipts\/[^/]+$/.test(path)) return "receipt_edit";
  if (path.endsWith("/adjustments")) return "admin_adjustment";
  if (path.endsWith("/purchase-with-points")) return "points_product_purchase";
  if (/^\/staff\/subscriptions\/[^/]+\/use$/.test(path)) return "pass_use";
  return kinds[path];
}
export function readPending(actor: string): Pending | null {
  const raw = localStorage.getItem(slot(actor));
  if (!raw) return null;
  const p = JSON.parse(raw) as Pending;
  if (
    !/^[a-f0-9-]{36}$/i.test(p.key) ||
    !/^CF-[A-F0-9]{12}$/.test(p.diagnostic) ||
    !Number.isFinite(p.started) ||
    !/^[a-z_]{1,32}$/.test(p.kind)
  )
    throw Error("Повреждён код операции");
  return p;
}
export function savePending(actor: string, p: Pending) {
  localStorage.setItem(slot(actor), JSON.stringify(p));
  return readPending(actor)?.key === p.key;
}
export function releasePending(actor: string, key: string) {
  if (readPending(actor)?.key === key) localStorage.removeItem(slot(actor));
  window.dispatchEvent(new Event(changed));
}
