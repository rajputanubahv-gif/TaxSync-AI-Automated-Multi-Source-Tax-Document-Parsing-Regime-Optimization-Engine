import { useEffect, useState } from "react";
import { AuthError, api } from "../api/client.js";
import NoticeModal from "../components/NoticeModal.jsx";
import { Button, Icon, Notice, PageHeader, SectionTitle, Sheet, Skeleton, Spinner } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";

const when = (iso, lang) => {
  try {
    return new Date(iso).toLocaleString(lang === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  } catch { return iso; }
};
const field = "w-full rounded-md border border-rule-strong px-3 py-2";

export default function Settings({ user, onUser, onDeleted, setError, toast, emailReady }) {
  const { t } = useT();
  const [report, setReport] = useState(null);       // after deletion only the report is left to show
  useEffect(() => { report && window.scrollTo({ top: 0 }); }, [report]);
  if (report) return <DeletedReport report={report} onClose={onDeleted} />;
  return (
    <div className="space-y-10">
      <PageHeader title={t("st.title")} sub={t("st.sub", { email: user.email })} />
      <ChangePassword setError={setError} toast={toast} />
      <TwoFactor user={user} onUser={onUser} setError={setError} toast={toast} />
      <Devices setError={setError} toast={toast} />
      <Emails user={user} onUser={onUser} emailReady={emailReady} setError={setError} toast={toast} />
      <Privacy setError={setError} toast={toast} />
      <DeleteAccount onDone={setReport} />
    </div>
  );
}

/* ---------------------------------------------------------------- password, devices, e-mails */
function ChangePassword({ setError, toast }) {
  const { t } = useT();
  const [cur, setCur] = useState("");
  const [p1, setP1] = useState("");
  const [p2, setP2] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const save = async (e) => {
    e.preventDefault();
    setErr("");
    if (p1 !== p2) { setErr(t("cp.mismatch")); return; }
    setBusy(true);
    try {
      await api.changePassword(cur, p1);
      setCur(""); setP1(""); setP2("");
      toast?.("good", t("cp.done"));
    } catch (x) { if (x instanceof AuthError) setError(x); else setErr(x.message); }
    setBusy(false);
  };

  return (
    <section>
      <SectionTitle aside={<Icon name="key" className="h-4 w-4" />}>{t("cp.title")}</SectionTitle>
      <Sheet className="p-5 sm:p-6">
        <p className="max-w-2xl text-sm leading-relaxed text-ink-soft">{t("cp.sub")}</p>
        <form onSubmit={save} className="mt-4 grid max-w-2xl gap-3 sm:grid-cols-3">
          {err && <div className="sm:col-span-3"><Notice tone="error">{err}</Notice></div>}
          <label className="block text-sm">
            <span className="mb-1 block text-ink-soft">{t("cp.current")}</span>
            <input type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} className={field} />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-ink-soft">{t("cp.new")}</span>
            <input type="password" autoComplete="new-password" minLength={8} value={p1} onChange={(e) => setP1(e.target.value)} className={field} />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-ink-soft">{t("cp.again")}</span>
            <input type="password" autoComplete="new-password" minLength={8} value={p2} onChange={(e) => setP2(e.target.value)} className={field} />
          </label>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 sm:col-span-3">
            <Button type="submit" disabled={busy || !cur || p1.length < 8 || !p2}>{busy && <Spinner />}{t("cp.save")}</Button>
            <span className="text-xs text-ink-soft">{t("cp.forgot")}</span>
          </div>
        </form>
      </Sheet>
    </section>
  );
}

function Devices({ setError, toast }) {
  const { t } = useT();
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try { await api.logoutEverywhere(); toast?.("good", t("ss.done")); } catch (x) { setError(x); }
    setBusy(false);
  };
  return (
    <section>
      <SectionTitle>{t("ss.title")}</SectionTitle>
      <Sheet>
        <Row title={t("ss.row")} sub={t("ss.sub")}>
          <Button kind="quiet" onClick={run} disabled={busy}>{busy ? <Spinner /> : <Icon name="devices" className="h-4 w-4" />}{t("ss.btn")}</Button>
        </Row>
      </Sheet>
    </section>
  );
}

