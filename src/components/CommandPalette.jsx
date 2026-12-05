import { useEffect, useMemo, useRef, useState } from "react";
import { useT } from "../i18n.jsx";
import { Icon } from "./ui.jsx";

// Ctrl/Cmd+K: jump anywhere or run an action with the keyboard.
export default function CommandPalette({ open, onClose, actions }) {
  const { t } = useT();
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef(null);
  const list = useMemo(() => {
    const s = q.trim().toLowerCase();
    return actions.filter((a) => !a.disabled && (!s || a.label.toLowerCase().includes(s) || (a.keywords || "").includes(s)));
  }, [q, actions]);

  useEffect(() => { if (open) { setQ(""); setI(0); setTimeout(() => input.current?.focus(), 10); } }, [open]);
  useEffect(() => { setI(0); }, [q]);
  if (!open) return null;

  const run = (a) => { onClose(); a.run(); };
  const onKey = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(list.length - 1, x + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
    else if (e.key === "Enter" && list[i]) { e.preventDefault(); run(list[i]); }
    else if (e.key === "Escape") onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-ink/40 px-4 pt-[12vh] backdrop-blur-[2px]" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Command palette" onMouseDown={(e) => e.stopPropagation()}
           className="palette-in w-full max-w-lg overflow-hidden rounded-xl border border-rule bg-sheet shadow-pop">
        <div className="flex items-center gap-3 border-b border-rule px-4">
          <Icon name="search" className="h-5 w-5 text-ink-soft" />
          <input ref={input} autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey}
                 placeholder={t("pal.placeholder")} aria-label={t("pal.placeholder")}
                 className="w-full bg-transparent py-4 text-base outline-none" />
          <kbd className="rounded border border-rule px-1.5 text-xs text-ink-soft">Esc</kbd>
        </div>
        <ul role="listbox" className="max-h-80 overflow-y-auto p-2">
          {list.length === 0 && <li className="px-3 py-6 text-center text-sm text-ink-soft">{t("pal.none")}</li>}
          {list.map((a, n) => (
            <li key={a.id} role="option" aria-selected={n === i}>
              <button onMouseEnter={() => setI(n)} onClick={() => run(a)}
                      className={`flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left text-sm ${n === i ? "bg-primary-soft text-primary" : ""}`}>
                <Icon name={a.icon} className="h-4.5 w-4.5" />
                <span className="flex-1">{a.label}</span>
                {a.hint && <kbd className="text-xs text-ink-soft">{a.hint}</kbd>}
              </button>
            </li>
          ))}
        </ul>
        <p className="border-t border-rule px-4 py-2 text-xs text-ink-soft">{t("pal.hint")}</p>
      </div>
    </div>
  );
}
