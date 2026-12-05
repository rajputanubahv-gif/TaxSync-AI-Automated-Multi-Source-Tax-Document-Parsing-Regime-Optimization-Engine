import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { Badge, Button, Icon, Notice, Sheet } from "./ui.jsx";
import { LIMITS, inr } from "../lib/format.js";
import { useT } from "../i18n.jsx";

export const ORDER = ["80c", "80d", "80d_parents", "80ccd_1b", "80tta", "80e", "80g", "professional_tax"];

// rows: { key: { value (string), status, source, evidence, use (bool), original } }
export function buildInputs(rows, ageBand) {
  const out = { age_band: ageBand };
  for (const [k, r] of Object.entries(rows)) {
    const v = String(r.value ?? "").replace(/[,₹\s]/g, "");
    const fromDocs = r.status === "verified" || r.status === "auto";
    if (fromDocs) {
      if (v === "") out[k] = "none";                         // user cleared a document value
      else if (v !== String(r.original)) out[k] = Number(v);  // user corrected it
    } else if (r.status === "suggested") {
      if (r.use && v !== "") out[k] = Number(v);
    } else if (v !== "" && Number(v) > 0) out[k] = Number(v);
  }
  return out;
}

export default function DeductionsPanel({ kase, rows, setRows, setError }) {
  const { t } = useT();
  const [info, setInfo] = useState(null);
  const [open, setOpen] = useState(null);           // null = follow the advice

  useEffect(() => {
    (async () => {
      try {
        const d = await api.deductions(kase.id);
        setInfo(d);
        const r = {};
        for (const k of ORDER) {
          const s = d.values[k];
          const val = s ? String(Math.round(Number(s.value))) : "";
          r[k] = { value: val, original: val, status: s?.status || null, source: s?.source, evidence: s?.evidence || [], use: false };
        }
        setRows(r);
      } catch (e) { setError(e); }
    })();
  }, [kase.id, kase.documents.length]);

  if (!info) return <p className="text-ink-soft">{t("dd.looking")}</p>;
  const set = (k, patch) => setRows({ ...rows, [k]: { ...rows[k], ...patch } });
  const adv = info.advice;
  const skip = adv && !adv.needed;                  // the questions cannot change which regime is cheaper
  const shown = open ?? !skip;
  const pending = ORDER.filter((k) => rows[k]?.status === "suggested" && rows[k]?.value !== "" && !rows[k]?.use);
  const confirmAll = () => setRows(Object.fromEntries(Object.entries(rows).map(([k, r]) => [k, pending.includes(k) ? { ...r, use: true } : r])));
  const advice = !adv ? null
    : adv.reason === "never" ? t(adv.new_zero ? "dd.adv.zero" : "dd.adv.never")
    : adv.reason === "far" ? t("dd.adv.far", { gap: inr(adv.gap) })
    : adv.reason === "close" ? t("dd.adv.close", { gap: inr(adv.gap) })
    : t("dd.adv.oldWins");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="text-xl font-semibold tracking-tight">{t("dd.title")}</h2>
          <p className="mt-1 text-sm leading-relaxed text-ink-soft">{t("dd.sub")}</p>
        </div>
        {skip && (
          <Button kind="quiet" onClick={() => setOpen(!shown)}>
            <Icon name={shown ? "eye" : "edit"} className="h-4 w-4" />{t(shown ? "dd.hide" : "dd.showAnyway")}
          </Button>
        )}
      </div>
      {advice && (
        <Notice tone={skip ? "good" : adv.reason === "close" ? "warn" : "info"}>
          <p className="font-semibold">{t(skip ? "dd.adv.titleSkip" : "dd.adv.titleCheck")}</p>
          <p className="mt-0.5">{advice}</p>
        </Notice>
      )}
      {shown && pending.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-rule bg-sheet px-4 py-3 text-sm">
          <span>{t("dd.pending", { n: pending.length })}</span>
          <Button onClick={confirmAll}><Icon name="check" className="h-4 w-4" />{t("dd.confirmAll", { n: pending.length })}</Button>
        </div>
      )}
      {shown && info.prompts.map((p, i) => <Notice key={i} tone="warn">{p}</Notice>)}
      {shown && info.note && <Notice>{info.note}</Notice>}

      {shown && <Sheet className="overflow-x-auto">
        <table className="w-full min-w-[32rem] text-sm">
          <tbody>
            {ORDER.map((k) => {
              const r = rows[k] || {};
              const over = r.value !== "" && Number(r.value) > LIMITS[k];
              return (
                <tr key={k} className="border-b border-rule align-top last:border-0">
                  <th scope="row" className="w-2/5 px-4 py-3 text-left font-medium">
                    <label htmlFor={`d-${k}`}>{t(`dd.${k}`)}</label>
                    {r.source && <span className="mt-0.5 block text-xs font-normal text-ink-soft">{r.source}</span>}
                    {r.evidence?.length > 0 && (
                      <details className="mt-1 text-xs font-normal text-ink-soft">
                        <summary className="cursor-pointer">{t("dd.found")}</summary>
                        <ul className="mt-1 space-y-0.5">{r.evidence.map((e, i) => <li key={i}>{e}</li>)}</ul>
                      </details>
                    )}
                  </th>
                  <td className="px-4 py-2">
                    <div className="flex items-center gap-2">
                      <span className="text-ink-soft">₹</span>
                      <input id={`d-${k}`} inputMode="numeric" value={r.value ?? ""} placeholder="0"
                             onChange={(e) => set(k, { value: e.target.value.replace(/[^\d]/g, "") })}
                             className={`num w-36 rounded-md border bg-sheet px-2.5 py-1.5 text-right ${over ? "border-danger" : "border-rule-strong"}`} />
                    </div>
                    {over && <p className="mt-1 text-xs text-danger">{t("dd.limit", { amt: inr(LIMITS[k]) })}</p>}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {r.status === "suggested" ? (
                      <label className="inline-flex items-center gap-2">
                        <input type="checkbox" checked={!!r.use} onChange={(e) => set(k, { use: e.target.checked })} />
                        <Badge status="suggested" />
                      </label>
                    ) : r.status ? <Badge status={r.value !== r.original ? "user" : r.status} /> : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Sheet>}

      {shown && info.questions.length > 0 && (
        <div className="max-w-2xl text-sm">
          <p className="font-semibold">{t("dd.only")}</p>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-ink-soft">{info.questions.map((q, i) => <li key={i}>{q}</li>)}</ul>
          <p className="mt-2 text-ink-soft">{t("dd.ifYes")}</p>
        </div>
      )}
    </div>
  );
}