function Emails({ user, onUser, emailReady, setError, toast }) {
  const { t } = useT();
  const [busy, setBusy] = useState("");
  const set = async (key, value) => {
    setBusy(key);
    try { await api.setEmails({ [key]: value }); await onUser(); toast?.("good", t("em.saved")); } catch (x) { setError(x); }
    setBusy("");
  };
  const rows = [["login_alerts", "em.login", "em.loginSub"], ["notify_done", "em.done", "em.doneSub"],
                ["deadline_reminders", "em.deadline", "em.deadlineSub"]];
  return (
    <section>
      <SectionTitle aside={<Icon name="mail" className="h-4 w-4" />}>{t("em.title")}</SectionTitle>
      <Sheet className="divide-y divide-rule">
        {!emailReady && <div className="px-5 py-4"><Notice tone="info">{t("em.off")}</Notice></div>}
        {rows.map(([k, title, sub]) => (
          <Row key={k} title={t(title)} sub={t(sub)}>
            <Switch on={user.emails?.[k]} disabled={busy === k} label={t(title)} onChange={(v) => set(k, v)} />
          </Row>
        ))}
      </Sheet>
    </section>
  );
}

/* ---------------------------------------------------------------- 2-step login */
function TwoFactor({ user, onUser, setError, toast }) {
  const { t } = useT();
  const [setup, setSetup] = useState(null);         // {secret, uri, qr} while turning it on
  const [codes, setCodes] = useState(null);         // recovery codes, shown once
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const on = user.two_factor;

  const run = async (fn) => {
    setBusy(true); setErr("");
    try { await fn(); } catch (x) { if (x instanceof AuthError) setError(x); else setErr(x.message); }
    setBusy(false);
  };
  const start = () => run(async () => { setSetup(await api.twoFactorSetup()); setCode(""); });
  const enable = (e) => { e.preventDefault(); run(async () => {
    const r = await api.twoFactorEnable(code.trim());
    setCodes(r.recovery_codes); setSetup(null); setCode("");
    await onUser();
    toast?.("good", t("tf.onToast"));
  }); };
  const disable = (e) => { e.preventDefault(); run(async () => {
    await api.twoFactorDisable(password, code.trim());
    setPassword(""); setCode("");
    await onUser();
    toast?.("info", t("tf.offToast"));
  }); };
  const saveCodes = () => {
    const text = `TaxSync AI - ${t("tf.codesTitle")}\n${user.email}\n\n${codes.join("\n")}\n\n${t("tf.codesHint")}\n`;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    a.download = "TaxSync_recovery_codes.txt";
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const copy = async (s) => { try { await navigator.clipboard.writeText(s); toast?.("info", t("tf.copied")); } catch { /* not allowed */ } };

  return (
    <section>
      <SectionTitle aside={<StatusPill on={on} />}>{t("tf.title")}</SectionTitle>
      <Sheet className="p-5 sm:p-6">
        <p className="max-w-2xl text-sm leading-relaxed text-ink-soft">{t("tf.sub")}</p>
        {err && <div className="mt-4"><Notice tone="error">{err}</Notice></div>}

        {codes && (
          <div className="mt-5 rounded-lg border border-verified bg-verified-bg p-4">
            <p className="font-semibold">{t("tf.codesTitle")}</p>
            <p className="mt-1 text-sm">{t("tf.codesHint")}</p>
            <ul className="num mt-3 grid grid-cols-2 gap-x-6 gap-y-1.5 font-mono text-sm sm:grid-cols-4">
              {codes.map((c) => <li key={c}>{c}</li>)}
            </ul>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button kind="quiet" onClick={saveCodes}><Icon name="download" className="h-4 w-4" />{t("tf.codesSave")}</Button>
              <Button kind="quiet" onClick={() => copy(codes.join("\n"))}><Icon name="copy" className="h-4 w-4" />{t("tf.copy")}</Button>
              <Button onClick={() => setCodes(null)}>{t("tf.codesDone")}</Button>
            </div>
          </div>
        )}

        {!on && !setup && !codes && (
          <Button className="mt-5" onClick={start} disabled={busy}>{busy ? <Spinner /> : <Icon name="shield" className="h-4 w-4" />}{t("tf.turnOn")}</Button>
        )}

        {!on && setup && (
          <form onSubmit={enable} className="mt-5 grid gap-6 md:grid-cols-[200px_1fr]">
            <div className="self-start justify-self-start rounded-lg border border-rule bg-white p-2">
              <img src={setup.qr} alt={t("tf.qrAlt")} width="184" height="184" className="block h-[184px] w-[184px]" />
            </div>
            <div className="min-w-0 space-y-4 text-sm">
              <ol className="list-decimal space-y-1.5 pl-5">
                <li>{t("tf.step1")}</li>
                <li>{t("tf.step2")}</li>
                <li>{t("tf.step3")}</li>
              </ol>
              <div>
                <p className="text-xs text-ink-soft">{t("tf.manual")}</p>
                <div className="mt-1 flex items-center gap-2">
                  <code className="min-w-0 break-all rounded bg-sheet-2 px-2 py-1 font-mono text-[13px]">{setup.secret.replace(/(.{4})/g, "$1 ").trim()}</code>
                  <Button kind="ghost" className="px-2" type="button" onClick={() => copy(setup.secret)} aria-label={t("tf.copy")}><Icon name="copy" className="h-4 w-4" /></Button>
                </div>
              </div>
              <label className="block max-w-xs">
                <span className="mb-1.5 block font-medium">{t("tf.code")}</span>
                <input autoFocus inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)}
                       className={`${field} num text-lg tracking-[0.3em]`} />
              </label>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={busy || code.trim().length < 6}>{busy && <Spinner />}{t("tf.confirm")}</Button>
                <Button kind="ghost" type="button" onClick={() => { setSetup(null); setErr(""); }}>{t("tf.cancel")}</Button>
              </div>
            </div>
          </form>
        )}

        {on && !codes && (
          <form onSubmit={disable} className="mt-5 grid max-w-xl gap-3 sm:grid-cols-2">
            <p className="text-sm font-medium sm:col-span-2">{t("tf.offTitle")}</p>
            <label className="block text-sm">
              <span className="mb-1 block text-ink-soft">{t("login.password")}</span>
              <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={field} />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block text-ink-soft">{t("tf.codeOrRecovery")}</span>
              <input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} className={`${field} num`} />
            </label>
            <div className="sm:col-span-2">
              <Button kind="quiet" type="submit" disabled={busy || !password || code.trim().length < 6}>{busy && <Spinner />}{t("tf.turnOff")}</Button>
            </div>
          </form>
        )}
      </Sheet>
    </section>
  );
}

