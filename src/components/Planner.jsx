import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { inr } from "../lib/format.js";
import { Button, Icon, Notice, SectionTitle, Sheet, Skeleton, Spinner } from "./ui.jsx";

const NAMES = { "80c": "dd.80c", "80ccd_1b": "dd.80ccd_1b", "80d": "dd.80d", "80d_parents": "dd.80d_parents" };

/* where the 80C / NPS / 80D room is, what filling it saves, and whether it can beat the new regime at all */
export function OptimizerCard({ kase }) {
  const { t } = useT();
  const [r, setR] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    let live = true;
    setR(null);
    api.optimize(kase.id).then((x) => live && setR(x)).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [kase.id, kase.user_inputs]);

  if (err) return null;
  const verdict = !r ? null
    : r.verdict === "new_still_better" ? ["info", t("pl.v.new", { room: inr(r.total_room) })]
    : r.verdict === "old_becomes_better" ? ["good", t("pl.v.flip", { amt: inr(r.flip?.invest), saved: inr(r.all_filled.tax_saved) })]
    : ["good", t("pl.v.old", { saved: inr(r.all_filled.tax_saved) })];

  return (
    <section>
      <SectionTitle>{t("pl.title")}</SectionTitle>
      <Sheet className="p-5">
        {!r ? <div className="space-y-3"><Skeleton className="h-12" /><Skeleton className="h-24" /></div> : (
          <>
            <Notice tone={verdict[0]}>{verdict[1]}</Notice>
            <ul className="mt-4 divide-y divide-rule">
              {r.sections.map((s) => (
                <li key={s.section} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3 text-sm">
                  <div className="min-w-0">
                    <p className="font-medium">{t(NAMES[s.section])}</p>
                    <p className="text-ink-soft">{s.room ? t("pl.room", { room: inr(s.room), limit: inr(s.limit) }) : t("pl.full", { limit: inr(s.limit) })}</p>
                  </div>
                  {s.room > 0 && (
                    <div className="text-right">
                      <p className="num font-semibold text-verified">{t("pl.saves", { amt: inr(s.saves_in_old) })}</p>
                      <p className="text-xs text-ink-soft">{t("pl.per1000", { amt: inr(s.per_1000) })}</p>
                    </div>
                  )}
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs leading-relaxed text-ink-soft">{t("pl.note")}</p>
          </>
        )}
      </Sheet>
    </section>
  );
}

/* section 10(13A): for rent that was not shown to the employer */
export function HraCard({ kase, setKase, setError, toast }) {
  const { t } = useT();
  const [f, setF] = useState({ basic_da: "", hra_received: "", rent_paid: "", metro: false });
  const [r, setR] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => { setF({ ...f, [k]: v }); setR(null); };
  const clean = (v) => String(v).replace(/[^\d]/g, "");

  const calc = async (e) => {
    e.preventDefault();
    try { setR(await api.hra({ ...f, basic_da: f.basic_da || 0, hra_received: f.hra_received || 0, rent_paid: f.rent_paid || 0 })); }
    catch (x) { setError(x); }
  };
  const use = async () => {
    setBusy(true);
    try {
      await api.setInputs(kase.id, { ...kase.user_inputs, hra_exempt: r.exempt || "none" });
      setKase(await api.calculate(kase.id));
      toast?.("good", t("hra.used"));
    } catch (x) { setError(x); }
    setBusy(false);
  };
  const field = (k, label) => (
    <label className="block text-sm">
      <span className="mb-1 block font-medium">{t(label)}</span>
      <span className="flex items-center gap-2">
        <span className="text-ink-soft">₹</span>
        <input inputMode="numeric" value={f[k]} onChange={(e) => set(k, clean(e.target.value))} placeholder="0"
               className="num w-full rounded-md border border-rule-strong px-2.5 py-1.5 text-right" />
      </span>
    </label>
  );

  return (
    <section>
      <SectionTitle>{t("hra.title")}</SectionTitle>
      <Sheet className="p-5">
        <p className="text-sm text-ink-soft">{t("hra.sub")}</p>
        <form onSubmit={calc} className="mt-4 grid gap-3 sm:grid-cols-3">
          {field("basic_da", "hra.basic")}
          {field("hra_received", "hra.received")}
          {field("rent_paid", "hra.rent")}
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" checked={f.metro} onChange={(e) => set("metro", e.target.checked)} />{t("hra.metro")}
          </label>
          <div className="sm:text-right"><Button type="submit" kind="quiet">{t("hra.calc")}</Button></div>
        </form>
        {r && (
          <div className="mt-4 border-t border-rule pt-4">
            <ul className="space-y-1 text-sm">
              {r.limits.map((l) => (
                <li key={l.rule} className={`flex justify-between gap-4 ${l.rule === r.applies ? "font-semibold" : "text-ink-soft"}`}>
                  <span>{t(`hra.l.${l.rule}`, { pct: r.pct })}{l.rule === r.applies ? ` (${t("hra.least")})` : ""}</span>
                  <span className="num">{inr(l.amount)}</span>
                </li>
              ))}
            </ul>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
              <p className="font-semibold">{t("hra.result", { amt: inr(r.exempt) })}</p>
              <Button onClick={use} disabled={busy}>{busy ? <Spinner /> : <Icon name="check" className="h-4 w-4" />}{t("hra.use")}</Button>
            </div>
          </div>
        )}
      </Sheet>
    </section>
  );
}
