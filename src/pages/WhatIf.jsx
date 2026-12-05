import { useEffect, useRef, useState } from "react";
import { api } from "../api/client.js";
import { TaxCurve } from "../components/charts.jsx";
import { HraCard, OptimizerCard } from "../components/Planner.jsx";
import { AnimatedNumber, Button, Icon, Notice, PageHeader, Sheet, Skeleton } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";
import { inr } from "../lib/format.js";

const SLIDERS = [
  { key: "salary", label: "wi.salary", min: 0, maxFrom: (b) => Math.max(2_500_000, Math.round(b.salary * 2 / 50000) * 50000), step: 10000 },
  { key: "hra_exempt", label: "wi.hra", min: 0, maxFrom: () => 600000, step: 5000 },
  { key: "80c", label: "wi.80c", min: 0, maxFrom: () => 150000, step: 5000 },
  { key: "80d", label: "wi.80d", min: 0, maxFrom: () => 100000, step: 1000 },
  { key: "80ccd_1b", label: "wi.nps", min: 0, maxFrom: () => 50000, step: 1000 },
  { key: "80e", label: "wi.80e", min: 0, maxFrom: () => 300000, step: 5000 },
];

function Slider({ s, value, max, onChange, t }) {
  const id = `wi-${s.key}`;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-sm font-medium">{t(s.label)}</label>
        <span className="num text-sm font-semibold">{inr(value)}</span>
      </div>
      <input id={id} type="range" className="slider mt-2 w-full" min={s.min} max={max} step={s.step} value={value}
             onChange={(e) => onChange(Number(e.target.value))}
             style={{ background: `linear-gradient(90deg, var(--primary) ${(value / max) * 100}%, var(--rule) ${(value / max) * 100}%)` }} />
    </div>
  );
}

