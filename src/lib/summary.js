// Numbers for the dashboard, straight from the document records (before / without a calculation).
const n = (v) => (v === null || v === undefined || v === "" ? 0 : Number(v) || 0);

export function summarize(kase) {
  const docs = (kase?.documents || []).map((d) => ({ ...d, r: d.record || {} }));
  const f16 = docs.filter((d) => d.doc_type === "form16");
  const a26 = docs.filter((d) => d.doc_type === "form26as");
  const bank = docs.filter((d) => d.doc_type === "bank_statement");
  const rows = a26.flatMap((d) => (d.r.form26as?.deductors || []).flatMap((x) => x.rows || []));
  const sec = (r) => String(r.section || "").toUpperCase();

  const salary = f16.reduce((s, d) => s + n(d.r.form16?.amount_paid), 0)
    || rows.filter((r) => sec(r).startsWith("192")).reduce((s, r) => s + n(r.amount_paid), 0);
  const tds = a26.length
    ? rows.reduce((s, r) => s + n(r.tds_deducted), 0)
    : f16.reduce((s, d) => s + n(d.r.form16?.tds_deducted), 0);
  const fdInterest = rows.filter((r) => sec(r).startsWith("194A")).reduce((s, r) => s + n(r.amount_paid), 0);
  const sbInterest = bank.reduce((s, d) => s + n(d.r.bank_statement?.savings_interest), 0);
  const flags = docs.reduce((s, d) => s + (d.r.review?.flags?.length || 0), 0);
  const partB = f16.find((d) => d.r.part_b)?.r.part_b;
  return { docs, salary, tds, fdInterest, sbInterest, flags, partB,
           has: { form16: f16.length > 0, form26as: a26.length > 0, bank: bank.length > 0 } };
}
