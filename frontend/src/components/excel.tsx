import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { useToast } from "./ui";

/** Download a styled Excel workbook. Shown only to admins (the superadmin or an explicit export.data grant). */
export function ExcelButton({ entity, compact }: { entity: string; compact?: boolean }) {
  const { can } = useAuth();
  const { t } = useI18n();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  if (!can("export.data")) return null;
  const go = async () => {
    setBusy(true);
    try {
      await api.download(`/export/${entity}.xlsx`, `cora-${entity}-${new Date().toISOString().slice(0, 10)}.xlsx`);
      toast(t("excel.done"));
    } catch (e) {
      toast(e instanceof Error ? e.message : t("err.generic"), true);
    } finally {
      setBusy(false);
    }
  };
  const label = entity === "all" ? t("excel.all") : t("excel.one");
  return (
    <button className={`btn excel-btn${compact ? " compact" : ""}`} onClick={go} disabled={busy} title={label}>
      <span className="xl-ico" aria-hidden>X</span>
      {!compact && <span>{busy ? t("excel.busy") : label}</span>}
    </button>
  );
}
