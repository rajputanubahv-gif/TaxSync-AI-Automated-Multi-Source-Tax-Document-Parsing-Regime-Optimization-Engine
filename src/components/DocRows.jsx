import { useT } from "../i18n.jsx";
import { Button, DOC_ICON, Icon, Ring, Sheet } from "./ui.jsx";

/* uploaded documents as rows of one sheet: type, file, what needs checking, how sure the classifier is */
export default function DocRows({ docs, onRemove, onOpen }) {
  const { t } = useT();
  return (
    <Sheet className="divide-y divide-rule">
      {docs.map((d) => {
        const r = d.record || d.r || {};
        const flags = r.review?.flags?.length || 0;
        const unsure = r.doc_type_detail?.uncertain;
        const status = unsure ? [t("status.unsure"), "text-danger"] : flags ? [t("status.toCheck", { n: flags }), "text-suggest"] : [t("status.ok"), "text-verified"];
        return (
          <div key={d.id} className="flex items-center gap-4 px-5 py-3.5">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-md bg-primary-soft text-primary"><Icon name={DOC_ICON[d.doc_type]} className="h-[18px] w-[18px]" /></span>
            <div className="min-w-0 flex-1">
              {onOpen
                ? <button onClick={() => onOpen(d.id)} className="font-semibold hover:text-primary hover:underline">{t(`dt.${d.doc_type}`)}</button>
                : <p className="font-semibold">{t(`dt.${d.doc_type}`)}</p>}
              <p className="truncate text-sm text-ink-soft" title={d.filename}>{d.filename} <span className="text-rule-strong">/</span> {t("doc.pages", { n: d.pages })}</p>
            </div>
            <span className={`hidden text-sm font-medium sm:block ${status[1]}`}>{status[0]}</span>
            <Ring value={d.doc_type_confidence || 0} size={36} />
            {onRemove && (
              <Button kind="danger" className="px-2 py-2" onClick={() => onRemove(d.id)} aria-label={`${t("doc.remove")} ${d.filename}`} title={t("doc.remove")}>
                <Icon name="trash" className="h-4 w-4" />
              </Button>
            )}
          </div>
        );
      })}
    </Sheet>
  );
}
