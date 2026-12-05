import { useEffect, useMemo, useState } from "react";
import { AuthError, api } from "./api/client.js";
import CommandPalette from "./components/CommandPalette.jsx";
import Shell, { NAV, useTheme } from "./components/Shell.jsx";
import { useToast } from "./components/Toast.jsx";
import { Notice, Spinner } from "./components/ui.jsx";
import { useT } from "./i18n.jsx";
import AdminUsers from "./pages/AdminUsers.jsx";
import Compare from "./pages/Compare.jsx";
import Documents from "./pages/Documents.jsx";
import Help from "./pages/Help.jsx";
import History from "./pages/History.jsx";
import Login from "./pages/Login.jsx";
import Overview from "./pages/Overview.jsx";
import Review from "./pages/Review.jsx";
import ModelHealth from "./pages/ModelHealth.jsx";
import Settings from "./pages/Settings.jsx";
import WhatIf from "./pages/WhatIf.jsx";

const caseKey = (uid) => `taxsync.case.${uid}`;
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { v ? localStorage.setItem(k, v) : localStorage.removeItem(k); } catch { /* private mode */ } },
};

export default function App() {
  const { t, lang, setLang } = useT();
  const toast = useToast();
  const [theme, flipTheme] = useTheme();
  const [user, setUser] = useState(undefined);            // undefined = checking, null = logged out
  const [retention, setRetention] = useState(24);
  const [emailReady, setEmailReady] = useState(false);
  const [page, setPage] = useState("documents");
  const [kase, setKase] = useState(null);
  const [error, setErrorText] = useState("");
  const [palette, setPalette] = useState(false);

  const setError = (x) => {
    if (x instanceof AuthError) { setUser(null); setKase(null); return; }
    const msg = typeof x === "string" ? x : x?.message || "";
    setErrorText(msg);
    if (msg) toast("error", msg);
  };

  async function openCaseById(id, uid) {
    const c = await api.getCase(id);
    setKase(c);
    store.set(caseKey(uid), c.id);
    setPage(c.active_job ? "documents" : c.tax ? "overview" : c.documents.length ? "review" : "documents");
  }

  async function boot() {
    // a "forgot password" (?reset=...) or "confirm e-mail" (?verify=...) link: show that form even if this
    // browser is still logged in (possibly as someone else)
    const q = new URLSearchParams(window.location.search);
    if (q.get("reset") || q.get("verify")) {
      await api.logout().catch(() => {});
      setUser(null);
      return;
    }
    try {
      const me = await api.me();
      setUser(me.user);
      setRetention(me.retention_hours);
      setEmailReady(!!me.email_ready);
      const saved = store.get(caseKey(me.user.id));
      const pick = (saved && me.cases.find((c) => c.id === saved)) || me.cases[0];
      if (pick) {
        try { await openCaseById(pick.id, me.user.id); return; } catch (e) { if (e instanceof AuthError) throw e; }
      }
      const c = await api.newCase();
      store.set(caseKey(me.user.id), c.id);
      setKase(c);
      setPage("documents");
    } catch (e) {
      setUser(null);
      if (!(e instanceof AuthError)) setErrorText(e.message);
    }
  }
  useEffect(() => { boot(); }, []);

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" && user) { e.preventDefault(); setPalette((x) => !x); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [user]);

  const refresh = async () => {
    try { setKase(await api.getCase(kase.id)); } catch (e) { setError(e); }
  };
  const startOver = async () => {
    try {
      const c = await api.newCase();
      store.set(caseKey(user.id), c.id);
      setKase(c);
      setPage("documents");
      setErrorText("");
      toast("info", t("toast.newCase"));
    } catch (e) { setError(e); }
  };
  const logout = async () => {
    await api.logout().catch(() => {});
    setUser(null);
    setKase(null);
  };
  const go = (p) => { setErrorText(""); setPage(p); window.scrollTo({ top: 0 }); };
  const hasDocs = kase?.documents?.length > 0;
  const canGo = (p) => ({ documents: true, history: true, settings: true, help: true, models: !!user?.is_admin,
                          users: !!user?.is_admin, overview: hasDocs, review: hasDocs, compare: !!kase?.tax, whatif: hasDocs }[p]);

  const actions = useMemo(() => [
    ...NAV.map((n) => ({ id: `go-${n.key}`, icon: n.icon, label: t("pal.go", { p: t(`nav.${n.key}`) }),
                         keywords: n.key, disabled: !canGo(n.key), run: () => go(n.key) })),
    { id: "go-settings", icon: "gear", label: t("pal.go", { p: t("nav.settings") }),
      keywords: "settings security privacy 2fa two factor otp authenticator consent delete data dpdp", run: () => go("settings") },
    { id: "go-help", icon: "help", label: t("pal.go", { p: t("nav.help") }),
      keywords: "help manual guide faq glossary tds 80c 87a madad", run: () => go("help") },
    ...(user?.is_admin ? [{ id: "go-models", icon: "spark", label: t("pal.go", { p: t("nav.models") }),
                            keywords: "admin model monitoring health drift corrections", run: () => go("models") },
                          { id: "go-users", icon: "users", label: t("pal.go", { p: t("nav.users") }),
                            keywords: "admin users accounts delete test", run: () => go("users") }] : []),
    { id: "export", icon: "table", label: `${t("ex.label")} (${t("ex.xlsx")})`, disabled: !kase?.documents?.length,
      keywords: "excel csv export download values spreadsheet", run: () => { window.location.href = api.exportUrl(kase.id, "xlsx"); } },
    { id: "new", icon: "plus", label: t("pal.new"), run: startOver },
    { id: "report", icon: "download", label: t("pal.report"), disabled: !kase?.tax,
      run: () => { window.location.href = api.reportUrl(kase.id, lang); } },
    { id: "theme", icon: theme === "dark" ? "sun" : "moon", label: t("pal.theme"), keywords: "dark light theme", run: flipTheme },
    { id: "lang", icon: "globe", label: t("pal.lang"), keywords: "hindi english language bhasha",
      run: () => setLang(lang === "en" ? "hi" : "en") },
    { id: "logout", icon: "logout", label: t("pal.logout"), run: logout },
  ], [t, lang, theme, kase, user]);

  if (user === undefined) {
    return <div className="grid min-h-screen place-items-center text-ink-soft"><Spinner className="h-6 w-6" /></div>;
  }
  if (user === null) {
    return (
      <>
        {error && <div className="fixed inset-x-0 top-4 z-20 mx-auto max-w-md px-4"><Notice tone="error">{error}</Notice></div>}
        <Login onLoggedIn={() => { setErrorText(""); boot(); }} />
      </>
    );
  }

  const reloadUser = async () => {
    try { setUser((await api.me()).user); } catch (e) { setError(e); }
  };
  const shared = { kase, setKase, refresh, setError, go, startOver, retention, toast, emailReady,
                   openCase: (id) => openCaseById(id, user.id).catch(setError),
                   user, onUser: reloadUser,
                   onDeleted: () => { store.set(caseKey(user.id), null); setUser(null); setKase(null); setPage("documents"); } };
  const Page = { overview: Overview, documents: Documents, review: Review, compare: Compare, whatif: WhatIf, history: History,
                 settings: Settings, models: ModelHealth, users: AdminUsers, help: Help }[page];
  return (
    <>
      <Shell page={page} setPage={go} canGo={canGo} onNew={startOver} caseId={kase?.id} user={user} onLogout={logout}
             retention={retention} onPalette={() => setPalette(true)} theme={theme} flipTheme={flipTheme}>
        <div className="mx-auto max-w-6xl">
          {error && <div className="mb-6"><Notice tone="error">{error}</Notice></div>}
          {!kase && <p className="text-ink-soft">…</p>}
          {kase && <div key={`${page}-${kase.id}`} className="page-in"><Page {...shared} /></div>}
        </div>
      </Shell>
      <CommandPalette open={palette} onClose={() => setPalette(false)} actions={actions} />
    </>
  );
}