function StatusPill({ on }) {
  const { t } = useT();
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${on ? "bg-verified-bg text-verified" : "bg-sheet-2 text-ink-soft"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${on ? "bg-verified" : "bg-ink-soft"}`} />{t(on ? "tf.on" : "tf.off")}
    </span>
  );
}

/* ---------------------------------------------------------------- DPDP: consent + my data */
function Privacy({ setError, toast }) {
  const { t, lang } = useT();
  const [c, setC] = useState(null);
  const [busy, setBusy] = useState(false);
  const [confirmOff, setConfirmOff] = useState(false);
  const [notice, setNotice] = useState(false);

  useEffect(() => { api.consents().then(setC).catch(setError); }, []);

  const setImprove = async (granted) => {
    setBusy(true);
    try {
      setC({ ...c, ...(await api.setConsents({ model_improvement: granted })) });
      setConfirmOff(false);
      toast?.(granted ? "good" : "info", t(granted ? "pv.onToast" : "pv.offToast"));
    } catch (x) { setError(x); }
    setBusy(false);
  };
  const improve = c?.current?.model_improvement;

  return (
    <section>
      <SectionTitle aside={<button className="font-medium text-primary underline underline-offset-2" onClick={() => setNotice(true)}>{t("pv.read")}</button>}>
        {t("pv.title")}
      </SectionTitle>
      <Sheet className="divide-y divide-rule">
        {!c ? <div className="p-5"><Skeleton className="h-24" /></div> : (
          <>
            <Row title={t("pv.processing")} sub={t("pv.processingSub")}>
              <span className="text-sm text-ink-soft">{t("pv.required")}</span>
            </Row>
            <Row title={t("pv.improve")} sub={t("pv.improveSub")}>
              <Switch on={improve} disabled={busy} label={t("pv.improve")}
                      onChange={(v) => (v ? setImprove(true) : setConfirmOff(true))} />
            </Row>
            {confirmOff && (
              <div className="bg-suggest-bg px-5 py-4 text-sm">
                <p>{t("pv.offWarn")}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button onClick={() => setImprove(false)} disabled={busy}>{busy && <Spinner />}{t("pv.offConfirm")}</Button>
                  <Button kind="ghost" onClick={() => setConfirmOff(false)}>{t("tf.cancel")}</Button>
                </div>
              </div>
            )}
            <Row title={t("pv.myData")} sub={t("pv.myDataSub")}>
              <a href={api.myDataUrl} download
                 className="inline-flex items-center gap-2 whitespace-nowrap rounded-md border border-rule-strong bg-sheet px-4 py-2 text-sm font-medium hover:bg-sheet-2">
                <Icon name="download" className="h-4 w-4" />{t("pv.download")}
              </a>
            </Row>
            <details className="group px-5 py-4">
              <summary className="cursor-pointer list-none text-sm font-medium">
                <span className="inline-flex items-center gap-1.5">
                  <Icon name="arrow" className="h-3.5 w-3.5 transition group-open:rotate-90" />{t("pv.history", { n: c.history.length })}
                </span>
              </summary>
              <ul className="mt-3 space-y-1.5 text-sm">
                {[...c.history].reverse().map((h, i) => (
                  <li key={i} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5">
                    <span>
                      <span className={h.granted ? "text-verified" : "text-danger"}>{t(h.granted ? "pv.given" : "pv.withdrawn")}</span>
                      {" · "}{t(h.purpose === "processing" ? "pv.processing" : "pv.improve")}
                    </span>
                    <span className="text-ink-soft">{when(h.at, lang)} · {t("pv.version", { v: h.notice_version })}</span>
                  </li>
                ))}
              </ul>
            </details>
          </>
        )}
      </Sheet>
      <NoticeModal open={notice} onClose={() => setNotice(false)} />
    </section>
  );
}

function Row({ title, sub, children }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-4">
      <div className="min-w-0 max-w-xl">
        <p className="font-medium">{title}</p>
        <p className="mt-0.5 text-sm leading-relaxed text-ink-soft">{sub}</p>
      </div>
      {children}
    </div>
  );
}

function Switch({ on, onChange, disabled, label }) {
  return (
    <button type="button" role="switch" aria-checked={!!on} aria-label={label} disabled={disabled} onClick={() => onChange(!on)}
            className={`relative h-6 w-11 shrink-0 rounded-full transition disabled:opacity-50 ${on ? "bg-primary" : "bg-rule-strong"}`}>
      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${on ? "left-[22px]" : "left-0.5"}`} />
    </button>
  );
}

