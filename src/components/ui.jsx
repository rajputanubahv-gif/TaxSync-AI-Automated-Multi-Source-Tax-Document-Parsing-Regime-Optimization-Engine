// Shared pieces. Status badges say where a number came from - the core of trusting the result.
import { useEffect, useRef, useState } from "react";
import { useT } from "../i18n.jsx";
import { inr } from "../lib/format.js";

export const STATUS = {
  verified: { text: "Verified", cls: "bg-verified-bg text-verified", hint: "Employer's own totals in Form 16 Part B agree" },
  auto: { text: "From documents", cls: "bg-auto-bg text-auto", hint: "Calculated from your documents" },
  suggested: { text: "Please confirm", cls: "bg-suggest-bg text-suggest", hint: "Found, not cross-checked - used only if you tick it" },
  user: { text: "You entered", cls: "bg-primary-soft text-primary", hint: "Typed or confirmed by you" },
  check: { text: "Check this", cls: "bg-danger-bg text-danger", hint: "Looks wrong or unsure - please correct it" },
  ok: { text: "Read", cls: "bg-sheet-2 text-ink-soft", hint: "Read from the document" },
};

export function Badge({ status }) {
  const { t } = useT();
  const key = STATUS[status] ? status : "ok";
  const s = STATUS[key];
  return (
    <span title={s.hint} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ${s.cls}`}>
      {key === "verified" && <Icon name="check" className="h-3 w-3" />}
      {t(`badge.${key}`)}
    </span>
  );
}

export function Button({ kind = "primary", className = "", ...props }) {
  // padding given in className replaces the default (two px-* classes would fight over CSS order)
  const pad = `${/(^|\s)px-/.test(className) ? "" : "px-4"} ${/(^|\s)py-/.test(className) ? "" : "py-2"}`;
  const base = `inline-flex items-center justify-center gap-2 rounded-md ${pad} text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-45`;
  const kinds = {
    primary: "bg-primary text-primary-ink hover:bg-primary/90",
    quiet: "border border-rule-strong bg-sheet text-ink hover:bg-sheet-2",
    ghost: "text-ink-soft hover:bg-sheet-2 hover:text-ink",
    danger: "text-danger hover:bg-danger-bg",
    "danger-outline": "border border-danger/50 bg-sheet text-danger hover:bg-danger-bg",
    destructive: "bg-danger text-white hover:bg-danger/90",
  };
  return <button className={`${base} ${kinds[kind]} ${className}`} {...props} />;
}

export function Notice({ tone = "info", children }) {
  const tones = {
    info: "border-auto bg-auto-bg",
    warn: "border-suggest bg-suggest-bg",
    error: "border-danger bg-danger-bg text-danger",
    good: "border-verified bg-verified-bg",
  };
  return <div role={tone === "error" ? "alert" : undefined} className={`rounded-md border-l-[3px] px-4 py-3 text-sm leading-relaxed ${tones[tone]}`}>{children}</div>;
}

export function Spinner({ className = "h-4 w-4" }) {
  return <span aria-hidden className={`inline-block animate-spin rounded-full border-2 border-current border-r-transparent ${className}`} />;
}

export function Sheet({ className = "", children, ...rest }) {
  return <section className={`rounded-xl border border-rule bg-sheet shadow-card ${className}`} {...rest}>{children}</section>;
}

/* every page opens the same way: title, one line of help, actions on the right */
export function PageHeader({ title, sub, children }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4 border-b border-rule pb-6">
      <div className="max-w-2xl">
        <h1 className="text-[26px] font-semibold leading-tight tracking-tight sm:text-[30px]">{title}</h1>
        {sub && <p className="mt-1.5 text-ink-soft">{sub}</p>}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </header>
  );
}

export function SectionTitle({ children, aside }) {
  return (
    <div className="mb-3 flex items-baseline justify-between gap-4">
      <h2 className="text-base font-semibold">{children}</h2>
      {aside && <div className="text-sm text-ink-soft">{aside}</div>}
    </div>
  );
}

/* the statement summary: one sheet, cells split by rules (instead of a row of look-alike cards) */
export function Summary({ items }) {
  return (
    <Sheet className="grid grid-cols-2 gap-px overflow-hidden bg-rule lg:grid-cols-4">
      {items.map((it) => {
        const color = it.tone === "good" ? "text-verified" : it.tone === "bad" ? "text-danger" : "text-ink";
        return (
          <div key={it.label} className="min-w-0 bg-sheet px-5 py-4">
            <p className="text-sm leading-snug text-ink-soft">{it.label}</p>
            <p className={`num mt-1 text-[22px] font-semibold leading-tight sm:text-2xl ${color}`}>
              {it.money !== undefined ? <AnimatedNumber value={it.money} /> : it.value}
            </p>
            {it.hint && <p className="mt-1 truncate text-xs text-ink-soft">{it.hint}</p>}
          </div>
        );
      })}
    </Sheet>
  );
}

/* counts up to the new value (respects reduced motion) */
export function AnimatedNumber({ value, format = inr, duration = 650 }) {
  const [shown, setShown] = useState(Number(value) || 0);
  const from = useRef(Number(value) || 0);
  useEffect(() => {
    const to = Number(value) || 0;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce || from.current === to) { setShown(to); from.current = to; return; }
    const start = performance.now(), a = from.current;
    let raf;
    const step = (now) => {
      const k = Math.min(1, (now - start) / duration), e = 1 - Math.pow(1 - k, 3);
      setShown(a + (to - a) * e);
      if (k < 1) raf = requestAnimationFrame(step);
      else from.current = to;
    };
    raf = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(raf); from.current = to; };
  }, [value]);
  return <>{format(shown)}</>;
}

export function Skeleton({ className = "h-4 w-full" }) {
  return <span aria-hidden className={`skeleton block rounded-lg ${className}`} />;
}

/* confidence as a small ring: how sure the classifier is about the document type */
export function Ring({ value = 0, size = 40 }) {
  const r = (size - 6) / 2, c = 2 * Math.PI * r, v = Math.max(0, Math.min(1, value));
  const color = v >= 0.8 ? "var(--verified)" : v >= 0.6 ? "var(--suggest)" : "var(--danger)";
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${Math.round(v * 100)}% sure`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--rule)" strokeWidth="4" />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth="4" strokeLinecap="round"
              strokeDasharray={`${c * v} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      <text x="50%" y="54%" textAnchor="middle" dominantBaseline="middle" fontSize="10" fontWeight="600" fill="var(--ink)">
        {Math.round(v * 100)}
      </text>
    </svg>
  );
}

const PATHS = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  file: "M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8zM14 3v5h5M8 13h8M8 17h5",
  check: "M5 12.5 10 17 19 7",
  scale: "M12 3v18M5 7h14M5 7l-3 7a3.5 3.5 0 0 0 6 0zM19 7l-3 7a3.5 3.5 0 0 0 6 0zM8 21h8",
  edit: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  sun: "M12 4V2M12 22v-2M4 12H2M22 12h-2M5.6 5.6 4.2 4.2M19.8 19.8l-1.4-1.4M5.6 18.4l-1.4 1.4M19.8 4.2l-1.4 1.4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z",
  plus: "M12 5v14M5 12h14",
  upload: "M12 16V4M7 9l5-5 5 5M5 20h14",
  alert: "M12 8v5M12 16.5v.5M10.3 4 2.6 18a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 4a2 2 0 0 0-3.4 0z",
  bank: "M3 9 12 4l9 5M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13",
  sliders: "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M14 4v4M8 10v4M16 16v4",
  history: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 3",
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  spark: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c2.5 2.7 2.5 15.3 0 18M12 3c-2.5 2.7-2.5 15.3 0 18",
  wallet: "M3 7a2 2 0 0 1 2-2h13v4M3 7v10a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2zM16 14h.01",
  arrow: "M5 12h14M13 6l6 6-6 6",
  logout: "M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10",
  lock: "M6 11h12v10H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3M12 15v2",
  shield: "M12 3l8 3v6c0 4.5-3.4 8.2-8 9-4.6-.8-8-4.5-8-9V6zM9 12l2 2 4-4",
  gear: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM19.4 13.5l1.6 1.2-2 3.4-1.9-.8a7 7 0 0 1-1.8 1l-.3 2h-4l-.3-2a7 7 0 0 1-1.8-1l-1.9.8-2-3.4 1.6-1.2a7 7 0 0 1 0-3L3 9.3l2-3.4 1.9.8a7 7 0 0 1 1.8-1l.3-2h4l.3 2a7 7 0 0 1 1.8 1l1.9-.8 2 3.4-1.6 1.2a7 7 0 0 1 0 3z",
  key: "M14 10a4 4 0 1 0-3.4 4L9 15.6V18H7v2H4v-3l6-6a4 4 0 0 0 4-1zM16.5 7.5h.01",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  help: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01",
  users: "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M16 3.5a4 4 0 0 1 0 7M18 14a6 6 0 0 1 4 5.6V21",
  mail: "M3 6h18v12H3zM3 7l9 6 9-6",
  table: "M3 5h18v14H3zM3 10h18M3 15h18M9 5v14",
  devices: "M4 5h12v9H4zM2 18h16M18 9h4v10h-4z",
};
export function Icon({ name, className = "h-5 w-5" }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      <path d={PATHS[name]} />
    </svg>
  );
}

export const DOC_ICON = { form16: "receipt", form26as: "file", bank_statement: "bank", other: "file" };
