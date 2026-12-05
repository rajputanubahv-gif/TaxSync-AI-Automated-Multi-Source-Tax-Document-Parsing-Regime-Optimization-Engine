import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client.js";
import { Button, Icon, Notice, PageHeader, Sheet, Skeleton, Spinner } from "../components/ui.jsx";
import { useT } from "../i18n.jsx";

const when = (iso, lang, never) => {
  if (!iso) return never;
  try { return new Date(iso).toLocaleDateString(lang === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "short", year: "numeric" }); }
  catch { return iso; }
};

/* admins only: every account, and a safe way to remove test accounts (admins and yourself are locked) */
export default function AdminUsers({ setError, toast }) {
  const { t, lang } = useT();
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState(() => new Set());
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);

  const load = () => api.adminUsers().then(setData).catch((e) => { setError(e); setData(false); });
  useEffect(() => { load(); }, []);

  const locked = (u) => u.is_admin || u.id === data?.me;
  const shown = useMemo(() => (data?.users || []).filter((u) => u.email.includes(q.trim().toLowerCase())), [data, q]);
  const toggle = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const pickTest = () => setPicked(new Set((data?.users || []).filter((u) => !locked(u) && u.email.endsWith("@test.in")).map((u) => u.id)));
  const allShown = shown.filter((u) => !locked(u));
  const allOn = allShown.length > 0 && allShown.every((u) => picked.has(u.id));

  const remove = async () => {
    setBusy(true);
    try {
      const r = await api.adminDeleteUsers([...picked]);
      setResult(r);
      setPicked(new Set());
      setConfirm(false);
      toast?.("good", t("us.deleted", { n: r.deleted.length }));
      await load();
    } catch (e) { setError(e); }
    setBusy(false);
  };

  return (
    <div className="space-y-6">
      <PageHeader title={t("us.title")} sub={t("us.sub")} />

      {data === null && <Skeleton className="h-64" />}
      {data && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <label className="relative min-w-0 flex-1 sm:max-w-xs">
              <span className="sr-only">{t("us.search")}</span>
              <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-soft" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("us.search")}
                     className="w-full rounded-md border border-rule-strong bg-sheet py-2 pl-9 pr-3 text-sm" />
            </label>
            <Button kind="quiet" onClick={pickTest}>{t("us.selectTest")}</Button>
            {picked.size > 0 && <Button kind="ghost" onClick={() => setPicked(new Set())}>{t("us.clear")}</Button>}
            <Button kind="danger-outline" className="sm:ml-auto" disabled={!picked.size} onClick={() => setConfirm(true)}>
              <Icon name="trash" className="h-4 w-4" />{t("us.delete", { n: picked.size })}
            </Button>
          </div>

          {confirm && (
            <div className="rounded-lg border border-danger/50 bg-danger-bg px-5 py-4 text-sm">
              <p className="font-medium text-danger">{t("us.confirm", { n: picked.size })}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button kind="destructive" onClick={remove} disabled={busy}>{busy && <Spinner />}{t("us.confirmBtn")}</Button>
                <Button kind="ghost" onClick={() => setConfirm(false)}>{t("us.cancel")}</Button>
              </div>
            </div>
          )}
          {result && (
            <Notice tone="good">
              {t("us.deleted", { n: result.deleted.length })}
              {result.skipped.length > 0 && <> {t("us.skipped", { n: result.skipped.length })}</>}
            </Notice>
          )}

          <Sheet className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="border-b border-rule text-left text-xs text-ink-soft">
                <tr>
                  <th className="w-10 px-4 py-3">
                    <input type="checkbox" aria-label={t("us.selectTest")} checked={allOn} disabled={!allShown.length}
                           onChange={() => setPicked(allOn ? new Set() : new Set(allShown.map((u) => u.id)))} />
                  </th>
                  <th className="py-3 pr-3 font-medium">{t("us.c.email")}</th>
                  <th className="py-3 pr-3 font-medium">{t("us.c.created")}</th>
                  <th className="py-3 pr-3 font-medium">{t("us.c.last")}</th>
                  <th className="py-3 pr-3 text-right font-medium">{t("us.c.cases")}</th>
                  <th className="py-3 pr-4 text-right font-medium">{t("us.c.docs")}</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((u) => (
                  <tr key={u.id} className={`border-b border-rule last:border-0 ${picked.has(u.id) ? "bg-danger-bg/50" : ""}`}>
                    <td className="px-4 py-2.5">
                      <input type="checkbox" checked={picked.has(u.id)} disabled={locked(u)} title={locked(u) ? t("us.locked") : undefined}
                             aria-label={u.email} onChange={() => toggle(u.id)} />
                    </td>
                    <td className="py-2.5 pr-3">
                      <span className="flex flex-wrap items-center gap-1.5">
                        <span className="break-all font-medium">{u.email}</span>
                        {u.id === data.me && <Pill cls="bg-primary-soft text-primary">{t("us.you")}</Pill>}
                        {u.is_admin && <Pill cls="bg-auto-bg text-auto">{t("us.admin")}</Pill>}
                        {u.two_factor && <Pill cls="bg-verified-bg text-verified">{t("us.2fa")}</Pill>}
                        {!u.email_verified && <Pill cls="bg-suggest-bg text-suggest">{t("us.unverified")}</Pill>}
                      </span>
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3 text-ink-soft">{when(u.created_at, lang, t("us.never"))}</td>
                    <td className="whitespace-nowrap py-2.5 pr-3 text-ink-soft">{when(u.last_login_at, lang, t("us.never"))}</td>
                    <td className="num py-2.5 pr-3 text-right">{u.cases}</td>
                    <td className="num py-2.5 pr-4 text-right">{u.documents}</td>
                  </tr>
                ))}
                {!shown.length && <tr><td colSpan={6} className="px-4 py-6 text-center text-ink-soft">{t("us.none")}</td></tr>}
              </tbody>
            </table>
          </Sheet>
          <p className="text-sm text-ink-soft">{t("us.total", { n: data.users.length, s: picked.size })}</p>
        </>
      )}
    </div>
  );
}

function Pill({ cls, children }) {
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${cls}`}>{children}</span>;
}