/* ---------------------------------------------------------------- right to erasure */
function DeletedReport({ report, onClose }) {
  const { t, lang } = useT();
  const rows = [["dl.r.cases", report.cases], ["dl.r.documents", report.documents], ["dl.r.files", report.stored_files],
                ["dl.r.consents", report.consent_records], ["dl.r.samples", report.training_samples]];
  return (
    <div className="space-y-8">
      <PageHeader title={t("dl.doneTitle")} sub={t("dl.done", { email: report.account, at: when(report.deleted_at, lang) })} />
      <Sheet className="max-w-xl p-5 sm:p-6">
        <SectionTitle>{t("dl.what")}</SectionTitle>
        <dl className="divide-y divide-rule text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="flex justify-between py-2.5"><dt className="text-ink-soft">{t(k)}</dt><dd className="num font-semibold">{v}</dd></div>
          ))}
        </dl>
        <p className="mt-4 text-xs leading-relaxed text-ink-soft">{t("dl.kept")}</p>
        <Button className="mt-5" onClick={onClose}>{t("dl.close")}</Button>
      </Sheet>
    </div>
  );
}

function DeleteAccount({ onDone }) {
  const { t } = useT();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const del = async (e) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try { onDone((await api.deleteAccount(password)).report); return; }
    catch (x) { setErr(x.message); }
    setBusy(false);
  };

  return (
    <section>
      <SectionTitle>{t("dl.title")}</SectionTitle>
      <div className="rounded-xl border border-danger/40 bg-sheet p-5 shadow-card sm:p-6">
        <p className="max-w-2xl text-sm leading-relaxed">{t("dl.sub")}</p>
        {!open ? (
          <Button kind="danger-outline" className="mt-4" onClick={() => setOpen(true)}>
            <Icon name="trash" className="h-4 w-4" />{t("dl.start")}
          </Button>
        ) : (
          <form onSubmit={del} className="mt-4 max-w-sm space-y-3">
            {err && <Notice tone="error">{err}</Notice>}
            <label className="block text-sm">
              <span className="mb-1 block font-medium">{t("dl.password")}</span>
              <input type="password" autoFocus autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} className={field} />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button kind="destructive" type="submit" disabled={busy || !password}>{busy && <Spinner />}{t("dl.confirm")}</Button>
              <Button kind="ghost" type="button" onClick={() => { setOpen(false); setPassword(""); setErr(""); }}>{t("tf.cancel")}</Button>
            </div>
          </form>
        )}
      </div>
    </section>
  );
}
