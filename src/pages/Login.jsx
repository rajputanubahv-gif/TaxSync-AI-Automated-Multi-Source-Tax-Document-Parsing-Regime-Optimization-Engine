import { useEffect, useRef, useState } from "react";
import { api } from "../api/client.js";
import NoticeModal from "../components/NoticeModal.jsx";
import { Brand } from "../components/Shell.jsx";
import { Button, Icon, Notice, Spinner } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";
import { inr } from "../lib/format.js";

const POINTS = ["login.p1", "login.p2", "login.p3"];

export default function Login({ onLoggedIn }) {
  const { t, lang, setLang } = useT();
  const [verifyToken] = useState(() => new URLSearchParams(window.location.search).get("verify"));
  const [mode, setMode] = useState(() => (new URLSearchParams(window.location.search).get("reset") ? "reset"
                                          : verifyToken ? "verifying" : "login"));
  const [info, setInfo] = useState("");
  const [sentTo, setSentTo] = useState(null);      // after registering: {email, delivery, hours}
  const [unverified, setUnverified] = useState(""); // login refused until the e-mail is confirmed
  const verifying = useRef(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [agree, setAgree] = useState(false);
  const [improve, setImprove] = useState(false);
  const [notice, setNotice] = useState(false);
  const [ticket, setTicket] = useState(null);      // set after a correct password when 2-step login is on
  const [code, setCode] = useState("");
  const isNew = mode === "register";

  // the link from the confirmation e-mail opens the app with ?verify=<token>
  useEffect(() => {
    if (mode !== "verifying" || verifying.current) return;
    verifying.current = true;
    window.history.replaceState(null, "", window.location.pathname);
    api.verifyEmail(verifyToken)
      .then((r) => { setEmail(r.email); setInfo(t("vf.done")); })
      .catch(() => setError(t("vf.invalid")))
      .finally(() => setMode("login"));
  }, []);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setUnverified("");
    try {
      if (ticket) {
        const r = await api.login2fa(ticket, code);
        onLoggedIn(r.user);
      } else {
        const r = isNew ? await api.register(email, password, agree, improve) : await api.login(email, password);
        if (r.verify) { setSentTo(r); setMode("verify-sent"); setPassword(""); }
        else if (r.two_factor) { setTicket(r.ticket); setCode(""); }
        else onLoggedIn(r.user);
      }
    } catch (err) {
      if (err.code === "ticket_expired") { setTicket(null); setPassword(""); }
      if (err.code === "email_unverified") setUnverified(err.data?.email || email);
      else setError(err.message);
    }
    setBusy(false);
  }

  async function resend(to) {
    setBusy(true);
    try { await api.resendVerification(to); setInfo(t("vf.resent")); setError(""); }
    catch (err) { setError(err.message); }
    setBusy(false);
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <section className="hidden flex-col justify-between bg-side p-12 text-side-ink lg:flex xl:p-16">
        <Brand inverse size="lg" sub={t("shell.fy")} />
        <div className="max-w-md">
          <h1 className="text-[34px] font-semibold leading-[1.15] tracking-tight xl:text-[40px]">{t("login.hero")}</h1>
          <ul className="mt-8 space-y-3.5">
            {POINTS.map((key) => (
              <li key={key} className="flex items-start gap-3 text-side-soft">
                <Icon name="check" className="mt-0.5 h-5 w-5 shrink-0 text-side-mark" />{t(key)}
              </li>
            ))}
          </ul>
          {/* what a result looks like, clearly marked as an example */}
          <figure className="mt-10 rounded-lg border border-side-rule p-5">
            <figcaption className="text-xs text-side-soft">{t("login.example")}</figcaption>
            <dl className="mt-3 text-sm">
              {[["wi.old", 54450], ["wi.new", 0]].map(([k, v]) => (
                <div key={k} className="flex justify-between py-1.5"><dt className="text-side-soft">{t(k)}</dt><dd className="num">{inr(v)}</dd></div>
              ))}
              <div className="mt-1.5 flex justify-between border-t border-side-ink/60 py-2.5 font-semibold" style={{ borderBottom: "3px double currentColor" }}>
                <dt>{t("cmp.saves", { r: t("regime.new") })}</dt><dd className="num">{inr(54450)}</dd>
              </div>
            </dl>
          </figure>
        </div>
        <p className="text-sm text-side-soft">{t("shell.ay")}</p>
      </section>

      <section className="relative flex items-center justify-center px-5 py-12">
        <button type="button" onClick={() => setLang(lang === "en" ? "hi" : "en")}
                className="absolute right-5 top-5 inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium text-ink-soft hover:bg-sheet-2 hover:text-ink">
          <Icon name="globe" className="h-4 w-4" />{t("shell.lang")}
        </button>
        {mode === "verifying" ? (
          <p className="flex items-center gap-2 text-ink-soft"><Spinner />{t("vf.checking")}</p>
        ) : mode === "verify-sent" ? (
          <div className="w-full max-w-sm space-y-5">
            <div className="lg:hidden"><Brand /></div>
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">{t("vf.checkTitle")}</h2>
              <p className="mt-1 text-sm text-ink-soft">{t("vf.checkSub", { email: sentTo.email, h: sentTo.hours })}</p>
            </div>
            {info && <Notice tone="good">{info}</Notice>}
            {error && <Notice tone="error">{error}</Notice>}
            <Notice tone="info">{t(sentTo.delivery === "console" ? "vf.console" : "vf.spam")}</Notice>
            <Button kind="quiet" className="w-full py-2.5" disabled={busy} onClick={() => resend(sentTo.email)}>
              {busy && <Spinner />}<Icon name="mail" className="h-4 w-4" />{t("vf.resend")}
            </Button>
            <button type="button" className="w-full text-center text-sm text-ink-soft underline"
                    onClick={() => { setMode("login"); setEmail(sentTo.email); setInfo(""); setError(""); }}>{t("pw.back")}</button>
          </div>
        ) : (mode === "forgot" || mode === "reset") ? (
          <PasswordHelp mode={mode} setMode={setMode} startEmail={email}
                        onDone={(msg) => { setMode("login"); setPassword(""); setError(""); setInfo(msg); }} />
        ) : (
        <form onSubmit={submit} className="w-full max-w-sm space-y-5">
          <div className="lg:hidden"><Brand /></div>
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">{t(ticket ? "login.2fa.title" : isNew ? "login.create" : "login.welcome")}</h2>
            <p className="mt-1 text-sm text-ink-soft">{t(ticket ? "login.2fa.sub" : isNew ? "login.sub.register" : "login.sub.login")}</p>
          </div>
          {error && <Notice tone="error">{error}</Notice>}
          {info && !error && <Notice tone="good">{info}</Notice>}
          {unverified && (
            <Notice tone="warn">
              <p>{t("vf.unverified", { email: unverified })}</p>
              <button type="button" disabled={busy} onClick={() => resend(unverified)}
                      className="mt-2 inline-flex items-center gap-1.5 font-semibold underline underline-offset-2">
                <Icon name="mail" className="h-4 w-4" />{t("vf.resend")}
              </button>
            </Notice>
          )}
          {ticket ? (
            <>
              <label className="block text-sm">
                <span className="mb-1.5 block font-medium">{t("login.2fa.code")}</span>
                <input autoFocus inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)}
                       className="num w-full rounded-md border border-rule-strong px-3 py-2.5 text-lg tracking-[0.3em]" />
                <span className="mt-1 block text-xs text-ink-soft">{t("login.2fa.hint")}</span>
              </label>
              <Button type="submit" disabled={busy || code.trim().length < 6} className="w-full py-2.5">{busy && <Spinner />}{t("login.2fa.btn")}</Button>
              <button type="button" className="w-full text-center text-sm text-ink-soft underline" onClick={() => { setTicket(null); setError(""); }}>
                {t("login.2fa.back")}
              </button>
            </>
          ) : (<>
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">{t("login.email")}</span>
            <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)}
                   className="w-full rounded-md border border-rule-strong px-3 py-2.5" />
          </label>
          <label className="block text-sm">
            <span className="mb-1.5 flex items-baseline justify-between gap-3 font-medium">
              {t("login.password")}
              {!isNew && (
                <button type="button" className="text-xs font-medium text-primary underline underline-offset-2"
                        onClick={() => { setMode("forgot"); setError(""); setInfo(""); }}>{t("login.forgot")}</button>
              )}
            </span>
            <input type="password" required minLength={8} autoComplete={isNew ? "new-password" : "current-password"}
                   value={password} onChange={(e) => setPassword(e.target.value)}
                   className="w-full rounded-md border border-rule-strong px-3 py-2.5" />
            {isNew && <span className="mt-1 block text-xs text-ink-soft">{t("login.min")}</span>}
          </label>
          {isNew && (
            <div className="space-y-2.5 text-sm">
              <label className="flex items-start gap-2.5">
                <input type="checkbox" required checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-1" />
                <span>{t("login.agree")}{" "}
                  <button type="button" className="font-medium text-primary underline underline-offset-2" onClick={() => setNotice(true)}>{t("pv.read")}</button>
                </span>
              </label>
              <label className="flex items-start gap-2.5 text-ink-soft">
                <input type="checkbox" checked={improve} onChange={(e) => setImprove(e.target.checked)} className="mt-1" />
                <span>{t("login.improve")}</span>
              </label>
            </div>
          )}
          <Button type="submit" disabled={busy || (isNew && !agree)} className="w-full py-2.5">{busy && <Spinner />}{t(isNew ? "login.btn.register" : "login.btn.login")}</Button>
          <p className="text-center text-sm text-ink-soft">
            {t(isNew ? "login.switch.toLogin" : "login.switch.toRegister")}{" "}
            <button type="button" className="font-medium text-primary underline underline-offset-2" onClick={() => { setMode(isNew ? "login" : "register"); setError(""); }}>
              {t(isNew ? "login.link.login" : "login.link.register")}
            </button>
          </p>
          </>)}
        </form>
        )}
        <NoticeModal open={notice} onClose={() => setNotice(false)} />
      </section>
    </div>
  );
}

