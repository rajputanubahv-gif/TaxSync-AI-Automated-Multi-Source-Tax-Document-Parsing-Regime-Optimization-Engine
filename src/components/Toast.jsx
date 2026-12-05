import { createContext, useCallback, useContext, useState } from "react";
import { Icon } from "./ui.jsx";

const Ctx = createContext(() => {});

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const push = useCallback((tone, title, body) => {
    const id = Math.random().toString(36).slice(2);
    setItems((x) => [...x.slice(-3), { id, tone, title, body }]);
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), tone === "error" ? 7000 : 3800);
  }, []);
  const color = { good: "text-verified", error: "text-danger", info: "text-primary", warn: "text-suggest" };
  const icon = { good: "check", error: "alert", info: "spark", warn: "alert" };
  return (
    <Ctx.Provider value={push}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed bottom-20 right-4 z-50 flex w-[min(360px,calc(100vw-2rem))] flex-col gap-2 md:bottom-6">
        {items.map((i) => (
          <div key={i.id} className="toast-in pointer-events-auto flex gap-3 rounded-lg border border-rule bg-sheet p-3.5 shadow-pop">
            <span className={`mt-0.5 ${color[i.tone]}`}><Icon name={icon[i.tone]} className="h-5 w-5" /></span>
            <div className="min-w-0 text-sm">
              <p className="font-semibold">{i.title}</p>
              {i.body && <p className="mt-0.5 text-ink-soft">{i.body}</p>}
            </div>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

export const useToast = () => useContext(Ctx);
