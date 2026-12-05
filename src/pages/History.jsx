import { useEffect, useState } from "react";
import { api } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { inr } from "../lib/format.js";
import { Button, Icon, PageHeader, Sheet, Skeleton } from "../components/ui.jsx";

const TONE = { done: "bg-verified-bg text-verified", review: "bg-suggest-bg text-suggest",
               processing: "bg-auto-bg text-auto", uploaded: "bg-sheet-2 text-ink-soft" };

function when(iso, lang) {
  const d = new Date(iso);
  return new Intl.DateTimeFormat(lang === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(d);
}

export default function History({ kase, openCase, startOver, setError, retention, toast }) {
  const { t, lang } = useT();
  const [cases, setCases] = useState(null);
  const [busy, setBusy] = useState("");

  const load = async () => {
    try { setCases(await api.listCases()); } catch (e) { setError(e); setCases([]); }
  };
  useEffect(() => { load(); }, []);

  const remove = async (id) => {
    setBusy(id);
    try {
      await api.deleteCase(id);
      toast?.("info", t("toast.deleted"));
      if (id === kase?.id) await startOver();
      await load();
    } catch (e) { setError(e); }
    setBusy("");
  };

  return (
    <div className="space-y-6">
      <PageHeader title={t("hs.title")} sub={t("hs.sub", { h: retention })}>
        <Button onClick={startOver}><Icon name="plus" className="h-4 w-4" />{t("shell.new")}</Button>
      </PageHeader>

      {cases === null && <div className="grid gap-4 sm:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-36" />)}</div>}
      {cases?.length === 0 && <Sheet className="p-8 text-center text-ink-soft">{t("hs.empty")}</Sheet>}

      {cases?.length > 0 && (
        <ul className="grid gap-4 sm:grid-cols-2">
          {cases.map((c) => {
            const tax = c.tax && !c.tax.error ? c.tax : null;
            const best = tax?.[tax.recommended];
            const current = c.id === kase?.id;
            const st = tax ? "done" : c.status in TONE ? c.status : "uploaded";
            return (
              <li key={c.id}>
                <Sheet className={`flex h-full flex-col gap-4 p-5 ${current ? "border-primary" : ""}`}>
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="num text-sm text-ink-soft">{when(c.created_at, lang)}</p>
                      <p className="mt-0.5 text-xs text-ink-soft">{t("shell.calc", { id: c.id.slice(0, 8) })}</p>
                    </div>
                    <span className={`rounded px-2 py-0.5 text-xs font-medium ${TONE[st]}`}>
                      {t(c.document_count ? `hs.${st}` : "hs.uploaded")}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(c.doc_types || []).map((d) => (
                      <span key={d} className="rounded-md bg-sheet-2 px-2 py-0.5 text-xs font-medium">{t(`dt.${d}`)}</span>
                    ))}
                    {c.document_count > 0 && <span className="px-1 text-xs text-ink-soft">{t("hs.docs", { n: c.document_count })}</span>}
                  </div>
                  {tax && (
                    <div className="grid grid-cols-2 gap-3 rounded-md border border-rule bg-sheet-2 p-3 text-sm">
                      <div><p className="text-ink-soft">{t("cmp.recommended")}</p>
                        <p className="font-semibold">{t("cmp.regime", { r: t(`regime.${tax.recommended === "new" ? "New" : "Old"}`) })}</p></div>
                      <div><p className="text-ink-soft">{Number(best?.refund) > 0 ? t("ov.refund") : t("ov.payable")}</p>
                        <p className="num font-semibold">{inr(Number(best?.refund) > 0 ? best.refund : best?.payable)}</p></div>
                    </div>
                  )}
                  <div className="mt-auto flex gap-2">
                    {current
                      ? <span className="inline-flex items-center gap-1.5 px-1 text-sm font-medium text-primary"><Icon name="check" className="h-4 w-4" />{t("hs.current")}</span>
                      : <Button kind="quiet" onClick={() => openCase(c.id)}>{t("hs.open")}</Button>}
                    <Button kind="ghost" className="ml-auto" disabled={busy === c.id} onClick={() => remove(c.id)}>
                      <Icon name="trash" className="h-4 w-4" />{t("hs.delete")}
                    </Button>
                  </div>
                </Sheet>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
