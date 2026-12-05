import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { inr } from "../lib/format.js";
import { Icon, Notice, SectionTitle, Sheet, Skeleton } from "./ui.jsx";

/* ITR-1 draft for the department's utility: which regime, is ITR-1 allowed, what is still to fill in */
export default function ItrCard({ kase }) {
  const { t } = useT();
  const [regime, setRegime] = useState(kase.tax?.recommended || "new");
  const [r, setR] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    let live = true;
    setR(null);
    api.itr1(kase.id, regime).then((x) => live && setR(x)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [kase.id, regime, kase.tax?.old?.total_tax, kase.tax?.new?.total_tax]);

  if (err) return null;
  const say = (group, x) => { const k = `itr.${group}.${x.code}`, v = t(k); return v === k ? x.message : v; };
  const c = r?.check;
  const rows = c && [["itr.gti", c.totals.gross_total_income], ["itr.ded", c.totals.deductions], ["itr.ti", c.totals.total_income],
                     ["itr.tax", c.totals.tax], ["itr.tds", c.totals.tds]];
  return (
    <section>
      <SectionTitle aside={t("itr.aside")}>{t("itr.title")}</SectionTitle>
      <Sheet className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div role="radiogroup" aria-label={t("itr.regime")} className="inline-flex rounded-md border border-rule-strong p-0.5 text-sm">
            {["new", "old"].map((g) => (
              <button key={g} role="radio" aria-checked={regime === g} onClick={() => setRegime(g)}
                      className={`rounded px-3 py-1.5 font-medium transition ${regime === g ? "bg-primary text-primary-ink" : "text-ink-soft hover:text-ink"}`}>
                {t("cmp.regime", { r: t(`regime.${g === "new" ? "New" : "Old"}`) })}
                {kase.tax?.recommended === g && <span className="ml-1.5 text-xs opacity-80">★</span>}
              </button>
            ))}
          </div>
          {c && (
            <a href={api.itr1Url(kase.id, regime)} download
               className={`inline-flex items-center gap-2 rounded-md px-4 py-2 text-sm font-medium ${c.eligible ? "bg-primary text-primary-ink hover:bg-primary/90" : "pointer-events-none bg-sheet-2 text-ink-soft"}`}
               aria-disabled={!c.eligible}>
              <Icon name="download" className="h-4 w-4" />{t("itr.download")}
            </a>
          )}
        </div>

        {!c ? <div className="mt-5 space-y-3"><Skeleton className="h-10" /><Skeleton className="h-28" /></div> : (
          <div className="mt-5 grid gap-6 md:grid-cols-2">
            <div className="min-w-0 space-y-3">
              {c.eligible ? <Notice tone="good">{t("itr.ok")}</Notice>
                : <Notice tone="error">{t("itr.no")} {c.reasons.map((x) => say("r", x)).join("; ")}</Notice>}
              <dl className="text-sm">
                {rows.map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-4 border-b border-rule py-2">
                    <dt className="text-ink-soft">{t(k)}</dt><dd className="num">{inr(v)}</dd>
                  </div>
                ))}
                <div className="row-final flex justify-between gap-4 pt-2.5 font-semibold">
                  <dt>{c.totals.refund ? t("cmp.refund") : t("cmp.payable")}</dt>
                  <dd className={`num ${c.totals.refund ? "text-verified" : "text-danger"}`}>{inr(c.totals.refund || c.totals.payable)}</dd>
                </div>
              </dl>
            </div>
            <div className="min-w-0 space-y-4 text-sm">
              <div>
                <p className="font-medium">{t("itr.complete")}</p>
                <ul className="mt-1.5 list-disc space-y-1 pl-5 text-ink-soft">{c.to_complete.map((x) => <li key={x.code}>{say("tc", x)}</li>)}</ul>
              </div>
              {c.warnings.length > 0 && (
                <div>
                  <p className="font-medium">{t("itr.check")}</p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-5 text-ink-soft">{c.warnings.map((x) => <li key={x.code}>{say("w", x)}</li>)}</ul>
                </div>
              )}
              <p className="text-xs leading-relaxed text-ink-soft">
                {c.validated ? (c.valid ? t("itr.schemaOk", { f: c.schema }) : t("itr.schemaBad", { f: c.schema, n: c.schema_error_count }))
                  : t("itr.noSchema")} {t("itr.how")}
              </p>
            </div>
          </div>
        )}
      </Sheet>
    </section>
  );
}
