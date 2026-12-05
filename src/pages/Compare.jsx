import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { Waterfall } from "../components/charts.jsx";
import Insights from "../components/Insights.jsx";
import ExportLinks from "../components/ExportLinks.jsx";
import ItrCard from "../components/ItrCard.jsx";
import WhyCard from "../components/WhyCard.jsx";
import { AnimatedNumber, Button, Icon, Notice, SectionTitle, Sheet } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";
import { buildInsights } from "../lib/insights.js";
import { inr } from "../lib/format.js";

const ROWS = ["gross_total_income", "deductions", "taxable_income", "slab_tax", "rebate_87a", "surcharge", "cess", "total_tax", "tds_paid"];
const Cap = (r) => (r === "new" ? "New" : "Old");

function settle(side, t) {
  return Number(side.refund) > 0 ? [t("cmp.refund"), side.refund, "text-verified"]
    : Number(side.payable) > 0 ? [t("cmp.payable"), side.payable, "text-danger"] : [t("cmp.nothing"), 0, "text-ink-soft"];
}

function Column({ regime, side, best, t }) {
  const [label, amt, cls] = settle(side, t);
  return (
    <div className={`p-6 sm:p-7 ${best ? "bg-primary-soft/40" : ""}`}>
      <div className="flex items-center justify-between gap-3">
        <h3 className="flex items-center gap-2 text-base font-semibold">
          <span className="h-2.5 w-2.5 rounded-sm" style={{ background: best ? "var(--primary)" : "var(--stone)" }} />
          {t("cmp.regime", { r: t(`regime.${Cap(regime)}`) })}
        </h3>
        {best && <span className="rounded bg-primary px-2 py-0.5 text-xs font-medium text-primary-ink">{t("cmp.recommended")}</span>}
      </div>
      <dl className="mt-5 text-sm">
        {ROWS.map((k) => {
          const total = k === "total_tax";
          return (
            <div key={k} className={`flex justify-between gap-4 py-2 ${total ? "row-total font-semibold" : "border-b border-rule"}`}>
              <dt className={total ? "" : "text-ink-soft"}>{t(`row.${k}`)}</dt>
              <dd className="num">{inr(side[k])}</dd>
            </div>
          );
        })}
        <div className="row-final mt-3 flex justify-between gap-4 border-t border-rule pb-2.5 pt-3 text-base font-semibold">
          <dt>{label}</dt><dd className={`num ${cls}`}>{inr(amt)}</dd>
        </div>
      </dl>
    </div>
  );
}

