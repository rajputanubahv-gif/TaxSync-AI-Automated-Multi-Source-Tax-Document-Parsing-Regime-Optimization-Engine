import { useEffect, useRef, useState } from "react";
// Hand-made SVG charts (no chart library): small, themeable through CSS variables.
import { inr } from "../lib/format.js";

/* Old vs new: two bars for total tax, the recommended one in the brand colour */
export function RegimeBars({ old, neu, recommended, labels = ["Old regime", "New regime"] }) {
  const max = Math.max(old, neu, 1);
  const H = 160;
  const bars = [[labels[0], old, recommended === "old"], [labels[1], neu, recommended === "new"]];
  return (
    <div className="mt-6 flex h-[250px] items-end justify-around gap-6 px-4">
      {bars.map(([label, v, best]) => (
        <div key={label} className="flex w-28 flex-col items-center gap-2">
          <span className={`num text-lg font-semibold ${best ? "text-ink" : "text-ink-soft"}`}>{inr(v)}</span>
          <div className="flex w-full items-end border-b border-rule-strong" style={{ height: H }}>
            <div className="bar-grow w-full rounded-t-[4px]"
                 style={{ height: Math.max(3, (v / max) * H), background: best ? "var(--primary)" : "var(--stone)" }} />
          </div>
          <span className={`text-sm ${best ? "font-semibold" : "text-ink-soft"}`}>{label}</span>
        </div>
      ))}
    </div>
  );
}

/* income mix donut */
export function Donut({ parts, size = 168, totalLabel = "Total income" }) {
  const total = parts.reduce((s, p) => s + p.value, 0) || 1;
  const r = size / 2 - 14, c = 2 * Math.PI * r;
  let acc = 0;
  return (
    <div className="flex flex-wrap items-center gap-6">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label="Income mix">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--rule)" strokeWidth="18" />
        {parts.map((p) => {
          const len = (p.value / total) * c;
          const el = (
            <circle key={p.label} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={p.color} strokeWidth="18"
                    strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-acc} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
          );
          acc += len;
          return el;
        })}
        <text x="50%" y="46%" textAnchor="middle" fontSize="11" fill="var(--ink-soft)">{totalLabel}</text>
        <text x="50%" y="60%" textAnchor="middle" fontSize="15" fontWeight="600" fill="var(--ink)" className="num">{inr(total)}</text>
      </svg>
      <ul className="space-y-2 text-sm">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} />
            <span className="text-ink-soft">{p.label}</span>
            <span className="num ml-auto pl-4 font-semibold">{inr(p.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* from gross income to refund: how the recommended regime gets there */
export function Waterfall({ steps }) {
  const max = Math.max(...steps.map((s) => Math.abs(s.value)), 1);
  return (
    <ul className="space-y-3">
      {steps.map((s) => (
        <li key={s.label}>
          <div className="flex justify-between text-sm">
            <span className={s.total ? "font-semibold" : "text-ink-soft"}>{s.label}</span>
            <span className={`num font-semibold ${s.color || ""}`}>{s.sign}{inr(Math.abs(s.value))}</span>
          </div>
          <div className="mt-1.5 h-1.5 rounded-full bg-sheet-2">
            <div className="h-1.5 rounded-full transition-[width] duration-700"
                 style={{ width: `${(Math.abs(s.value) / max) * 100}%`, background: s.bar || "var(--primary)" }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/* drawn at its real pixel width (not scaled down), so the labels stay readable on a phone */
function useWidth(fallback) {
  const ref = useRef(null);
  const [w, setW] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

export function TaxCurve({ curve, breakeven, you, labels }) {
  const [ref, W] = useWidth(640);
  if (!curve?.length) return null;
  const narrow = W < 480;
  const H = narrow ? 240 : 260, L = narrow ? 50 : 64, R = 16, T = 16, B = 40;
  const xs = curve.map((p) => p.deductions), maxX = Math.max(...xs, you || 0, 1);
  const maxY = Math.max(...curve.map((p) => Math.max(p.old, p.new)), 1) * 1.08;
  const x = (v) => L + (v / maxX) * (W - L - R), y = (v) => T + (1 - v / maxY) * (H - T - B);
  const line = (k) => curve.map((p, i) => `${i ? "L" : "M"}${x(p.deductions).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const area = `${line("old")}L${x(xs[xs.length - 1])},${y(0)}L${x(xs[0])},${y(0)}Z`;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((k) => k * maxY);
  const xticks = (narrow ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((k) => k * maxX);
  const short = (v) => v >= 100000 ? `${(v / 100000).toFixed(v % 100000 ? 1 : 0)}L` : v >= 1000 ? `${Math.round(v / 1000)}k` : `${Math.round(v)}`;
  const newTax = curve[0].new;
  return (
    <div ref={ref} className="w-full">
    <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block h-auto w-full" role="img" aria-label={labels.title}>
      <defs>
        <linearGradient id="oldfill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="var(--stone)" stopOpacity=".28" /><stop offset="1" stopColor="var(--stone)" stopOpacity="0" />
        </linearGradient>
      </defs>
      {ticks.map((v, i) => (
        <g key={i}>
          <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--rule)" strokeDasharray={i ? "3 4" : ""} />
          <text x={L - 8} y={y(v) + 4} textAnchor="end" fontSize="11" fill="var(--ink-soft)">₹{short(v)}</text>
        </g>
      ))}
      {xticks.map((v, i) => <text key={i} x={x(v)} y={H - 18} textAnchor={i === xticks.length - 1 ? "end" : "middle"} fontSize="11" fill="var(--ink-soft)">₹{short(v)}</text>)}
      <text x={(L + W - R) / 2} y={H - 2} textAnchor="middle" fontSize="11" fill="var(--ink-soft)">{labels.x}</text>
      <path d={area} fill="url(#oldfill)" />
      <path d={line("old")} fill="none" stroke="var(--stone)" strokeWidth="3" strokeLinejoin="round" />
      <path d={line("new")} fill="none" stroke="var(--primary)" strokeWidth="3" />
      <text x={W - R} y={y(newTax) - 8} textAnchor="end" fontSize="12" fontWeight="600" fill="var(--primary)">{labels.new}</text>
      <text x={x(xs[0]) + 6} y={Math.max(T + 12, y(curve[0].old) - 8)} fontSize="12" fontWeight="600" fill="var(--ink-soft)">{labels.old}</text>
      {breakeven !== null && breakeven !== undefined && breakeven <= maxX && (
        <g>
          <line x1={x(breakeven)} x2={x(breakeven)} y1={T} y2={H - B} stroke="var(--verified)" strokeDasharray="5 4" strokeWidth="1.5" />
          <circle cx={x(breakeven)} cy={y(newTax)} r="5.5" fill="var(--verified)" stroke="var(--sheet)" strokeWidth="2" />
          <text x={x(breakeven) > W * 0.62 ? x(breakeven) - 8 : x(breakeven) + 8} y={T + 12} textAnchor={x(breakeven) > W * 0.62 ? "end" : "start"}
                fontSize="11" fontWeight="600" fill="var(--verified)">{labels.be} ₹{short(breakeven)}</text>
        </g>
      )}
      {you !== undefined && you <= maxX && (
        <g>
          <line x1={x(you)} x2={x(you)} y1={T} y2={H - B} stroke="var(--ink)" strokeOpacity=".35" strokeWidth="1" />
          <rect x={x(you) - 18} y={H - B - 20} width="36" height="18" rx="9" fill="var(--ink)" />
          <text x={x(you)} y={H - B - 7.5} textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--paper)">{labels.you}</text>
        </g>
      )}
    </svg>
    </div>
  );
}
