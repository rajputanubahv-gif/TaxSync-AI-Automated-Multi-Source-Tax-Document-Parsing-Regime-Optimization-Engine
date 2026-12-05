import { useEffect, useRef, useState } from "react";
import { api } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { Icon, Skeleton } from "./ui.jsx";

// colour by what kind of value the model found
export const KIND = {
  id: { color: "var(--auto)", fields: ["PAN", "TAN", "DEDUCTOR_PAN", "EMPLOYEE_PAN", "CERT_NO", "ACCOUNT_NO", "BSR_CODE", "CHALLAN_SERIAL"] },
  money: { color: "var(--verified)", fields: ["AMOUNT_PAID", "TDS_DEDUCTED", "TDS_DEPOSITED", "TOTAL_TAX", "DEBIT", "CREDIT", "BALANCE", "OPENING_BALANCE"] },
  date: { color: "var(--suggest)", fields: ["PERIOD_FROM", "PERIOD_TO", "STMT_FROM", "STMT_TO", "TXN_DATE", "BOOKING_DATE", "DEPOSIT_DATE", "ASSESSMENT_YEAR", "FINANCIAL_YEAR", "SECTION"] },
  name: { color: "var(--primary)", fields: [] },
};
export const colorOf = (f) => (Object.values(KIND).find((k) => k.fields.includes(f)) || KIND.name).color;

export default function DocViewer({ kase, doc, focus, onFocus }) {
  const { t } = useT();
  const rec = doc.record || {};
  const [page, setPage] = useState(0);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [zoom, setZoom] = useState(false);
  const size = rec.page_sizes?.[page];
  const spans = (rec.spans || []).filter((s) => s.page === page);
  const box = useRef(null);
  const focused = focus && spans.some((s) => s.field === focus);

  // when a field row is pointed at, bring its box into view inside the viewer (not the whole page)
  useEffect(() => {
    const c = box.current, el = c?.querySelector(".ai-box.on");
    if (!el) return;
    const r = el.getBoundingClientRect(), v = c.getBoundingClientRect();
    if (r.top < v.top || r.bottom > v.bottom) c.scrollBy({ top: r.top - v.top - v.height / 3, behavior: "smooth" });
    if (r.left < v.left || r.right > v.right) c.scrollBy({ left: r.left - v.left - v.width / 4, behavior: "smooth" });
  }, [focus, page, loaded]);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {doc.pages > 1 && Array.from({ length: doc.pages }, (_, i) => (
          <button key={i} onClick={() => { setPage(i); setLoaded(false); setFailed(false); }}
                  className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${i === page ? "bg-primary text-primary-ink" : "bg-sheet-2 text-ink-soft"}`}>
            {i + 1}
          </button>
        ))}
        <span className="text-xs text-ink-soft">{spans.length ? t("rv.hint") : ""}</span>
        <button onClick={() => setZoom((z) => !z)} className="ml-auto inline-flex items-center gap-1 rounded-lg bg-sheet-2 px-2.5 py-1 text-xs font-semibold text-ink-soft">
          <Icon name={zoom ? "search" : "eye"} className="h-3.5 w-3.5" />{zoom ? "100%" : "160%"}
        </button>
      </div>
      <div ref={box} className={`max-h-[78vh] overflow-auto rounded-xl border border-rule bg-sheet-2 ${focused ? "has-focus" : ""}`}>
        {failed ? (
          <p className="p-6 text-sm text-ink-soft">{t("rv.noViewer")}</p>
        ) : (
          <div className="relative" style={{ width: zoom ? "160%" : "100%" }}>
            {!loaded && <Skeleton className="aspect-[1/1.41] w-full rounded-none" />}
            <img src={api.pageUrl(kase.id, doc.id, page)} alt={`${doc.filename}, page ${page + 1}`}
                 onLoad={() => setLoaded(true)} onError={() => setFailed(true)}
                 className={`block w-full select-none ${loaded ? "" : "absolute inset-0 opacity-0"}`} draggable={false} />
            {loaded && size && spans.map((s, i) => {
              const [x0, y0, x1, y1] = s.box, [W, H] = size;
              return (
                <button key={i} type="button" title={`${t(`fld.${s.field}`) === `fld.${s.field}` ? s.field : t(`fld.${s.field}`)}: ${s.text}`}
                        onMouseEnter={() => onFocus?.(s.field)} onMouseLeave={() => onFocus?.(null)} onFocus={() => onFocus?.(s.field)}
                        onClick={() => document.getElementById(`f-${s.field}`)?.focus()}
                        className={`ai-box ${focus === s.field ? "on" : ""}`}
                        style={{ "--c": colorOf(s.field), left: `${(x0 / W) * 100}%`, top: `${(y0 / H) * 100}%`,
                                 width: `${((x1 - x0) / W) * 100}%`, height: `${((y1 - y0) / H) * 100}%` }} />
              );
            })}
          </div>
        )}
      </div>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-soft">
        {Object.keys(KIND).map((k) => (
          <span key={k} className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: KIND[k].color }} />{t(`vw.${k}`)}
          </span>
        ))}
      </div>
    </div>
  );
}