export default function Compare({ kase, go, startOver }) {
  const { t, lang } = useT();
  const tax = kase.tax;
  const [sim, setSim] = useState(null);
  useEffect(() => {
    if (!tax || tax.error) return;
    let live = true;
    api.simulate(kase.id, { points: 3 }).then((r) => live && setSim(r)).catch(() => {});
    return () => { live = false; };
  }, [kase.id, kase.tax]);

  if (!tax) return <p><button className="underline" onClick={() => go("review")}>{t("nav.review")}</button></p>;
  if (tax.error) return <Notice tone="error">{tax.error}. {t("wi.na")}</Notice>;

  const rec = tax.recommended, best = tax[rec];
  const R = (r) => t(`regime.${r}`);
  const warn = (kase.cross_checks || []).filter((c) => c.level !== "info");
  const fine = (kase.cross_checks || []).filter((c) => c.level === "info");
  const [sLabel, sAmt] = settle(best, t);
  const insights = buildInsights(kase, sim, t).slice(1);   // the hero already says which regime wins

  return (
    <div className="space-y-8">
      <Sheet className="grid gap-8 p-6 sm:p-9 lg:grid-cols-[1fr_auto] lg:items-end">
        <div className="max-w-xl">
          <p className="text-sm text-ink-soft">{t("shell.ay")}</p>
          <h1 className="mt-2 text-[26px] font-semibold leading-tight tracking-tight sm:text-[32px]">
            {tax.savings > 0 ? t("cmp.saves", { r: R(rec) }) : t("cmp.same")}
          </h1>
          {tax.savings > 0 && (
            <p className="num mt-3 text-5xl font-semibold tracking-tight text-primary sm:text-6xl">
              <span className="ledger-total"><AnimatedNumber value={tax.savings} /></span>
            </p>
          )}
          <p className="mt-5 text-ink-soft">{t(rec === "new" ? "cmp.default" : "cmp.optOld")}</p>
          <div className="mt-6 flex flex-wrap gap-2">
            <a href={api.reportUrl(kase.id, lang)} className="inline-flex items-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-ink hover:bg-primary/90">
              <Icon name="download" className="h-4 w-4" />{t("cmp.download")}
            </a>
            <Button kind="quiet" onClick={() => go("whatif")}><Icon name="sliders" className="h-4 w-4" />{t("cmp.tryWhatIf")}</Button>
            <Button kind="ghost" onClick={() => go("review")}>{t("cmp.change")}</Button>
          </div>
        </div>
        <div className="rounded-lg border border-rule bg-sheet-2 px-6 py-5 lg:min-w-64">
          <p className="text-sm text-ink-soft">{sLabel}</p>
          <p className={`num mt-1 text-3xl font-semibold ${Number(best.refund) > 0 ? "text-verified" : Number(best.payable) > 0 ? "text-danger" : ""}`}>{inr(sAmt)}</p>
          <p className="mt-1 text-xs text-ink-soft">{t("ov.afterTds")}</p>
        </div>
      </Sheet>

      {kase.status === "review" && (
        <Notice tone="warn">
          {t("cmp.stillCheck")}{" "}
          <button className="font-semibold underline" onClick={() => go("review")}>{t("cmp.correct")}</button>
        </Notice>
      )}
      {warn.length > 0 && (
        <Notice tone="warn">
          <p className="font-semibold">{t("cmp.lookFirst")}</p>
          <ul className="mt-1 list-disc space-y-1 pl-5">{warn.map((c, i) => <li key={i}>{c.message}</li>)}</ul>
        </Notice>
      )}

      <Insights items={insights} title={t("ov.insights")} />

      <WhyCard steps={tax.explain} />

      <Sheet className="grid overflow-hidden md:grid-cols-2 md:divide-x md:divide-rule">
        <Column regime="old" side={tax.old} best={rec === "old"} t={t} />
        <Column regime="new" side={tax.new} best={rec === "new"} t={t} />
      </Sheet>

      <div className="grid gap-6 lg:grid-cols-2">
        <Sheet className="p-6">
          <h2 className="text-base font-semibold">{t("cmp.how", { r: R(rec) })}</h2>
          <div className="mt-5">
            <Waterfall steps={[
              { label: t("row.gross_total_income"), value: best.gross_total_income, bar: "var(--stone)" },
              { label: t("row.deductions"), value: best.deductions, sign: "− ", bar: "var(--verified)" },
              { label: t("row.taxable_income"), value: best.taxable_income, total: true },
              { label: t("row.total_tax"), value: best.total_tax, bar: "var(--danger)" },
              { label: t("row.tds_paid"), value: best.tds_paid, sign: "− ", bar: "var(--auto)" },
              Number(best.refund) > 0
                ? { label: t("row.refund"), value: best.refund, total: true, color: "text-verified", bar: "var(--verified)" }
                : { label: t("row.payable"), value: best.payable, total: true, color: "text-danger", bar: "var(--danger)" },
            ]} />
          </div>
        </Sheet>

        <Sheet className="p-6">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2">
            <h2 className="text-base font-semibold">{t("cmp.sources")}</h2>
            <ExportLinks id={kase.id} />
          </div>
          <table className="mt-4 w-full text-sm">
            <tbody>
              {tax.inputs_used.filter((i) => Number(i.amount)).map((i, n) => (
                <tr key={n} className="border-b border-rule last:border-0">
                  <th scope="row" className="py-2 pr-3 text-left font-medium">{i.item}</th>
                  <td className="num whitespace-nowrap py-2 text-right">{inr(i.amount)}</td>
                  <td className={`py-2 pl-3 text-right text-xs ${/verified/i.test(i.source) ? "text-verified" : "text-ink-soft"}`}>{i.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {(fine.length > 0 || tax.notes?.length > 0) && (
            <ul className="mt-4 space-y-1 text-sm text-ink-soft">
              {fine.map((c, i) => <li key={`c${i}`} className="flex gap-2"><Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-verified" />{c.message}</li>)}
              {tax.notes?.map((n, i) => <li key={`n${i}`}>{n}</li>)}
            </ul>
          )}
        </Sheet>
      </div>

      <ItrCard kase={kase} />

      <div className="flex justify-end">
        <Button kind="ghost" onClick={startOver}><Icon name="plus" className="h-4 w-4" />{t("pal.new")}</Button>
      </div>
    </div>
  );
}
