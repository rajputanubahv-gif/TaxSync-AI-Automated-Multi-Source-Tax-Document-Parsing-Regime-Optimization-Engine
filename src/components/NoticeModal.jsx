import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { Button, Spinner } from "./ui.jsx";

/* DPDP privacy notice, in the chosen language, as a dialog */
export default function NoticeModal({ open, onClose }) {
  const { t, lang } = useT();
  const [n, setN] = useState(null);

  useEffect(() => {
    if (!open) return;
    setN(null);
    api.notice(lang).then(setN).catch(() => setN({ title: t("pv.notice"), intro: "", sections: [], contact: "" }));
  }, [open, lang]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/40 px-4 py-[8vh]" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={n?.title || t("pv.notice")} onMouseDown={(e) => e.stopPropagation()}
           className="palette-in w-full max-w-xl rounded-xl border border-rule bg-sheet p-6 shadow-pop">
        {!n ? <div className="grid h-40 place-items-center text-ink-soft"><Spinner className="h-5 w-5" /></div> : (
          <>
            <h2 className="text-xl font-semibold">{n.title}</h2>
            <p className="mt-1 text-xs text-ink-soft">{t("pv.version", { v: n.version })}</p>
            <p className="mt-4 text-sm leading-relaxed">{n.intro}</p>
            <dl className="mt-4 space-y-3 text-sm">
              {n.sections.map(([h, body]) => (
                <div key={h}>
                  <dt className="font-semibold">{h}</dt>
                  <dd className="mt-0.5 leading-relaxed text-ink-soft">{body}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-4 border-t border-rule pt-3 text-sm">{n.contact}</p>
          </>
        )}
        <div className="mt-5 flex justify-end"><Button onClick={onClose}>{t("pv.close")}</Button></div>
      </div>
    </div>
  );
}
