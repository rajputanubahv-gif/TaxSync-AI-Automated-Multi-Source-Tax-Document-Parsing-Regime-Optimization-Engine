import { useState } from "react";
import { useT } from "../i18n.jsx";
import { Button, Icon } from "./ui.jsx";

export const NAV = [
  { key: "overview", icon: "home" },
  { key: "documents", icon: "upload" },
  { key: "review", icon: "edit" },
  { key: "compare", icon: "scale" },
  { key: "whatif", icon: "sliders" },
  { key: "history", icon: "history" },
];

export function useTheme() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "light");
  const flip = () => {
    const t = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("taxsync.theme", t); } catch { /* private mode */ }
    setTheme(t);
  };
  return [theme, flip];
}

export default function Shell({ page, setPage, canGo, onNew, caseId, user, onLogout, retention, onPalette, theme, flipTheme, children }) {
  const { t, lang, setLang } = useT();
  const mac = typeof navigator !== "undefined" && /Mac/.test(navigator.platform);
  return (
    <div className="min-h-screen md:grid md:grid-cols-[248px_1fr]">
      <aside className="sticky top-0 hidden h-screen flex-col border-r border-side-rule bg-side px-3 py-5 text-side-ink md:flex">
        <div className="px-3"><Brand inverse sub={t("shell.fy")} /></div>
        <button onClick={onPalette}
                className="mx-1 mt-6 flex items-center gap-2 rounded-md border border-side-rule px-3 py-2 text-left text-sm text-side-soft transition hover:bg-side-hover hover:text-side-ink">
          <Icon name="search" className="h-4 w-4" />
          <span className="flex-1 truncate">{t("shell.search")}</span>
          <kbd className="rounded border border-side-rule px-1.5 font-sans text-[11px]">{mac ? "⌘" : "Ctrl"} K</kbd>
        </button>
        <nav className="mt-5 space-y-0.5" aria-label="Main">
          {NAV.map((n) => {
            const on = page === n.key;
            return (
              <button key={n.key} onClick={() => setPage(n.key)} disabled={!canGo(n.key)} aria-current={on ? "page" : undefined}
                      className={`relative flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm transition disabled:opacity-35 ${
                        on ? "bg-side-active font-semibold text-side-ink" : "text-side-soft hover:bg-side-hover hover:text-side-ink"}`}>
                {on && <span aria-hidden className="absolute inset-y-1.5 left-0 w-[3px] rounded-full bg-side-mark" />}
                <Icon name={n.icon} className="h-[18px] w-[18px]" />
                {t(`nav.${n.key}`)}
              </button>
            );
          })}
        </nav>
        <div className="mt-0.5"><SideLink page={page} setPage={setPage} id="help" icon="help" label={t("nav.help")} /></div>
        {user?.is_admin && (
          <div className="mt-5 border-t border-side-rule pt-4">
            <p className="px-3 pb-1.5 text-[11px] font-medium uppercase tracking-wider text-side-soft/80">Admin</p>
            <SideLink page={page} setPage={setPage} id="models" icon="spark" label={t("nav.models")} />
            <SideLink page={page} setPage={setPage} id="users" icon="users" label={t("nav.users")} />
          </div>
        )}
        <div className="mt-auto space-y-4 px-1">
          <button onClick={onNew}
                  className="flex w-full items-center justify-center gap-2 rounded-md border border-side-rule px-3 py-2 text-sm font-medium text-side-ink transition hover:bg-side-hover">
            <Icon name="plus" className="h-4 w-4" />{t("shell.new")}
          </button>
          <div className="border-t border-side-rule pt-4">
            <p className="flex items-center gap-1.5 truncate text-sm font-medium" title={user?.email}>
              <span className="truncate">{user?.email}</span>
              {user?.two_factor && <span title={t("tf.on")}><Icon name="shield" className="h-3.5 w-3.5 shrink-0 text-side-mark" /></span>}
            </p>
            <p className="mt-1 text-xs leading-relaxed text-side-soft">{t("shell.retention", { h: retention })}</p>
            <div className="mt-2 flex items-center gap-4">
              <button onClick={() => setPage("settings")} aria-current={page === "settings" ? "page" : undefined}
                      className={`inline-flex items-center gap-1.5 text-xs font-medium hover:text-side-ink ${page === "settings" ? "text-side-ink" : "text-side-soft"}`}>
                <Icon name="gear" className="h-3.5 w-3.5" />{t("nav.settings")}
              </button>
              <button onClick={onLogout} className="inline-flex items-center gap-1.5 text-xs font-medium text-side-soft hover:text-side-ink">
                <Icon name="logout" className="h-3.5 w-3.5" />{t("shell.logout")}
              </button>
            </div>
          </div>
          <p className="text-[11px] leading-relaxed text-side-soft/80">{t("shell.disclaimer")}</p>
        </div>
      </aside>

      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-rule bg-paper/85 px-3 backdrop-blur-md sm:px-8">
          <div className="min-w-0 md:hidden"><Brand compact /></div>
          <p className="hidden text-sm text-ink-soft md:block">
            {t("shell.ay")} <span className="px-1 text-rule-strong">/</span> {t("shell.calc", { id: caseId?.slice(0, 8) })}
          </p>
          <div className="flex items-center gap-0.5 sm:gap-1">
            <Button kind="ghost" className="px-2 md:hidden" onClick={onPalette} aria-label={t("shell.search")}><Icon name="search" /></Button>
            <Button kind="ghost" className="gap-1.5 px-2 py-2 sm:px-2.5" onClick={() => setLang(lang === "en" ? "hi" : "en")} aria-label="Language">
              <Icon name="globe" className="h-4.5 w-4.5" /><span className="whitespace-nowrap">{t("shell.lang")}</span>
            </Button>
            <Button kind="ghost" onClick={flipTheme} aria-label={t("shell.theme")} className="px-2 py-2 sm:px-2.5">
              <Icon name={theme === "dark" ? "sun" : "moon"} />
            </Button>
            <Button kind="ghost" className="px-2 md:hidden" onClick={() => setPage("help")}
                    aria-label={t("nav.help")} title={t("nav.help")}><Icon name="help" /></Button>
            <Button kind="ghost" className="px-2 md:hidden" onClick={() => setPage("settings")}
                    aria-label={t("nav.settings")} title={t("nav.settings")}><Icon name="gear" /></Button>
            <Button kind="ghost" className="px-2 md:hidden" onClick={onLogout} aria-label={t("shell.logout")} title={t("shell.logout")}><Icon name="logout" /></Button>
          </div>
        </header>
        <main className="px-4 pb-28 pt-8 sm:px-8 md:pb-14 md:pt-10">{children}</main>
      </div>

      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-6 border-t border-rule bg-sheet/95 backdrop-blur md:hidden">
        {NAV.map((n) => (
          <button key={n.key} onClick={() => setPage(n.key)} disabled={!canGo(n.key)}
                  aria-current={page === n.key ? "page" : undefined}
                  className={`flex flex-col items-center gap-1 py-2.5 text-[10px] font-medium disabled:opacity-40 ${
                    page === n.key ? "text-primary" : "text-ink-soft"}`}>
            <Icon name={n.icon} className="h-5 w-5" />
            <span className="max-w-full truncate px-0.5">{t(`nav.${n.key}`).split(" ")[0]}</span>
          </button>
        ))}
      </nav>
    </div>
  );
}

