import { useState } from "react";
import { api, followJob } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { DOC_NAMES, FIELD_NAMES, inr } from "../lib/format.js";
import DocViewer, { colorOf } from "./DocViewer.jsx";
import { Badge, Notice, Sheet } from "./ui.jsx";

const TOTALS = { form16: [["amount_paid", "rv.salaryPaid", "AMOUNT_PAID"], ["tds_deducted", "rv.tdsDed", "TDS_DEDUCTED"], ["tds_deposited", "rv.tdsDep", "TDS_DEPOSITED"]] };

function fieldStatus(f, flagged) {
  if (flagged || f.valid === false) return "check";
  if (f.source === "user") return "user";
  if (f.agreed) return "verified";
  return "ok";
}

function EditRow({ field, label, initial, status, note, onSave, focus, setFocus, t }) {
  const [v, setV] = useState(initial ?? "");
  const [saving, setSaving] = useState(false);
  const changed = String(v) !== String(initial ?? "");
  const id = `f-${field}`;
  const on = focus && focus === field;
  return (
    <div className={`grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1.5 border-b border-rule px-4 py-3 transition-colors last:border-0 sm:grid-cols-[minmax(9rem,2fr)_3fr_auto] ${on ? "bg-primary-soft/60" : ""}`}
         onMouseEnter={() => setFocus(field)} onMouseLeave={() => setFocus(null)}>
      <label htmlFor={id} className="flex min-w-0 items-center gap-2 text-sm font-medium text-ink-soft">
        <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: colorOf(field) }} />{label}
      </label>
      <div className="col-span-2 row-start-2 sm:col-span-1 sm:row-start-auto">
        <input id={id} value={v} onChange={(e) => setV(e.target.value)} onFocus={() => setFocus(field)}
               onBlur={async () => { if (changed) { setSaving(true); await onSave(v); setSaving(false); } }}
               onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
               className={`w-full rounded-md border px-2.5 py-1.5 text-sm ${status === "check" ? "border-danger" : "border-rule-strong"}`} />
        {note && <p className="mt-1 text-xs text-danger">{note}</p>}
      </div>
      <div className="row-start-1 text-right sm:row-start-auto">
        {saving ? <span className="text-xs text-ink-soft">{t("rv.saving")}</span> : <Badge status={status} />}
      </div>
    </div>
  );
}

export default function DocumentDetail({ kase, doc, refresh, setError, toast }) {
  const { t } = useT();
  const rec = doc.record || {};
  const flags = rec.review?.flags || [];
  const flagFor = (k) => flags.find((f) => f.field === k)?.reason;
  const dt = rec.doc_type_detail || {};
  const [retyping, setRetyping] = useState(false);
  const [focus, setFocus] = useState(null);

  const save = async (changes) => {
    try { await api.editDocument(kase.id, doc.id, changes); await refresh(); toast?.("good", t("toast.saved")); } catch (e) { setError(e); }
  };
  const retype = async (type) => {
    setRetyping(true);
    try {
      const r = await api.reprocess(kase.id, doc.id, type);
      if (r.job) await followJob(r.job.id, () => {});
      await refresh();
    } catch (e) { setError(e); }
    setRetyping(false);
  };

  const fields = Object.entries(rec.fields || {});
  const other = flags.filter((f) => !(f.field in (rec.fields || {})) && f.field !== "doc_type");
  const hasViewer = (rec.spans || []).length > 0 || doc.pages > 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="truncate text-lg font-semibold">{doc.filename}</h2>
          <p className="text-sm text-ink-soft">{t("rv.readAs", { t: t(`dt.${doc.doc_type}`), p: Math.round((dt.confidence || 0) * 100) })}</p>
        </div>
        <label className="text-sm">
          <span className="mr-2 text-ink-soft">{t("rv.wrongType")}</span>
          <select value={doc.doc_type} disabled={retyping} onChange={(e) => retype(e.target.value)} className="rounded-md border border-rule-strong px-2 py-1.5">
            {Object.keys(DOC_NAMES).map((k) => <option key={k} value={k}>{t(`dt.${k}`)}</option>)}
          </select>
          {retyping && <span className="ml-2 text-ink-soft">{t("rv.rereading")}</span>}
        </label>
      </div>
      {dt.uncertain && <Notice tone="warn">{t("rv.unsure")}</Notice>}

      <div className={`grid gap-6 ${hasViewer ? "xl:grid-cols-2" : ""}`}>
        {hasViewer && (
          <div className="xl:sticky xl:top-20 xl:self-start">
            <DocViewer kase={kase} doc={doc} focus={focus} onFocus={setFocus} />
          </div>
        )}
        <div className="space-y-5">
          {(fields.length > 0 || TOTALS[doc.doc_type]) && (
            <Sheet aria-label={t("rv.fields")}>
              <div>
                  {fields.map(([k, f]) => (
                    <EditRow key={`${doc.id}-${k}-${f.value}`} field={k} label={t(`fld.${k}`) === `fld.${k}` ? (FIELD_NAMES[k] || k) : t(`fld.${k}`)} initial={f.value} t={t}
                             status={fieldStatus(f, flagFor(k))} note={flagFor(k)} focus={focus} setFocus={setFocus}
                             onSave={(v) => save({ fields: { [k]: v } })} />
                  ))}
                  {(TOTALS[doc.doc_type] || []).map(([k, label, field]) => (
                    <EditRow key={`${doc.id}-${k}-${rec[doc.doc_type]?.[k]}`} field={field} label={t(label)} t={t}
                             initial={rec[doc.doc_type]?.[k] ?? ""} status={doc.edited ? "user" : "ok"} focus={focus} setFocus={setFocus}
                             onSave={(v) => save({ [doc.doc_type]: { [k]: v } })} />
                  ))}
              </div>
            </Sheet>
          )}
          {rec.part_b && <PartB pb={rec.part_b} t={t} />}
          {doc.doc_type === "form26as" && <Deductors data={rec.form26as} t={t} />}
          {doc.doc_type === "bank_statement" && <BankSummary data={rec.bank_statement} t={t} />}
          {other.length > 0 && (
            <Notice tone="warn"><ul className="list-disc space-y-1 pl-5">{other.map((f, i) => <li key={i}>{f.reason}</li>)}</ul></Notice>
          )}
        </div>
      </div>
    </div>
  );
}

