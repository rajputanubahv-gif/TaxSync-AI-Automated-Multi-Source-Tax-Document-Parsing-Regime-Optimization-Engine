import { useState } from "react";
import { api } from "../api/client.js";
import DeductionsPanel, { buildInputs } from "../components/DeductionsPanel.jsx";
import DocumentDetail from "../components/DocumentDetail.jsx";
import ExportLinks from "../components/ExportLinks.jsx";
import { Button, PageHeader, Spinner } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";

export default function Review({ kase, setKase, refresh, setError, go, toast }) {
  const { t } = useT();
  const docs = kase.documents || [];
  const [selected, setSelected] = useState(docs[0]?.id);
  const [rows, setRows] = useState({});
  const [busy, setBusy] = useState(false);
  const doc = docs.find((d) => d.id === selected) || docs[0];

  async function calculate() {
    setBusy(true);
    setError("");
    try {
      const keep = Object.fromEntries(Object.entries(kase.user_inputs || {}).filter(([k]) => ["hra_exempt", "parents_senior"].includes(k)));
      await api.setInputs(kase.id, { ...keep, ...buildInputs(rows, kase.user_inputs?.age_band || "below_60") });
      setKase(await api.calculate(kase.id));
      toast?.("good", t("toast.calculated"));
      go("compare");
    } catch (e) { setError(e); }
    setBusy(false);
  }

  if (!doc) return <p><button className="underline" onClick={() => go("documents")}>{t("rv.more")}</button></p>;

  return (
    <div className="space-y-8">
      <PageHeader title={t("rv.title")} sub={t("rv.sub")}>
        <Button onClick={calculate} disabled={busy}>{busy && <Spinner />}{t("rv.compare")}</Button>
      </PageHeader>

      <div className="space-y-5">
        <nav aria-label={t("ov.docs")} className="-mt-2 flex gap-1 overflow-x-auto border-b border-rule">
          {docs.map((d) => {
            const n = d.record?.review?.flags?.length || 0;
            const on = d.id === doc.id;
            return (
              <button key={d.id} onClick={() => setSelected(d.id)} aria-current={on ? "true" : undefined}
                      className={`-mb-px flex shrink-0 items-center gap-2 border-b-2 px-4 py-3 text-sm transition ${
                        on ? "border-primary font-semibold text-ink" : "border-transparent text-ink-soft hover:text-ink"}`}>
                {t(`dt.${d.doc_type}`)}
                <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${n ? "bg-suggest-bg text-suggest" : "bg-verified-bg text-verified"}`}>
                  {n ? t("status.toCheck", { n }) : t("status.ok")}
                </span>
              </button>
            );
          })}
        </nav>
        <DocumentDetail key={doc.id} kase={kase} doc={doc} refresh={refresh} setError={setError} toast={toast} />
      </div>

      <DeductionsPanel kase={kase} rows={rows} setRows={setRows} setError={setError} />

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-6">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <Button kind="quiet" onClick={() => go("documents")}>{t("rv.more")}</Button>
          <ExportLinks id={kase.id} />
        </div>
        <Button onClick={calculate} disabled={busy}>{busy && <Spinner />}{t("rv.compare")}</Button>
      </div>
    </div>
  );
}
