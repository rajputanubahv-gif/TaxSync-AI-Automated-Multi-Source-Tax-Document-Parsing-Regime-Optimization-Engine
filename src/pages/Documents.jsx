import { useEffect, useRef, useState } from "react";
import { api, followJob } from "../api/client.js";
import DocRows from "../components/DocRows.jsx";
import { Button, Icon, Notice, PageHeader, SectionTitle, Sheet, Spinner } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";

const AGE = ["below_60", "60_to_80", "above_80"];
const WANTED = [["form16", "doc.want.form16"], ["form26as", "doc.want.form26as"], ["bank_statement", "doc.want.bank"]];

function JobProgress({ job }) {
  const { t } = useT();
  return (
    <div className="w-full max-w-md text-left" aria-live="polite">
      <div className="flex items-center gap-3">
        <Spinner className="h-5 w-5 text-primary" />
        <p className="font-semibold">{t("doc.reading")}</p>
        <span className="num ml-auto text-lg font-semibold text-primary">{job.progress}%</span>
      </div>
      <div className="mt-3 h-2.5 overflow-hidden rounded-full bg-sheet-2" role="progressbar" aria-valuenow={job.progress} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${Math.max(3, job.progress)}%` }} />
      </div>
      <p className="mt-2 text-sm text-ink-soft">{job.stage}</p>
      <p className="mt-4 text-xs text-ink-soft">{t("doc.leave")}</p>
    </div>
  );
}

export default function Documents({ kase, setKase, refresh, setError, go, retention, toast }) {
  const { t } = useT();
  const input = useRef(null);
  const [busy, setBusy] = useState([]);
  const [job, setJob] = useState(kase.active_job || null);
  const [failed, setFailed] = useState([]);

  async function follow(j) {
    setJob(j);
    const end = await followJob(j.id, setJob);
    const errs = end.result?.errors || (end.status === "failed" ? [{ file: "upload", error: end.error }] : []);
    setFailed(errs);
    if (errs.length) toast?.("error", t("toast.failed"));
    else if (end.status === "done") toast?.("good", t("toast.uploaded", { n: end.result?.document_ids?.length || 0 }));
    setJob(null);
    await refresh();
  }
  useEffect(() => { if (kase.active_job) follow(kase.active_job); }, []);
  const [over, setOver] = useState(false);
  const [skipped, setSkipped] = useState([]);
  const docs = kase.documents || [];
  const age = kase.user_inputs?.age_band || "below_60";

  const [locked, setLocked] = useState(null);       // {files: File[], names: [], wrong: bool} while asking for a password
  const [pw, setPw] = useState("");

  async function send(fileList, password) {
    const files = [...fileList].filter((f) => /\.(pdf|jpe?g|png)$/i.test(f.name));
    if (!files.length) return setError(t("doc.types"));
    setError("");
    setFailed([]);
    setBusy(files.map((f) => f.name));
    try {
      const r = await api.upload(kase.id, files, password);
      setLocked(null);
      setPw("");
      setSkipped(r.skipped || []);
      setBusy([]);
      if (r.job) await follow(r.job);
    } catch (e) {
      if (e.code === "password_required" || e.code === "password_wrong") {
        setLocked({ files, names: e.data?.files || [], wrong: e.code === "password_wrong" });
        setPw("");
      } else setError(e);
    }
    setBusy([]);
  }
  const remove = async (id) => { try { await api.deleteDocument(kase.id, id); await refresh(); } catch (e) { setError(e); } };
  const setAge = async (v) => {
    try { setKase({ ...kase, ...(await api.setInputs(kase.id, { ...kase.user_inputs, age_band: v })), documents: docs }); }
    catch (e) { setError(e); }
  };

  return (
    <div className="space-y-8">
      <PageHeader title={t("doc.title")} sub={t("doc.sub", { h: retention })} />

      <div className="grid gap-6 lg:grid-cols-5">
        <div
          onDragOver={(e) => { e.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files); }}
          className={`grid min-h-[280px] place-items-center rounded-xl border-2 border-dashed p-8 text-center transition lg:col-span-3 ${
            over ? "border-primary bg-primary-soft" : "border-rule-strong bg-sheet"}`}
        >
          {job ? <JobProgress job={job} /> : locked && !busy.length ? (
            <form className="w-full max-w-sm text-left" onSubmit={(e) => { e.preventDefault(); if (pw) send(locked.files, pw); }}>
              <span className="grid h-11 w-11 place-items-center rounded-lg bg-suggest-bg text-suggest"><Icon name="lock" className="h-5 w-5" /></span>
              <p className="mt-3 text-lg font-semibold">{t("doc.lock.title")}</p>
              <p className="mt-1 text-sm text-ink-soft">{locked.names.join(", ")}</p>
              <label className="mt-4 block text-sm">
                <span className="mb-1.5 block font-medium">{t("doc.lock.label")}</span>
                <input type="password" autoFocus autoComplete="off" value={pw} onChange={(e) => setPw(e.target.value)}
                       className={`w-full rounded-md border px-3 py-2.5 ${locked.wrong ? "border-danger" : "border-rule-strong"}`} />
              </label>
              {locked.wrong && <p className="mt-1.5 text-sm text-danger">{t("doc.lock.wrong")}</p>}
              <p className="mt-2 text-xs leading-relaxed text-ink-soft">{t("doc.lock.hint")}</p>
              <div className="mt-4 flex gap-2">
                <Button type="submit" disabled={!pw}><Icon name="lock" className="h-4 w-4" />{t("doc.lock.btn")}</Button>
                <Button type="button" kind="ghost" onClick={() => { setLocked(null); setPw(""); }}>{t("doc.lock.cancel")}</Button>
              </div>
            </form>
          ) : busy.length ? (
            <div className="flex flex-col items-center gap-3">
              <Spinner className="h-8 w-8 text-primary" />
              <p className="font-semibold">{t("doc.uploading", { n: busy.length })}</p>
            </div>
          ) : (
            <div>
              <span className="mx-auto grid h-12 w-12 place-items-center rounded-lg bg-primary-soft text-primary"><Icon name="upload" className="h-6 w-6" /></span>
              <p className="mt-4 text-lg font-semibold">{t("doc.drop")}</p>
              <p className="mt-1 text-sm text-ink-soft">{t("doc.types")}</p>
              <Button className="mt-5" onClick={() => input.current.click()}>{t("doc.choose")}</Button>
              <input ref={input} type="file" multiple accept=".pdf,.jpg,.jpeg,.png" className="sr-only"
                     onChange={(e) => { send(e.target.files); e.target.value = ""; }} />
            </div>
          )}
        </div>

        <Sheet className="p-6 lg:col-span-2">
          <h2 className="text-base font-semibold">{t("doc.what")}</h2>
          <ul className="mt-4 space-y-4">
            {WANTED.map(([k, why]) => {
              const have = docs.some((d) => d.doc_type === k);
              return (
                <li key={k} className="flex gap-3">
                  <span className={`mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full ${have ? "bg-verified text-white" : "border border-rule-strong"}`}>
                    {have && <Icon name="check" className="h-3.5 w-3.5" />}
                  </span>
                  <div><p className="font-semibold">{t(`dt.${k}`)}</p><p className="text-sm text-ink-soft">{t(why)}</p></div>
                </li>
              );
            })}
          </ul>
          <label className="mt-6 block text-sm">
            <span className="mb-1 block font-semibold">{t("doc.age")}</span>
            <select value={age} onChange={(e) => setAge(e.target.value)} className="w-full rounded-lg border border-rule px-3 py-2">
              {AGE.map((v) => <option key={v} value={v}>{t(`age.${v}`)}</option>)}
            </select>
          </label>
        </Sheet>
      </div>

      {skipped.length > 0 && <Notice tone="warn">{skipped.map((s) => `${s.file}: ${s.reason}`).join(". ")}</Notice>}
      {failed.length > 0 && (
        <Notice tone="error">
          <ul className="space-y-1">{failed.map((f, i) => <li key={i}><b>{f.file}</b>: {f.error}</li>)}</ul>
        </Notice>
      )}

      {docs.length > 0 && (
        <section>
          <SectionTitle>{t("doc.uploaded")}</SectionTitle>
          <DocRows docs={docs} onRemove={remove} />
        </section>
      )}

      <div className="flex justify-end">
        <Button disabled={!docs.length || busy.length > 0 || !!job} onClick={() => go("overview")}>{t("doc.continue")}</Button>
      </div>
    </div>
  );
}
