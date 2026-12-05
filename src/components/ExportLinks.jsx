import { api } from "../api/client.js";
import { useT } from "../i18n.jsx";
import { Icon } from "./ui.jsx";

/* "Export values: Excel · CSV" - everything read from the documents + the tax comparison */
export default function ExportLinks({ id, className = "" }) {
  const { t } = useT();
  const link = "inline-flex items-center gap-1 font-medium text-primary underline-offset-2 hover:underline";
  return (
    <span className={`inline-flex flex-wrap items-center gap-x-2 text-sm ${className}`} title={t("ex.hint")}>
      <Icon name="table" className="h-4 w-4 text-ink-soft" />
      <span className="text-ink-soft">{t("ex.label")}:</span>
      <a className={link} href={api.exportUrl(id, "xlsx")} download>{t("ex.xlsx")}</a>
      <span aria-hidden className="text-rule-strong">·</span>
      <a className={link} href={api.exportUrl(id, "csv")} download>{t("ex.csv")}</a>
    </span>
  );
}
