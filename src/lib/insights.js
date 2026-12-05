// Plain-language insights from the result (+ the simulator's break-even). Text comes from i18n.
import { inr } from "./format.js";

const n = (v) => Number(v) || 0;

export function buildInsights(kase, sim, t) {
  const tax = kase?.tax;
  if (!tax || tax.error) return [];
  const rec = tax.recommended, best = tax[rec], out = [];
  const R = (r) => t(`regime.${r}`);

  out.push({
    tone: "primary", icon: "scale",
    title: t(rec === "new" ? "in.title.new" : "in.title.old"),
    body: tax.savings > 0 ? t("in.body.regime", { amt: inr(tax.savings), r: R(rec) }) : t("cmp.same"),
  });
  if (n(best.refund) > 0) {
    out.push({ tone: "good", icon: "wallet", title: t("in.title.refund"),
      body: t("in.body.refund", { tds: inr(best.tds_paid), tax: inr(best.total_tax), ref: inr(best.refund) }) });
  } else if (n(best.payable) > 0) {
    out.push({ tone: "bad", icon: "alert", title: t("in.title.payable"),
      body: t("in.body.payable", { tds: inr(best.tds_paid), tax: inr(best.total_tax), pay: inr(best.payable) }) });
  }
  if (sim && rec === "new") {
    const be = sim.breakeven_deductions;
    out.push({ tone: "info", icon: "sliders", title: t("in.title.be"),
      body: be === null ? t("in.body.beNever")
        : t("in.body.be", { be: inr(be), now: inr(n(sim.deductions_now) + n(sim.hra_exempt)) }) });
  }
  const c80 = n(sim?.inputs?.["80c"]);
  if (rec === "old" && c80 < 150000) {
    out.push({ tone: "info", icon: "spark", title: t("in.title.80c"), body: t("in.body.80c", { amt: inr(150000 - c80) }) });
  }
  const flags = (kase.documents || []).reduce((s, d) => s + (d.record?.review?.flags?.length || 0), 0);
  if (flags) out.push({ tone: "warn", icon: "alert", title: t("in.title.check"), body: t("in.body.check", { n: flags }) });
  if ((kase.cross_checks || []).some((c) => c.check === "tds_26as" && c.level === "info")) {
    out.push({ tone: "good", icon: "check", title: t("in.title.match"), body: t("in.body.match") });
  }
  return out;
}
