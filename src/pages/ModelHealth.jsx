import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { Notice, PageHeader, SectionTitle, Sheet, Skeleton, Summary } from "../components/ui.jsx";

const DOC = { form16: "Form 16", form26as: "Form 26AS", bank_statement: "Bank statement", other: "Other", unreadable: "Unreadable" };
const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);
const num = (x, d = 2) => (x === null || x === undefined ? "–" : Number(x).toFixed(d));

/* admins only: how the CNN, LayoutLMv3, spaCy and the Part B reader are doing on real uploads */
export default function ModelHealth({ setError }) {
  const { t } = useT();
  const [days, setDays] = useState(7);
  const [r, setR] = useState(null);

  useEffect(() => {
    setR(null);
    api.modelHealth(days).then(setR).catch((e) => { setError(e); setR(false); });
  }, [days]);

  const o = r?.overall, prev = r?.previous_window;
  const confDelta = o?.layout_conf_avg != null && prev?.layout_conf_avg != null ? o.layout_conf_avg - prev.layout_conf_avg : null;
  const maxDay = Math.max(1, ...(r?.daily || []).map((d) => d.documents + d.corrections));

  return (
    <div className="space-y-8">
      <PageHeader title={t("md.title")} sub={t("md.sub")}>
        <label className="flex items-center gap-2 text-sm text-ink-soft">
          {t("md.window")}
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded-md border border-rule-strong bg-sheet px-2 py-1.5 text-ink">
            {[7, 30, 90].map((d) => <option key={d} value={d}>{t("md.days", { n: d })}</option>)}
          </select>
        </label>
      </PageHeader>

      {r === null && <div className="space-y-4"><Skeleton className="h-24" /><Skeleton className="h-48" /></div>}
      {r && (
        <>
          {r.alerts.length > 0 && (
            <div className="space-y-2">
              {r.alerts.map((a) => <Notice key={a.code + a.message} tone={a.level === "error" ? "error" : "warn"}>{a.message}</Notice>)}
            </div>
          )}
          {r.alerts.length === 0 && o.documents > 0 && <Notice tone="good">{t("md.noAlerts")}</Notice>}

          <Summary items={[
            { label: t("md.docs"), value: o.documents, hint: o.failed ? t("md.failed", { n: o.failed }) : t("md.noneFailed") },
            { label: t("md.time"), value: o.seconds_avg != null ? `${o.seconds_avg}s` : "–", hint: t("md.p95", { s: o.seconds_p95 ?? "–" }) },
            { label: t("md.conf"), value: num(o.layout_conf_avg), tone: confDelta != null && confDelta < -0.05 ? "bad" : undefined,
              hint: confDelta == null ? t("md.noPrev") : t("md.vsPrev", { d: `${confDelta >= 0 ? "+" : ""}${confDelta.toFixed(2)}` }) },
            { label: t("md.partb"), value: pct(o.part_b.fully_verified_rate),
              hint: t("md.partbHint", { ok: o.part_b.checks_ok, n: o.part_b.checks_total }) },
          ]} />

          <section>
            <SectionTitle>{t("md.byType")}</SectionTitle>
            <Sheet className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead className="border-b border-rule text-left text-xs text-ink-soft">
                  <tr>{["md.c.type", "md.c.docs", "md.c.typeConf", "md.c.unsure", "md.c.time", "md.c.fields", "md.c.conf", "md.c.low", "md.c.agreed", "md.c.review"]
                    .map((k, i) => <th key={k} className={`px-4 py-2.5 font-medium ${i ? "text-right" : ""}`}>{t(k)}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-rule">
                  {r.by_doc_type.map((d) => (
                    <tr key={d.doc_type} className="num">
                      <td className="px-4 py-2.5 font-medium">{DOC[d.doc_type] || d.doc_type}</td>
                      <td className="px-4 py-2.5 text-right">{d.documents}{d.failed ? <span className="text-danger"> +{d.failed}</span> : ""}</td>
                      <td className="px-4 py-2.5 text-right">{num(d.doctype_conf_avg)}</td>
                      <td className="px-4 py-2.5 text-right">{pct(d.doctype_uncertain_rate)}</td>
                      <td className="px-4 py-2.5 text-right">{d.seconds_avg != null ? `${d.seconds_avg}s` : "–"}</td>
                      <td className="px-4 py-2.5 text-right">{d.fields_avg ?? "–"}</td>
                      <td className="px-4 py-2.5 text-right">{num(d.layout_conf_avg)}</td>
                      <td className="px-4 py-2.5 text-right">{pct(d.low_conf_share)}</td>
                      <td className="px-4 py-2.5 text-right">{pct(d.spacy_agreed_share)}</td>
                      <td className="px-4 py-2.5 text-right">{pct(d.review_rate)}</td>
                    </tr>
                  ))}
                  {r.by_doc_type.length === 0 && <tr><td colSpan={10} className="px-4 py-6 text-center text-ink-soft">{t("md.empty")}</td></tr>}
                </tbody>
              </table>
            </Sheet>
          </section>

          <div className="grid grid-cols-1 gap-8 lg:grid-cols-[1.4fr_1fr]">
            <section className="min-w-0">
              <SectionTitle aside={t("md.corrTotal", { n: r.corrections.total })}>{t("md.fields")}</SectionTitle>
              <Sheet className="overflow-x-auto">
                <table className="w-full min-w-[480px] text-sm">
                  <thead className="border-b border-rule text-left text-xs text-ink-soft">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">{t("md.c.field")}</th>
                      <th className="px-4 py-2.5 text-right font-medium">{t("md.c.corr")}</th>
                      <th className="px-4 py-2.5 text-right font-medium">{t("md.c.rate")}</th>
                      <th className="px-4 py-2.5 text-right font-medium">{t("md.c.modelConf")}</th>
                      <th className="px-4 py-2.5 font-medium">{t("md.c.model")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule">
                    {r.corrections.fields.slice(0, 12).map((f) => (
                      <tr key={f.doc_type + f.field}>
                        <td className="px-4 py-2.5"><span className="font-mono text-[13px]">{f.field}</span>
                          <span className="block text-xs text-ink-soft">{DOC[f.doc_type] || f.doc_type}</span></td>
                        <td className="num px-4 py-2.5 text-right">{f.corrections}</td>
                        <td className={`num px-4 py-2.5 text-right ${(f.rate || 0) > 0.2 ? "font-semibold text-danger" : ""}`}>{pct(f.rate)}</td>
                        <td className="num px-4 py-2.5 text-right">{num(f.model_conf_avg)}</td>
                        <td className="px-4 py-2.5 text-xs text-ink-soft">{Object.entries(f.by_source).map(([k, v]) => `${k} ${v}`).join(", ")}</td>
                      </tr>
                    ))}
                    {r.corrections.fields.length === 0 && <tr><td colSpan={5} className="px-4 py-6 text-center text-ink-soft">{t("md.noCorr")}</td></tr>}
                  </tbody>
                </table>
              </Sheet>
            </section>

            <section className="min-w-0 space-y-8">
              <div>
                <SectionTitle>{t("md.daily")}</SectionTitle>
                <Sheet className="p-5">
                  {r.daily.length === 0 ? <p className="text-sm text-ink-soft">{t("md.empty")}</p> : (
                    <div className="flex h-36 items-end gap-1.5" role="img" aria-label={t("md.daily")}>
                      {r.daily.map((d) => (
                        <div key={d.date} className="group relative flex h-full min-w-0 flex-1 flex-col justify-end"
                             title={`${d.date}: ${d.documents} docs, ${d.corrections} corrections, conf ${num(d.layout_conf_avg)}`}>
                          <div className="w-full rounded-t-sm bg-primary/80" style={{ height: `${(100 * d.documents) / maxDay}%` }} />
                          {d.corrections > 0 && <div className="w-full bg-suggest" style={{ height: `${(100 * d.corrections) / maxDay}%` }} />}
                        </div>
                      ))}
                    </div>
                  )}
                  <p className="mt-3 flex gap-4 text-xs text-ink-soft">
                    <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-primary/80" />{t("md.docs")}</span>
                    <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-suggest" />{t("md.c.corr")}</span>
                  </p>
                </Sheet>
              </div>
              <div>
                <SectionTitle>{t("md.samples")}</SectionTitle>
                <Sheet className="divide-y divide-rule text-sm">
                  {Object.keys(r.corrections.training_samples).length === 0 && <p className="px-5 py-4 text-ink-soft">{t("md.noCorr")}</p>}
                  {Object.entries(r.corrections.training_samples).map(([k, v]) => (
                    <div key={k} className="flex justify-between px-5 py-2.5"><span className="text-ink-soft">{t(`md.s.${k}`)}</span><span className="num font-medium">{v}</span></div>
                  ))}
                </Sheet>
              </div>
            </section>
          </div>
          <p className="text-xs leading-relaxed text-ink-soft">{t("md.note")}</p>
        </>
      )}
    </div>
  );
}
