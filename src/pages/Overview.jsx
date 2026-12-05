import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { Donut, RegimeBars } from "../components/charts.jsx";
import DocRows from "../components/DocRows.jsx";
import Insights from "../components/Insights.jsx";
import Statement from "../components/Statement.jsx";
import { Button, Notice, PageHeader, SectionTitle, Sheet, Summary } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";
import { buildInsights } from "../lib/insights.js";
import { inr } from "../lib/format.js";
import { summarize } from "../lib/summary.js";

export default function Overview({ kase, go }) {
  const { t, lang } = useT();
  const s = summarize(kase);
  const tax = kase.tax && !kase.tax.error ? kase.tax : null;
  const best = tax ? tax[tax.recommended] : null;
  const R = (r) => t(`regime.${r}`);
  const [sim, setSim] = useState(null);
  const missing = [!s.has.form16 && t("dt.form16"), !s.has.form26as && t("dt.form26as"), !s.has.bank && t("dt.bank_statement")].filter(Boolean);

  useEffect(() => {
    if (!tax) return;
    let live = true;
    api.simulate(kase.id, { points: 3 }).then((r) => live && setSim(r)).catch(() => {});
    return () => { live = false; };
  }, [kase.id, kase.tax]);

  const insights = buildInsights(kase, sim, t).slice(1);       // the verdict block already says which regime wins
  const refund = best && Number(best.refund) > 0, due = best && Number(best.payable) > 0;

  return (
    <div className="space-y-8">
      <PageHeader title={t("ov.title")} sub={t("ov.sub", { n: s.docs.length })}>
        <Button onClick={() => go(tax ? "compare" : "review")}>{t(tax ? "ov.seeComparison" : "ov.checkAndCompare")}</Button>
      </PageHeader>

      {tax && (
        <Sheet className="grid gap-8 p-6 sm:p-8 lg:grid-cols-[1.3fr_1fr] lg:gap-12">
          <div>
            <p className="text-sm font-medium text-primary">{t("cmp.recommended")}</p>
            <h2 className="mt-2 text-2xl font-semibold leading-snug tracking-tight sm:text-[28px]">
              {t(tax.recommended === "new" ? "in.title.new" : "in.title.old")}
            </h2>
            <p className="mt-2 text-ink-soft">
              {tax.savings > 0 ? t("ov.cheaperBy", { r: R(tax.recommended), amt: inr(tax.savings) }) : t("ov.same")}
            </p>
            <div className="mt-6 flex flex-wrap gap-2">
              <Button kind="quiet" onClick={() => go("whatif")}>{t("cmp.tryWhatIf")}</Button>
              <Button kind="ghost" onClick={() => go("review")}>{t("cmp.change")}</Button>
            </div>
          </div>
          <Statement
            lines={[[t("wi.old"), tax.old.total_tax, tax.recommended === "old" ? "text-ink" : "text-ink-soft"],
                    [t("wi.new"), tax.new.total_tax, tax.recommended === "new" ? "text-ink" : "text-ink-soft"],
                    [t("row.tds_paid"), best.tds_paid]]}
            total={[t(refund ? "ov.refund" : due ? "ov.payable" : "cmp.nothing"), refund ? best.refund : best.payable,
                    refund ? "text-verified" : due ? "text-danger" : ""]} />
        </Sheet>
      )}

      <Summary items={[
        { label: t("ov.salary"), money: s.salary, hint: s.has.form16 ? t("dt.form16") : s.salary ? t("dt.form26as") : "" },
        { label: t("ov.tds"), money: s.tds, hint: s.has.form26as ? t("dt.form26as") : t("dt.form16") },
        { label: t("ov.interest"), money: s.fdInterest + s.sbInterest, hint: `${t("dt.form26as")} + ${t("dt.bank_statement")}` },
        { label: t("ov.toCheck"), value: String(s.flags), tone: s.flags ? "bad" : "good", hint: t(s.flags ? "ov.openReview" : "ov.allRight") },
      ]} />

      {missing.length > 0 && (
        <Notice tone="warn">
          {t("ov.missing", { list: missing.join(", ") })}{" "}
          <button className="font-semibold underline" onClick={() => go("documents")}>{t("rv.more")}</button>
        </Notice>
      )}

      {tax && <Insights items={insights} title={t("ov.insights")} />}

      <div className="grid gap-6 lg:grid-cols-5">
        <section className="lg:col-span-3">
          <SectionTitle>{t("ov.chart")}</SectionTitle>
          <Sheet className="p-6">
            {tax ? (
              <>
                <RegimeBars old={tax.old.total_tax} neu={tax.new.total_tax} recommended={tax.recommended} labels={[t("wi.old"), t("wi.new")]} />
                <p className="mt-2 text-center text-sm text-ink-soft">
                  {tax.savings > 0 ? t("ov.cheaperBy", { r: R(tax.recommended), amt: inr(tax.savings) }) : t("ov.same")}
                </p>
              </>
            ) : (
              <div className="grid h-[240px] place-items-center text-center">
                <div>
                  <p className="text-ink-soft">{t("ov.chartEmpty")}</p>
                  <Button kind="quiet" className="mt-4" onClick={() => go("review")}>{t("nav.review")}</Button>
                </div>
              </div>
            )}
          </Sheet>
        </section>
        <section className="lg:col-span-2">
          <SectionTitle>{t("ov.mix")}</SectionTitle>
          <Sheet className="p-6">
            <Donut key={lang} totalLabel={t("income.total")} parts={[
              { label: t("income.salary"), value: s.salary, color: "var(--primary)" },
              { label: t("income.fd"), value: s.fdInterest, color: "var(--auto)" },
              { label: t("income.sb"), value: s.sbInterest, color: "var(--verified)" },
            ].filter((p) => p.value > 0)} />
          </Sheet>
        </section>
      </div>

      <section>
        <SectionTitle>{t("ov.docs")}</SectionTitle>
        <DocRows docs={s.docs} onOpen={() => go("review")} />
        {s.partB && (
          <p className="mt-3 text-sm text-ink-soft">
            {t("ov.partb", { ok: s.partB.checks.filter((c) => c.ok).length, n: s.partB.checks.filter((c) => c.ok !== null).length })}
          </p>
        )}
      </section>
    </div>
  );
}