function PartB({ pb, t }) {
  const real = (pb.checks || []).filter((c) => c.ok !== null);
  const ok = real.filter((c) => c.ok).length;
  return (
    <Notice tone={pb.verified ? "good" : "warn"}>
      <p className="font-semibold">{t(pb.verified ? "rv.partb.ok" : "rv.partb.bad")}</p>
      <p className="mt-1">{t("rv.partb.body", { ok, n: real.length })}{pb.regime_opted && <> {t("rv.partb.regime", { r: t(`regime.${pb.regime_opted}`) })}</>}</p>
      {real.filter((c) => !c.ok).map((c, i) => <p key={i} className="mt-1 text-danger">{c.name}: {c.detail}</p>)}
    </Notice>
  );
}

function Deductors({ data, t }) {
  if (!data?.deductors?.length) return null;
  return (
    <Sheet className="overflow-x-auto">
      <table className="w-full min-w-[30rem] text-sm">
        <caption className="px-4 pt-3 text-left font-semibold">{t("rv.deductor")}</caption>
        <thead className="text-ink-soft"><tr className="border-b border-rule">
          <th className="px-4 py-2 text-left font-medium">{t("fld.ASSESSEE_NAME")}</th>
          <th className="px-4 py-2 text-left font-medium">{t("rv.section")}</th>
          <th className="px-4 py-2 text-right font-medium">{t("rv.paid")}</th>
          <th className="px-4 py-2 text-right font-medium">TDS</th>
        </tr></thead>
        <tbody>{data.deductors.map((d, i) => (
          <tr key={i} className="border-b border-rule last:border-0">
            <td className="px-4 py-2">{d.name || "–"}<span className="block text-xs text-ink-soft">{d.tan}</span></td>
            <td className="px-4 py-2">{(d.sections || []).join(", ")}</td>
            <td className="num px-4 py-2 text-right">{inr(d.total_paid)}</td>
            <td className="num px-4 py-2 text-right">{inr(d.total_tds)}</td>
          </tr>))}
        </tbody>
      </table>
    </Sheet>
  );
}

function BankSummary({ data, t }) {
  if (!data) return null;
  const bc = data.balance_check || {};
  const cells = [["rv.txns", data.transactions?.length ?? 0], ["rv.sbInt", inr(data.savings_interest)],
                 ["rv.closing", inr(data.closing_balance)], ["rv.balance", t("rv.rows", { a: (bc.ok || 0) + (bc.repaired || 0), b: bc.checked || 0 })]];
  return (
    <Sheet className="grid grid-cols-2 gap-4 p-4 text-sm">
      {cells.map(([k, v]) => <div key={k}><p className="text-ink-soft">{t(k)}</p><p className="num text-lg font-semibold">{v}</p></div>)}
    </Sheet>
  );
}
