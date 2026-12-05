import { inr } from "../lib/format.js";
import { AnimatedNumber } from "./ui.jsx";

/* a few statement lines ending in a total: single rule above the total, double rule under it */
export default function Statement({ lines, total, className = "" }) {
  return (
    <dl className={`text-sm ${className}`}>
      {lines.map(([label, value, cls]) => (
        <div key={label} className="flex items-baseline justify-between gap-6 py-1.5">
          <dt className="text-ink-soft">{label}</dt>
          <dd className={`num font-medium ${cls || ""}`}>{inr(value)}</dd>
        </div>
      ))}
      {total && (
        <div className="row-total row-final mt-1.5 flex items-baseline justify-between gap-6 py-2.5">
          <dt className="font-semibold">{total[0]}</dt>
          <dd className={`num text-lg font-semibold ${total[2] || ""}`}><AnimatedNumber value={total[1]} /></dd>
        </div>
      )}
    </dl>
  );
}
