import { useState } from "react";
import { api, API_ORIGIN } from "../api";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { GATEWAY_LOOK } from "./paylinks";
import { Badge, ErrorBox, Field, Icon, Spinner, useAction, useToast } from "./ui";

type Gateway = { provider: "payme" | "click" | "uzum"; enabled: boolean; config: Record<string, string | boolean | null>; secrets_set: Record<string, boolean> };

/** What each system asks for: plain fields, then secret keys (never shown back). */
const FIELDS: Record<string, { config: string[]; secrets: string[]; hooks: string[] }> = {
  payme: { config: ["merchant_id", "account_field"], secrets: ["key"], hooks: ["/api/v1/paylinks/payme"] },
  click: { config: ["service_id", "merchant_id", "merchant_user_id"], secrets: ["secret_key"],
    hooks: ["/api/v1/paylinks/click/prepare", "/api/v1/paylinks/click/complete"] },
  uzum: { config: ["terminal_id", "base_url"], secrets: ["api_key"], hooks: [] },
};

function GatewayCard({ g, onSaved }: { g: Gateway; onSaved: () => void }) {
  const { t } = useI18n();
  const toast = useToast();
  const look = GATEWAY_LOOK[g.provider];
  const spec = FIELDS[g.provider];
  const [cfg, setCfg] = useState<Record<string, string>>(() =>
    Object.fromEntries(spec.config.map((k) => [k, String(g.config[k] ?? "")])));
  const [test, setTest] = useState(Boolean(g.config.test));
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const { busy, run } = useAction();

  const save = async (enabled: boolean) => {
    const body = {
      enabled,
      config: { ...cfg, ...(g.provider === "payme" ? { test } : {}) },
      secrets: Object.fromEntries(Object.entries(secrets).filter(([, v]) => v.trim())),
    };
    if (await run(() => api.put(`/paylinks/gateways/${g.provider}`, body), enabled ? t("gw.on") : t("common.saved"))) {
      setSecrets({});
      onSaved();
    }
  };
  const copy = async (text: string) => {
    try { await navigator.clipboard.writeText(text); toast(t("pl.copied")); } catch { window.prompt("", text); }
  };

  return (
    <div className="card card-pad gw-card" style={{ ["--gw" as string]: look.color, ["--gw-ink" as string]: look.ink }}>
      <div className="gw-head">
        <span className="pl-logo">{look.name}</span>
        <div className="grow"><small className="muted">{t(`gw.sub.${g.provider}`)}</small></div>
        {g.enabled ? <Badge tone="success">{t("gw.enabled")}</Badge> : <Badge tone="muted">{t("gw.disabled")}</Badge>}
      </div>
      <div className="form-grid">
        {spec.config.map((k) => (
          <Field key={k} label={t(`gw.f.${k}`)} hint={t(`gw.h.${k}`) === `gw.h.${k}` ? undefined : t(`gw.h.${k}`)}>
            <input className="input" value={cfg[k]} onChange={(e) => setCfg({ ...cfg, [k]: e.target.value })} autoComplete="off" />
          </Field>
        ))}
        {spec.secrets.map((k) => (
          <Field key={k} label={t(`gw.f.${k}`)} hint={g.secrets_set[k] ? t("gw.keySaved") : t("gw.keyEmpty")}>
            <input className="input" type="password" value={secrets[k] ?? ""} autoComplete="new-password"
              placeholder={g.secrets_set[k] ? "••••••••" : ""} onChange={(e) => setSecrets({ ...secrets, [k]: e.target.value })} />
          </Field>
        ))}
        {g.provider === "payme" && (
          <label className="check full"><input type="checkbox" checked={test} onChange={(e) => setTest(e.target.checked)} /> {t("gw.test")}</label>
        )}
      </div>
      {spec.hooks.length > 0 && (
        <div className="gw-hooks">
          <b>{t("gw.hooks")}</b>
          <small className="muted">{t(`gw.hooksHint.${g.provider}`)}</small>
          {spec.hooks.map((h) => {
            const url = `${API_ORIGIN || window.location.origin}${h}`;
            return (
              <button key={h} type="button" className="gw-hook" onClick={() => copy(url)} title={t("pl.copy")}>
                <code>{url}</code><Icon name="copy" size={13} />
              </button>
            );
          })}
        </div>
      )}
      {g.provider === "uzum" && <div className="pay-hint soft"><Icon name="info" size={14} /> {t("gw.uzumManual")}</div>}
      <div className="gw-foot">
        {g.enabled
          ? <button className="btn" disabled={busy} onClick={() => save(false)}>{t("gw.turnOff")}</button>
          : null}
        <button className="btn primary" disabled={busy} onClick={() => save(true)}>
          <Icon name="check" size={14} /> {g.enabled ? t("common.save") : t("gw.saveOn")}
        </button>
      </div>
    </div>
  );
}

/** Settings > Payment systems: merchant ids and keys of Payme, Click and Uzum Bank. */
export function GatewaysTab() {
  const { t } = useI18n();
  const list = useApi<Gateway[]>("/paylinks/gateways");
  if (list.error) return <ErrorBox error={list.error} />;
  if (!list.data) return <Spinner />;
  return (
    <div className="stack">
      <div className="st-head">
        <span className="st-head-ico"><Icon name="card" size={20} /></span>
        <div className="grow"><h2>{t("set.tab.gateways")}</h2><p>{t("gw.intro")}</p></div>
      </div>
      <div className="gw-grid">
        {list.data.map((g) => <GatewayCard key={g.provider} g={g} onSaved={list.reload} />)}
      </div>
    </div>
  );
}
