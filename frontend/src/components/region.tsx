import { useState } from "react";
import { useAuth } from "../auth";
import { countryName } from "../countries";
import { useI18n } from "../i18n";
import { findRegion, REGION_COUNTRIES } from "../regions";
import { regionLabel } from "../format";
import { Field } from "./ui";

/** Regions in settings that are not in the catalog (typed by hand): shown under "Other". */
function useExtraRegions(): string[] {
  const { settings } = useAuth();
  return (settings?.regions ?? []).filter((r) => !findRegion(r));
}

/** <option>s for a filter: every country as a group, its regions inside. */
export function RegionOptions() {
  const { t, lang } = useI18n();
  const extra = useExtraRegions();
  return (
    <>
      {REGION_COUNTRIES.map((c) => (
        <optgroup key={c.iso} label={countryName(c.iso, lang)}>
          {c.regions.map((r) => <option key={r[0]} value={r[0]}>{regionLabel(r[0])}</option>)}
        </optgroup>
      ))}
      {extra.length > 0 && (
        <optgroup label={t("region.other")}>
          {extra.map((r) => <option key={r} value={r}>{r}</option>)}
        </optgroup>
      )}
    </>
  );
}

/** Two fields for a form: the country, then its regions. The value is the region's stored name. */
export function RegionFields({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t, lang } = useI18n();
  const extra = useExtraRegions();
  const found = findRegion(value);
  const [iso, setIso] = useState<string>(found?.iso ?? (value && !found ? "OTHER" : "TJ"));
  const country = REGION_COUNTRIES.find((c) => c.iso === iso);
  const stored = found ? found.row[0] : value;
  return (
    <>
      <Field label={t("region.country")}>
        <select className="input" value={iso} onChange={(e) => { setIso(e.target.value); onChange(""); }}>
          {REGION_COUNTRIES.map((c) => <option key={c.iso} value={c.iso}>{countryName(c.iso, lang)}</option>)}
          {extra.length > 0 && <option value="OTHER">{t("region.other")}</option>}
        </select>
      </Field>
      <Field label={t("f.region")}>
        <select className="input" value={stored} onChange={(e) => onChange(e.target.value)}>
          <option value="">—</option>
          {(country ? country.regions.map((r) => r[0]) : extra).map((r) => <option key={r} value={r}>{regionLabel(r)}</option>)}
          {stored && !found && !extra.includes(stored) && <option value={stored}>{stored}</option>}
        </select>
      </Field>
    </>
  );
}