export default function WhatIf({ kase, setKase, setError, go, toast }) {
  const { t } = useT();
  const [base, setBase] = useState(null);       // result for the documents as they are
  const [vals, setVals] = useState(null);
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [na, setNa] = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    (async () => {
      try {
        const r = await api.simulate(kase.id, {});
        setBase(r);
        setRes(r);
        setVals({ salary: r.salary, hra_exempt: r.hra_exempt, "80c": r.inputs["80c"] || 0, "80d": r.inputs["80d"] || 0,
                  "80ccd_1b": r.inputs["80ccd_1b"] || 0, "80e": r.inputs["80e"] || 0 });
      } catch (e) {
        if (String(e.message).includes("no salary")) setNa(true); else setError(e);
      }
    })();
  }, [kase.id, kase.user_inputs?.hra_exempt]);

  const change = (k, v) => {
    const next = { ...vals, [k]: v };
    setVals(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      setBusy(true);
      try {
        setRes(await api.simulate(kase.id, {
          salary: next.salary, hra_exempt: next.hra_exempt,
          deductions: { "80c": next["80c"], "80d": next["80d"], "80ccd_1b": next["80ccd_1b"], "80e": next["80e"] },
        }));
      } catch (e) { setError(e); }
      setBusy(false);
    }, 180);
  };
  const reset = () => {
    setRes(base);
    setVals({ salary: base.salary, hra_exempt: base.hra_exempt, "80c": base.inputs["80c"] || 0, "80d": base.inputs["80d"] || 0,
              "80ccd_1b": base.inputs["80ccd_1b"] || 0, "80e": base.inputs["80e"] || 0 });
  };

  if (na) return <Notice tone="warn">{t("wi.na")}</Notice>;
  const head = (
    <PageHeader title={t("wi.title")} sub={t("wi.sub")}>
      {base && <Button kind="quiet" onClick={reset}><Icon name="history" className="h-4 w-4" />{t("wi.reset")}</Button>}
    </PageHeader>
  );
  if (!res || !vals) {
    return (
      <div className="space-y-8">{head}
        <div className="grid gap-6 lg:grid-cols-5">
          <Sheet className="space-y-6 p-6 lg:col-span-2">{SLIDERS.map((s) => <Skeleton key={s.key} className="h-10 w-full" />)}</Sheet>
          <Sheet className="space-y-4 p-6 lg:col-span-3"><Skeleton className="h-24 w-full" /><Skeleton className="h-56 w-full" /></Sheet>
        </div>
      </div>
    );
  }

  const rec = res.recommended, diff = Math.abs(res.old.total_tax - res.new.total_tax);
  const now = Number(res.deductions_now) + Number(res.hra_exempt), be = res.breakeven_deductions;
  const verdict = diff === 0 ? t("wi.verdict.same") : t(`wi.verdict.${rec}`, { amt: inr(diff) });
  const beText = be === null ? t("wi.be.never")
    : now >= be ? t("wi.be.already", { now: inr(now), be: inr(be) })
    : t("wi.be.need", { be: inr(be), now: inr(now), gap: inr(be - now) });
  const pct = be ? Math.min(100, (now / be) * 100) : 0;

  return (
    <div className="space-y-8">
      {head}
      <div className="grid gap-6 lg:grid-cols-5">
        <Sheet className="space-y-6 p-6 lg:col-span-2">
          {SLIDERS.map((s) => (
            <Slider key={s.key} s={s} t={t} value={vals[s.key]} max={s.maxFrom(base)} onChange={(v) => change(s.key, v)} />
          ))}
        </Sheet>

        <div className="space-y-6 lg:col-span-3">
          <Sheet className="overflow-hidden">
            <div className="grid grid-cols-2 divide-x divide-rule">
              {["old", "new"].map((r) => (
                <div key={r} className="px-6 py-5">
                  <p className="flex items-center gap-2 text-sm text-ink-soft">
                    <span className="h-2.5 w-2.5 rounded-sm" style={{ background: r === "new" ? "var(--primary)" : "var(--stone)" }} />
                    {t(`wi.${r}`)}
                    {rec === r && diff > 0 && <span className="ml-auto rounded bg-primary px-1.5 py-0.5 text-[11px] font-medium text-primary-ink">{t("cmp.recommended")}</span>}
                  </p>
                  <p className={`num mt-1.5 text-[28px] font-semibold leading-tight ${rec === r ? "text-ink" : "text-ink-soft"}`}><AnimatedNumber value={res[r].total_tax} /></p>
                </div>
              ))}
            </div>
            <p className="border-t border-rule bg-sheet-2 px-6 py-3.5 font-medium" aria-live="polite">
              {busy ? <span className="text-ink-soft">{t("wi.loading")}</span> : verdict}
            </p>
          </Sheet>

          <Sheet className="p-6">
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="text-base font-semibold">{t("wi.be.title")}</h2>
              {be !== null && <span className="num font-semibold text-verified">{inr(be)}</span>}
            </div>
            {be !== null && (
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-sheet-2">
                <div className="h-full rounded-full bg-verified transition-[width] duration-500" style={{ width: `${pct}%` }} />
              </div>
            )}
            <p className="mt-3 text-sm leading-relaxed text-ink-soft">{beText}</p>
          </Sheet>

          <Sheet className="p-6">
            <h2 className="text-base font-semibold">{t("wi.chart")}</h2>
            <div className="mt-4">
              <TaxCurve curve={res.curve} breakeven={be} you={now}
                        labels={{ title: t("wi.chart"), x: t("wi.chart.x"), old: t("wi.old"), new: t("wi.new"), be: t("wi.be.title"), you: t("wi.you") }} />
            </div>
          </Sheet>
        </div>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <OptimizerCard kase={kase} />
        <HraCard kase={kase} setKase={setKase} setError={setError} toast={toast} />
      </div>

      <div className="flex justify-end">
        <Button kind="quiet" onClick={() => go("review")}><Icon name="edit" className="h-4 w-4" />{t("cmp.change")}</Button>
      </div>
    </div>
  );
}