function SideLink({ page, setPage, id, icon, label }) {
  const on = page === id;
  return (
    <button onClick={() => setPage(id)} aria-current={on ? "page" : undefined}
            className={`relative flex w-full items-center gap-3 rounded-md px-3 py-2 text-sm transition ${
              on ? "bg-side-active font-semibold text-side-ink" : "text-side-soft hover:bg-side-hover hover:text-side-ink"}`}>
      {on && <span aria-hidden className="absolute inset-y-1.5 left-0 w-[3px] rounded-full bg-side-mark" />}
      <Icon name={icon} className="h-[18px] w-[18px]" />{label}
    </button>
  );
}

/* the wordmark: a rupee sign set in a square, like the seal on a statement */
export function Brand({ inverse = false, sub, size = "md", compact = false }) {
  const box = size === "lg" ? "h-10 w-10 text-xl" : "h-8 w-8 text-base";
  return (
    <span className="flex items-center gap-2.5" aria-label="TaxSync AI">
      <span className={`grid ${box} shrink-0 place-items-center rounded-md font-semibold ${inverse ? "bg-side-ink text-side" : "bg-primary text-primary-ink"}`}>₹</span>
      {/* compact (phone header): the name only where there is room next to the six header buttons */}
      <span className={`leading-tight ${compact ? "hidden min-[460px]:block" : ""}`}>
        <span className={`block whitespace-nowrap font-semibold ${size === "lg" ? "text-xl" : "text-[15px]"}`}>TaxSync AI</span>
        {sub && <span className={`block text-xs ${inverse ? "text-side-soft" : "text-ink-soft"}`}>{sub}</span>}
      </span>
    </span>
  );
}
