import { useState } from "react";
import { confirmDialog } from "./dialogs";
import { api, API_ORIGIN } from "../api";
import { useAuth } from "../auth";
import { fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { Badge, Icon, Spinner, useAction, useToast } from "./ui";

export type Channel = {
  provider: "amocrm" | "meta" | "onlinepbx" | "whatsapp" | "webform" | "sms";
  enabled: boolean;
  config: Record<string, string | number | boolean | Record<string, string> | null>;
  secrets_set: Record<string, boolean>;
  webhook_path: string | null;
  verify_token: string | null;
  events_count: number;
  last_event_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
};

type Fields = { config: string[]; secrets: string[]; toggles: string[]; required: string[] };
type SmsProvider = "eskiz" | "osonsms";

const FIELDS: Record<Exclude<Channel["provider"], "sms">, Fields> = {
  meta: { config: ["page_id", "ig_user_id"], secrets: ["app_secret", "page_token"], toggles: ["dm", "comments", "lead_ads"], required: ["page_id"] },
  amocrm: { config: ["domain"], secrets: ["access_token"], toggles: [], required: ["domain"] },
  onlinepbx: { config: ["domain"], secrets: ["api_key"], toggles: ["create_leads", "missed_tasks"], required: ["domain"] },
  whatsapp: { config: ["phone_number_id"], secrets: ["access_token", "app_secret"], toggles: [], required: ["phone_number_id"] },
  webform: { config: ["redirect_url"], secrets: [], toggles: [], required: [] },
};
// SMS: what to fill in depends on the provider (Eskiz.uz for Uzbekistan, OsonSMS for Tajikistan)
const SMS_FIELDS: Record<SmsProvider, Fields> = {
  eskiz: { config: ["email", "sender"], secrets: ["password"], toggles: [], required: ["email"] },
  osonsms: { config: ["login", "sender"], secrets: ["api_token"], toggles: [], required: ["login", "sender"] },
};
// every text setting a card may hold (the SMS card keeps both providers' fields while switching)
const TEXT_CONFIG: Record<Channel["provider"], string[]> = {
  meta: ["page_id", "ig_user_id"], amocrm: ["domain"], onlinepbx: ["domain"], whatsapp: ["phone_number_id"],
  webform: ["redirect_url"], sms: ["provider", "email", "login", "sender"],
};
const fieldsFor = (p: Channel["provider"], smsProvider?: string): Fields =>
  p === "sms" ? SMS_FIELDS[smsProvider === "osonsms" ? "osonsms" : "eskiz"] : FIELDS[p];
const ICON: Record<Channel["provider"], string> = {
  meta: "instagram", amocrm: "funnel", onlinepbx: "phone", whatsapp: "chat", webform: "globe", sms: "send",
};
const TOGGLE_ICON: Record<string, string> = { dm: "send", comments: "chat", lead_ads: "list", create_leads: "plus", missed_tasks: "repeat" };

function Copy({ value, label }: { value: string; label: string }) {
  const { t } = useI18n();
  const toast = useToast();
  return (
    <div className="copy-field">
      <small>{label}</small>
      <div>
        <code>{value}</code>
        <button type="button" className="icon-x" title={t("common.copy")} onClick={async () => {
          await navigator.clipboard?.writeText(value);
          toast(t("common.copied"));
        }}><Icon name="copy" size={14} /></button>
      </div>
    </div>
  );
}

/** A ready lead form for any website: name, phone, comment; posts straight to Cora. */
const formSnippet = (url: string) => `<form action="${url}" method="POST">
  <input name="name" placeholder="Ismingiz" required>
  <input name="phone" type="tel" placeholder="+998 90 123 45 67" required>
  <textarea name="message" placeholder="Izoh"></textarea>
  <input name="_gotcha" style="display:none" tabindex="-1" autocomplete="off">
  <button type="submit">Yuborish</button>
</form>`;

/** One outside lead source: keys (write-only), switches, webhook address, health and a connection test. */
function ChannelCard({ ch, onChange }: { ch: Channel; onChange: (c: Channel) => void }) {
  const { t } = useI18n();
  const { users } = useAuth();
  const { busy, run } = useAction();
  const [cfg, setCfg] = useState<Record<string, string>>(() =>
    Object.fromEntries([...TEXT_CONFIG[ch.provider], "responsible_id"].map((k) => [k, ch.config[k] == null ? "" : String(ch.config[k])])));
  const f = fieldsFor(ch.provider, cfg.provider);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [exts, setExts] = useState<Record<string, string>>(() => ({ ...((ch.config.extensions as Record<string, string>) ?? {}) }));
  const [test, setTest] = useState<{ ok: boolean; error?: string; [k: string]: unknown } | null>(null);
  const [missing, setMissing] = useState<string[]>([]);
  const toast = useToast();
  const url = ch.webhook_path ? `${API_ORIGIN || window.location.origin}${ch.webhook_path}` : null;
  const p = ch.provider;
  // the same config key can mean different things per provider (amoCRM vs OnlinePBX domain)
  const fkey = (k: string) => (p === "onlinepbx" && k === "domain" ? "pbx_domain" : k);

  const save = async (extra: Record<string, unknown> = {}) => {
    const body = {
      config: {
        ...cfg, responsible_id: cfg.responsible_id ? Number(cfg.responsible_id) : null,
        ...(p === "sms" ? { provider: cfg.provider || "eskiz" } : {}),
        ...(p === "onlinepbx" ? { extensions: Object.fromEntries(Object.entries(exts).filter(([, v]) => v.trim())) } : {}),
      },
      secrets: Object.fromEntries(f.secrets.map((k) => [k, keys[k] ?? ""])),
      ...extra,
    };
    const r = await run(() => api.put<Channel>(`/integrations/channels/${p}`, body), t("common.saved"));
    if (r) { setKeys({}); onChange(r); }
  };
  const toggle = async (name: string, value: boolean) => {
    const r = await run(() => api.put<Channel>(`/integrations/channels/${p}`, { config: { [name]: value } }), t("common.saved"));
    if (r) onChange(r);
  };
  const rotate = async () => {
    if (!(await confirmDialog(t("ch.rotate.confirm"), { danger: true }))) return;
    const r = await run(() => api.post<Channel>(`/integrations/channels/${p}/rotate`), t("ch.rotated"));
    if (r) onChange(r);
  };
  const check = async () => {
    const r = await run(() => api.post<{ ok: boolean; error?: string }>(`/integrations/channels/${p}/test`));
    if (r) setTest(r);
  };
  const ready = f.secrets.every((k) => ch.secrets_set[k]);
  // what switching on still lacks, counting what is typed in the form but not saved yet
  const lacking = () => [
    ...f.secrets.filter((k) => !ch.secrets_set[k] && !(keys[k] ?? "").trim()),
    ...f.required.filter((k) => !(cfg[k] ?? "").trim()),
  ];
  const switchOn = async (on: boolean) => {
    if (!on) { setMissing([]); return save({ enabled: false }); }
    const need = lacking();
    if (need.length) {
      setMissing(need);
      toast(t("ch.fillFirst", { fields: need.map((k) => t(`ch.f.${fkey(k)}`)).join(", ") }), true);
      document.getElementById(`ch-${p}-${need[0]}`)?.focus();
      return;
    }
    setMissing([]);
    await save({ enabled: true });
  };
  const typedAll = lacking().length === 0;

  return (
    <div className={`card channel-card ch-${p}${ch.enabled ? " on" : ""}`}>
      <div className="ch-head">
        <div className={`integration-icon ch-ico-${p}`}><Icon name={ICON[p]} size={22} /></div>
        <div className="grow">
          <h2>{t(`ch.${p}.title`)} {p === "amocrm" && <span className="ch-optional">{t("ch.optional")}</span>}</h2>
          <div className="muted small">{t(`ch.${p}.sub`)}</div>
        </div>
        <label className="switch" title={ch.enabled ? t("ch.on") : t("ch.off")}>
          <input type="checkbox" checked={ch.enabled} disabled={busy}
            onChange={(e) => switchOn(e.target.checked)} />
          <span />
        </label>
      </div>

      {!ready && <div className="ch-hint"><Icon name="key" size={14} /> {t("ch.needKeys")}</div>}
      <div className="ch-stats">
        <div><small>{t("ch.status")}</small>{ch.enabled ? <Badge tone="success">{t("ch.on")}</Badge> : <Badge tone={ready ? "warning" : "muted"}>{ready ? t("ch.off") : t("ch.notSet")}</Badge>}</div>
        <div><small>{t("bot.received")}</small><b>{ch.events_count}</b></div>
        <div><small>{t("bot.last")}</small><b>{fmtDateTime(ch.last_event_at)}</b></div>
      </div>
      {ch.last_error && (
        <div className="ch-error"><Icon name="alert" size={14} /> <span>{ch.last_error}</span> <small>{fmtDateTime(ch.last_error_at)}</small></div>
      )}

      {p === "sms" && (
        <div className="ch-seg" role="radiogroup" aria-label={t("ch.f.provider")}>
          {(["eskiz", "osonsms"] as const).map((v) => (
            <button key={v} type="button" role="radio" aria-checked={(cfg.provider || "eskiz") === v}
              className={(cfg.provider || "eskiz") === v ? "on" : ""}
              onClick={() => { setCfg((s) => ({ ...s, provider: v })); setMissing([]); setTest(null); }}>
              <b>{t(`ch.sms.${v}`)}</b><small>{t(`ch.sms.${v}.hint`)}</small>
            </button>
          ))}
        </div>
      )}

      <div className="ch-form">
        {f.config.map((k) => (
          <label key={k} className="field">
            <span className="field-label">{t(`ch.f.${fkey(k)}`)}</span>
            <input id={`ch-${p}-${k}`} className={`input${missing.includes(k) ? " invalid" : ""}`} value={cfg[k] ?? ""} placeholder={t(`ch.f.${fkey(k)}.ph`)}
              onChange={(e) => { setCfg((s) => ({ ...s, [k]: e.target.value })); setMissing((m) => m.filter((x) => x !== k)); }} />
          </label>
        ))}
        {f.secrets.map((k) => (
          <label key={k} className="field">
            <span className="field-label"><Icon name="key" size={12} /> {t(`ch.f.${k}`)}
              {ch.secrets_set[k] && <em className="ch-saved"><Icon name="check" size={11} /> {t("ch.keySaved")}</em>}</span>
            <input id={`ch-${p}-${k}`} className={`input${missing.includes(k) ? " invalid" : ""}`} type="password" autoComplete="new-password" value={keys[k] ?? ""}
              placeholder={ch.secrets_set[k] ? "••••••••••••  " + t("ch.keepKey") : t("ch.enterKey")}
              onChange={(e) => { setKeys((s) => ({ ...s, [k]: e.target.value })); setMissing((m) => m.filter((x) => x !== k)); }} />
          </label>
        ))}
        {p !== "sms" && <label className="field">
          <span className="field-label">{t("bot.leadsTo")}</span>
          <select className="input" value={cfg.responsible_id ?? ""} onChange={(e) => setCfg((s) => ({ ...s, responsible_id: e.target.value }))}>
            <option value="">{t("bot.autoResponsible")}</option>
            {users.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </label>}
      </div>

      {p === "onlinepbx" && (
        <div className="ch-exts">
          <div className="field-label"><Icon name="phone" size={12} /> {t("ch.exts")}</div>
          <p className="muted small">{t("ch.exts.hint")}</p>
          <div className="ch-exts-grid">
            {users.filter((u) => u.is_active).map((u) => (
              <label key={u.id} className="ch-ext-row">
                <span>{u.full_name}</span>
                <input className="input" inputMode="numeric" maxLength={8} placeholder="101" value={exts[String(u.id)] ?? ""}
                  onChange={(e) => setExts((s) => ({ ...s, [String(u.id)]: e.target.value.replace(/\D/g, "") }))} />
              </label>
            ))}
          </div>
        </div>
      )}

      {f.toggles.length > 0 && (
        <div className="ch-toggles">
          {f.toggles.map((k) => (
            <label key={k} className={`ch-toggle${ch.config[k] !== false ? " on" : ""}`}>
              <input type="checkbox" checked={ch.config[k] !== false} disabled={busy} onChange={(e) => toggle(k, e.target.checked)} />
              <Icon name={TOGGLE_ICON[k] ?? "check"} size={15} />
              <span><b>{t(`ch.t.${k}`)}</b><small>{t(`ch.t.${k}.hint`)}</small></span>
            </label>
          ))}
        </div>
      )}

      <div className="ch-actions">
        {!ch.enabled && typedAll ? (
          <button className="btn primary" disabled={busy} onClick={() => switchOn(true)}><Icon name="check" size={14} /> {t("ch.saveOn")}</button>
        ) : (
          <button className="btn primary" disabled={busy} onClick={() => save()}>{t("common.save")}</button>
        )}
        {!ch.enabled && typedAll && <button className="btn" disabled={busy} onClick={() => save()}>{t("ch.saveOnly")}</button>}
        <button className="btn" disabled={busy || !ready} onClick={check}><Icon name="spark" size={14} /> {t("ch.test")}</button>
        {test && (test.ok
          ? <span className="ch-test ok"><Icon name="check" size={14} /> {t("ch.test.ok")} {String(test.account ?? test.page ?? "")}{test.instagram ? ` · @${String(test.instagram)}` : ""}{test.balance != null ? ` · ${t("ch.balance")}: ${String(test.balance)}` : ""}</span>
          : <span className="ch-test bad"><Icon name="alert" size={14} /> {test.error}</span>)}
      </div>

      <details className="ch-setup">
        <summary><Icon name="info" size={14} /> {t("ch.setup")}</summary>
        {url && <Copy value={url} label={t(p === "webform" ? "ch.formUrl" : "ch.webhookUrl")} />}
        {p === "webform" && url && <Copy value={formSnippet(url)} label={t("ch.formSnippet")} />}
        {ch.verify_token && <Copy value={ch.verify_token} label={t("ch.verifyToken")} />}
        <ol className="steps">
          {[1, 2, 3, 4].map((n) => <li key={n}>{t(`ch.${p}.step${n}`)}</li>)}
        </ol>
        {url && <button className="btn ghost sm" disabled={busy} onClick={rotate}><Icon name="repeat" size={13} /> {t("ch.rotate")}</button>}
      </details>
    </div>
  );
}

/** Instagram, amoCRM and OnlinePBX call us from the internet: a Hub opened on localhost or a home network can't be reached. */
export const isPrivateHost = (h = window.location.hostname) =>
  h === "localhost" || h.endsWith(".local") || /^(127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|\[?::1)/.test(h);

export function ChannelCards() {
  const { t } = useI18n();
  const list = useApi<Channel[]>("/integrations/channels");
  const [over, setOver] = useState<Record<string, Channel>>({});
  if (!list.data) return list.loading ? <Spinner /> : null;
  const order: Channel["provider"][] = ["meta", "whatsapp", "webform", "onlinepbx", "sms", "amocrm"];
  return (
    <>
      {isPrivateHost() && (
        <div className="ch-public-warn">
          <Icon name="alert" size={18} />
          <div>
            <b>{t("ch.local.title")}</b>
            <p>{t("ch.local.text", { host: window.location.host })}</p>
          </div>
        </div>
      )}
      {order.map((p) => {
        const ch = over[p] ?? list.data!.find((c) => c.provider === p);
        return ch ? <ChannelCard key={p} ch={ch} onChange={(c) => setOver((s) => ({ ...s, [p]: c }))} /> : null;
      })}
    </>
  );
}
