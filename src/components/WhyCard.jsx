import { useT } from "../i18n.jsx";
import { inr } from "../lib/format.js";
import { Sheet } from "./ui.jsx";

const SECTION = { "80c": "80C", "80d": "80D", "80d_parents": "80D (parents)", "80ccd_1b": "80CCD(1B)", "80tta": "80TTA",
                  "80e": "80E", "80g": "80G" };

/* "Why this result?": the backend sends steps as codes + numbers (tax/explain.py); the sentences live in i18n */
function sentence(s, t) {
  const R = (r) => t(`regime.${r}`);
  switch (s.code) {
    case "income":
      return s.salary && s.other ? t("why.income.mixed", { total: inr(s.total), salary: inr(s.salary), other: inr(s.other) })
        : s.salary ? t("why.income.salary", { total: inr(s.total) }) : t("why.income.other", { total: inr(s.total) });
    case "standard": {
      const extra = (s.exempt || 0) + (s.ptax || 0);
      return t("why.standard", { new: inr(s.new), old: inr(s.old) }) + (extra ? t("why.standard.extra", { extra: inr(extra) }) : "");
    }
    case "deductions":
      return t("why.deductions", { list: (s.sections || []).map((k) => SECTION[k] || k).join(", ") || "80C", old: inr(s.old) });
    case "no_deductions": return t("why.no_deductions");
    case "taxable": return t("why.taxable", { old: inr(s.old), new: inr(s.new) });
    case "slabs": return t("why.slabs", { old: inr(s.old), new: inr(s.new) });
    case "rebate": return t(`why.rebate.${s.regime}${s.zero ? ".zero" : ""}`, { amount: inr(s.amount) });
    case "relief": return t("why.relief", { amount: inr(s.amount), above: inr(s.above) });
    case "surcharge": return t("why.surcharge", { amount: inr(s.amount), r: R(s.regime) });
    case "cess": return t("why.cess", { old: inr(s.old), new: inr(s.new) });
    case "result":
      return s.difference ? t("why.result.win", { old: inr(s.old), new: inr(s.new), r: R(s.winner), diff: inr(s.difference) })
        : t("why.result.same", { old: inr(s.old) });
    default: return null;
  }
}

export default function WhyCard({ steps }) {
  const { t } = useT();
  const items = (steps || []).map((s) => ({ s, text: sentence(s, t) })).filter((x) => x.text);
  if (!items.length) return null;
  return (
    <Sheet className="p-6 sm:p-7">
      <h2 className="text-base font-semibold">{t("why.title")}</h2>
      <p className="mt-1 text-sm text-ink-soft">{t("why.sub")}</p>
      <ol className="mt-5 space-y-0">
        {items.map(({ s, text }, i) => {
          const last = s.code === "result";
          return (
            <li key={`${s.code}-${s.regime || i}`} className="relative grid grid-cols-[28px_1fr] gap-x-3.5 pb-4 last:pb-0">
              {!last && <span aria-hidden className="absolute bottom-0 left-[13.5px] top-7 w-px bg-rule" />}
              <span className={`relative grid h-7 w-7 place-items-center rounded-full text-xs font-semibold ${
                last ? "bg-primary text-primary-ink" : "border border-rule-strong bg-sheet text-ink-soft"}`}>{i + 1}</span>
              <div className="min-w-0 pt-0.5">
                <p className={`text-sm font-semibold ${last ? "text-primary" : ""}`}>{t(`why.t.${s.code}`)}</p>
                <p className="mt-0.5 text-sm leading-relaxed text-ink-soft">{text}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </Sheet>
  );
}