/* forgot password (ask for a link) and reset password (the link opens the app with ?reset=<token>) */
function PasswordHelp({ mode, setMode, startEmail, onDone }) {
  const { t } = useT();
  const [email, setEmail] = useState(startEmail || "");
  const [p1, setP1] = useState("");
  const [p2, setP2] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(null);
  const [expired, setExpired] = useState(false);
  const token = new URLSearchParams(window.location.search).get("reset") || "";
  const back = () => {
    window.history.replaceState(null, "", window.location.pathname);
    setMode("login");
  };

  async function submit(e) {
    e.preventDefault();
    setError("");
    if (mode === "reset" && p1 !== p2) { setError(t("pw.mismatch")); return; }
    setBusy(true);
    try {
      if (mode === "forgot") setSent(await api.forgotPassword(email));
      else {
        const r = await api.resetPassword(token, p1);
        window.history.replaceState(null, "", window.location.pathname);
        onDone(t(r.two_factor ? "pw.done2fa" : "pw.done"));
      }
    } catch (err) {
      setError(err.message);
      if (err.code === "reset_invalid") setExpired(true);
    }
    setBusy(false);
  }

  const field = "w-full rounded-md border border-rule-strong px-3 py-2.5";
  return (
    <form onSubmit={submit} className="w-full max-w-sm space-y-5">
      <div className="lg:hidden"><Brand /></div>
      <div>
        <h2 className="text-2xl font-semibold tracking-tight">{t(mode === "forgot" ? "pw.title.forgot" : "pw.title.reset")}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t(mode === "forgot" ? "pw.sub.forgot" : "pw.sub.reset")}</p>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {mode === "forgot" && sent && (
        <>
          <Notice tone="good">{t("pw.sent", { m: sent.minutes })}</Notice>
          {sent.delivery === "console" && <Notice tone="info">{t("pw.console")}</Notice>}
          {sent.delivery === "none" && <Notice tone="warn">{t("pw.none")}</Notice>}
        </>
      )}
      {mode === "forgot" && !sent && (
        <>
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">{t("login.email")}</span>
            <input type="email" required autoFocus autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} className={field} />
          </label>
          <Button type="submit" disabled={busy || !email} className="w-full py-2.5">{busy && <Spinner />}{t("pw.send")}</Button>
        </>
      )}
      {mode === "reset" && !expired && (
        <>
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">{t("pw.new")}</span>
            <input type="password" required minLength={8} autoFocus autoComplete="new-password" value={p1}
                   onChange={(e) => setP1(e.target.value)} className={field} />
          </label>
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">{t("pw.again")}</span>
            <input type="password" required minLength={8} autoComplete="new-password" value={p2}
                   onChange={(e) => setP2(e.target.value)} className={field} />
          </label>
          <Button type="submit" disabled={busy || p1.length < 8 || !p2} className="w-full py-2.5">{busy && <Spinner />}{t("pw.save")}</Button>
        </>
      )}
      {expired && (
        <Button type="button" kind="quiet" className="w-full py-2.5"
                onClick={() => { window.history.replaceState(null, "", window.location.pathname); setExpired(false); setError(""); setMode("forgot"); }}>
          {t("pw.askNew")}
        </Button>
      )}
      <button type="button" className="w-full text-center text-sm text-ink-soft underline" onClick={back}>{t("pw.back")}</button>
    </form>
  );
}
