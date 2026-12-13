import { useEffect, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { confirmDialog } from "../components/dialogs";
import { GatewaysTab } from "../components/gateways";
import { MoneyInput } from "../components/money";
import { api, API_ORIGIN } from "../api";
import { useAuth } from "../auth";
import { Badge, ConfirmDelete, Icon, Spinner, useAction, useToast } from "../components/ui";
import { CURRENCIES, fmtDateTime, fmtMoney, pipelineLabel, plural, stageLabel, tariffLabel } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { ChannelCards } from "../components/channels";
import type { Pipeline, Tariff } from "../types";

/* ------------------------------------------------------------------ shared bits */

function SectionHead({ icon, title, hint, children }: { icon: string; title: string; hint?: string; children?: ReactNode }) {
  return (
    <div className="st-head">
      <span className="st-head-ico"><Icon name={icon} size={20} /></span>
      <div className="grow">
        <h2>{title}</h2>
        {hint && <p>{hint}</p>}
      </div>
      {children}
    </div>
  );
}

function Switch({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label?: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} className={`switch${on ? " on" : ""}`} onClick={() => onChange(!on)}>
      <span />
    </button>
  );
}

function Stepper({ value, onChange, min = 0, max = 999, suffix }: { value: number; onChange: (n: number) => void; min?: number; max?: number; suffix?: string }) {
  const set = (n: number) => onChange(Math.max(min, Math.min(max, Math.round(n) || 0)));
  return (
    <div className="stepper">
      <button type="button" onClick={() => set(value - 1)} disabled={value <= min} aria-label="−">−</button>
      <input inputMode="numeric" value={value} onChange={(e) => set(Number(e.target.value.replace(/\D/g, "")))} />
      {suffix && <span className="stepper-suffix">{suffix}</span>}
      <button type="button" onClick={() => set(value + 1)} disabled={value >= max} aria-label="+">+</button>
    </div>
  );
}

/* ------------------------------------------------------------------ plans */

function TariffCard({ r, currencies, dirty, busy, onEdit, onSave, onDelete }: {
  r: Tariff; currencies: string[]; dirty: boolean; busy: boolean;
  onEdit: (patch: Partial<Tariff>) => void; onSave: () => void; onDelete: () => void;
}) {
  const { t } = useI18n();
  const { settings } = useAuth();
  const total = r.months + (r.bonus_months ?? 0);
  return (
    <div className={`tf-card${r.is_active ? "" : " off"}${dirty ? " dirty" : ""}`}>
      <div className="tf-top">
        <div className="tf-months"><b>{r.months}</b><span>{t("common.monthsShort")}</span></div>
        <div className="tf-title">
          <input className="tf-name" value={r.name} onChange={(e) => onEdit({ name: e.target.value })} aria-label={t("common.name")} />
          <span className="tf-sub">{r.is_active ? t("team.active") : t("set.off")}</span>
        </div>
        <Switch on={r.is_active} onChange={(v) => onEdit({ is_active: v })} label={t("col.status")} />
      </div>
      {/* its own row: long bonus text and the staff count wrap instead of squeezing the title */}
      <div className="tf-meta">
        {(r.bonus_months ?? 0) > 0 && <span className="tf-bonus">🎁 +{r.bonus_months} {t("pay.bonus")} · {t("set.bonusTotal", { n: total })}</span>}
        <span className="tf-users"><Icon name="users" size={12} /> {t("st.forUsers", { n: settings?.users_included ?? 3 })}</span>
      </div>
      <div className="tf-steps">
        <label><small>{t("set.months")}</small><Stepper value={r.months} min={1} max={60} onChange={(n) => onEdit({ months: n })} /></label>
        <label title={t("set.bonusHint")}><small>{t("set.bonus")}</small><Stepper value={r.bonus_months ?? 0} max={60} onChange={(n) => onEdit({ bonus_months: n })} /></label>
      </div>
      <div className="tf-prices">
        {currencies.map((c) => (
          <div key={c} className="tf-price">
            <span className="tf-cur">{c}</span>
            <MoneyInput placeholder="—" value={r.prices?.[c] ?? ""} onChange={(v) => onEdit({ prices: { ...r.prices, [c]: v } })} />
            <small>{total > 1 && Number(r.prices?.[c]) > 0 ? `${fmtMoney(Number(r.prices[c]) / total, c)} / ${t("common.monthsShort")}` : ""}</small>
          </div>
        ))}
      </div>
      <div className="tf-foot">
        <button className="icon-btn del" title={t("common.delete")} aria-label={t("common.delete")} onClick={onDelete}><Icon name="trash" size={16} /></button>
        <span className="grow">{dirty && <span className="tf-unsaved">● {t("st.unsaved")}</span>}</span>
        <button className={`btn sm${dirty ? " primary" : ""}`} disabled={busy || !dirty} onClick={onSave}><Icon name="check" size={14} /> {t("common.save")}</button>
      </div>
    </div>
  );
}

function TariffsTab() {
  const { t } = useI18n();
  const { settings } = useAuth();
  const currencies = settings?.currencies?.length ? settings.currencies : [...CURRENCIES];
  const tariffs = useApi<Tariff[]>("/tariffs", { include_inactive: true });
  const [rows, setRows] = useState<Tariff[]>([]);
  const [newT, setNewT] = useState<{ name: string; months: number; bonus: number; prices: Record<string, string> }>({ name: "", months: 1, bonus: 0, prices: {} });
  const [adding, setAdding] = useState(false);
  const { busy, run } = useAction();
  const toast = useToast();
  const [del, setDel] = useState<Tariff | null>(null);

  // Older tariffs only have `price` + `currency`; show that in its column.
  const withPrices = (x: Tariff): Tariff => {
    const prices = { ...(x.prices ?? {}) };
    if (!prices[x.currency] && Number(x.price) > 0) prices[x.currency] = String(Number(x.price));
    return { ...x, name: tariffLabel(x.name, x.months), prices };
  };
  // a seeded "3 мес." shown as "3 oy" is saved back unchanged unless someone renamed it
  const rawName = (x: Tariff) => {
    const raw = (tariffs.data ?? []).find((o) => o.id === x.id);
    return raw && x.name === tariffLabel(raw.name, raw.months) ? raw.name : x.name;
  };
  const original = useMemo(() => (tariffs.data ?? []).map(withPrices), [tariffs.data]);
  useEffect(() => setRows(original), [original]);
  const edit = (id: number, patch: Partial<Tariff>) => setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  const isDirty = (r: Tariff) => {
    const o = original.find((x) => x.id === r.id);
    const norm = (x: Tariff) => JSON.stringify([x.name, x.months, x.bonus_months ?? 0, x.is_active,
      Object.entries(x.prices ?? {}).filter(([, v]) => v !== "" && Number(v) > 0).map(([k, v]) => [k, Number(v)]).sort()]);
    return !o || norm(o) !== norm(r);
  };

  const body = (name: string, months: number, prices: Record<string, string>, bonus_months = 0) => {
    const clean = Object.fromEntries(Object.entries(prices).filter(([, v]) => v !== "" && Number(v) > 0));
    const base = currencies.find((c) => clean[c]) ?? currencies[0];
    return { name, months, bonus_months: Math.max(0, bonus_months || 0), prices: clean, price: clean[base] ?? "0", currency: base };
  };
  const save = async (x: Tariff) => {
    if (await run(() => api.patch(`/tariffs/${x.id}`, { ...body(rawName(x), x.months, x.prices, x.bonus_months), is_active: x.is_active }), t("common.saved"))) tariffs.reload();
  };
  const add = async () => {
    const ok = await run(() => api.post("/tariffs", { ...body(newT.name || plural(newT.months, "months.n"), newT.months, newT.prices, newT.bonus), position: rows.length }), t("common.added"));
    if (ok) { setNewT({ name: "", months: 1, bonus: 0, prices: {} }); setAdding(false); tariffs.reload(); }
  };
  const remove = async (x: Tariff) => {
    await api.del(`/tariffs/${x.id}`);
    toast(t("common.deleted"));
    tariffs.reload();
  };

  if (!tariffs.data) return <Spinner />;
  const active = rows.filter((r) => r.is_active).length;
  return (
    <div className="stack">
      <SectionHead icon="list" title={t("set.tariffs.title")} hint={t("set.tariffs.hint")}>
        <Badge tone="success">{t("st.activeOf", { n: active, total: rows.length })}</Badge>
      </SectionHead>
      <div className="tf-grid">
        {rows.map((r) => (
          <TariffCard key={r.id} r={r} currencies={currencies} dirty={isDirty(r)} busy={busy}
            onEdit={(patch) => edit(r.id, patch)} onSave={() => save(r)} onDelete={() => setDel(r)} />
        ))}
        {adding ? (
          <div className="tf-card new">
            <div className="tf-top">
              <div className="tf-months"><b>{newT.months}</b><span>{t("common.monthsShort")}</span></div>
              <div className="tf-title"><input className="tf-name" autoFocus placeholder={t("set.newTariff")} value={newT.name} onChange={(e) => setNewT({ ...newT, name: e.target.value })} /></div>
            </div>
            <div className="tf-steps">
              <label><small>{t("set.months")}</small><Stepper value={newT.months} min={1} max={60} onChange={(n) => setNewT({ ...newT, months: n })} /></label>
              <label><small>{t("set.bonus")}</small><Stepper value={newT.bonus} max={60} onChange={(n) => setNewT({ ...newT, bonus: n })} /></label>
            </div>
            <div className="tf-prices">
              {currencies.map((c) => (
                <div key={c} className="tf-price">
                  <span className="tf-cur">{c}</span>
                  <MoneyInput placeholder="—" value={newT.prices[c] ?? ""} onChange={(v) => setNewT({ ...newT, prices: { ...newT.prices, [c]: v } })} />
                  <small />
                </div>
              ))}
            </div>
            <div className="tf-foot">
              <button className="btn sm" onClick={() => setAdding(false)}>{t("common.cancel")}</button>
              <span className="grow" />
              <button className="btn sm primary" disabled={busy} onClick={add}><Icon name="plus" size={14} /> {t("common.add")}</button>
            </div>
          </div>
        ) : (
          <button className="tf-add" onClick={() => setAdding(true)}>
            <span><Icon name="plus" size={22} /></span>
            <b>{t("st.addPlan")}</b>
            <small>{t("st.addPlanHint")}</small>
          </button>
        )}
      </div>
      {del && <ConfirmDelete title={t("tariff.delete")} name={del.name} text={t("tariff.deleteText")}
        onConfirm={() => remove(del)} onClose={() => setDel(null)} />}
    </div>
  );
}

/* ------------------------------------------------------------------ general */

function ChipList({ items, onChange, placeholder }: { items: string[]; onChange: (v: string[]) => void; placeholder: string }) {
  const { t } = useI18n();
  const [draft, setDraft] = useState("");
  const add = () => {
    const parts = draft.split(/[\n,]/).map((s) => s.trim()).filter(Boolean).filter((s) => !items.includes(s));
    if (parts.length) onChange([...items, ...parts]);
    setDraft("");
  };
  const key = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
    if (e.key === "Backspace" && !draft && items.length) onChange(items.slice(0, -1));
  };
  return (
    <div className="chips-edit">
      {items.map((x) => (
        <span key={x} className="chip-x">{x}<button type="button" onClick={() => onChange(items.filter((y) => y !== x))} aria-label={t("common.delete")}>×</button></span>
      ))}
      <input value={draft} placeholder={placeholder} onChange={(e) => setDraft(e.target.value)} onKeyDown={key} onBlur={add} />
    </div>
  );
}

function GeneralTab() {
  const { settings, reloadSettings } = useAuth();
  const { t } = useI18n();
  const start = useMemo(() => ({
    trial: settings?.trial_days ?? 14, remind: settings?.payment_reminder_days ?? 3,
    regions: settings?.regions ?? [], products: settings?.products ?? [],
    included: settings?.users_included ?? 3,
    aprCustomers: settings?.approval_customers ?? true,
    perUser: Object.fromEntries(CURRENCIES.map((c) => [c, String(settings?.extra_user_prices?.[c] ?? "")])) as Record<string, string>,
  }), [settings]);
  const [f, setF] = useState(start);
  useEffect(() => setF(start), [start]);
  const dirty = JSON.stringify(f) !== JSON.stringify(start);
  const { busy, run } = useAction();

  const put = (key: string, value: unknown) => api.put(`/settings/${key}`, { value });
  const save = async () => {
    const ok = await run(async () => {
      await put("trial_days", f.trial);
      await put("payment_reminder_days", f.remind);
      await put("regions", f.regions);
      await put("products", f.products);
      await put("users_included", f.included);
      await put("approval_customers", f.aprCustomers);
      await put("extra_user_prices", Object.fromEntries(Object.entries(f.perUser).filter(([, v]) => v !== "")));
      return true;
    }, t("common.saved"));
    if (ok) reloadSettings();
  };

  return (
    <div className="stack">
      <SectionHead icon="gear" title={t("st.general")} hint={t("st.generalHint")} />
      <div className="st-cards">
        <div className="st-card">
          <div className="st-card-ico c1"><Icon name="clock" size={18} /></div>
          <b>{t("set.trialDays")}</b>
          <small>{t("set.trialDays.hint")}</small>
          <Stepper value={f.trial} max={365} suffix={t("st.days")} onChange={(n) => setF({ ...f, trial: n })} />
        </div>
        <div className="st-card">
          <div className="st-card-ico c2"><Icon name="bell" size={18} /></div>
          <b>{t("st.remind")}</b>
          <small>{t("st.remindHint")}</small>
          <Stepper value={f.remind} max={60} suffix={t("st.days")} onChange={(n) => setF({ ...f, remind: n })} />
        </div>
      </div>
      <div className="st-card wide apr-set">
        <div className="st-row"><div className="st-card-ico c2"><Icon name="shield" size={18} /></div>
          <div className="grow"><b>{t("st.apr")}</b><small>{t("st.aprHint")}</small></div></div>
        <ul className="apr-rules">
          <li><Icon name="check" size={14} /> {t("st.aprMoney")}</li>
          <li><Icon name="check" size={14} /> {t("st.aprSettings")}</li>
          <li><Icon name="key" size={14} /> {t("st.aprOwner")}</li>
        </ul>
        <div className="st-row">
          <div className="grow"><b className="small">{t("st.aprCustomers")}</b><small>{t("st.aprCustomersHint")}</small></div>
          <Switch on={f.aprCustomers} onChange={(v) => setF({ ...f, aprCustomers: v })} label={t("st.aprCustomers")} />
        </div>
      </div>
      <div className="st-card wide st-users">
        <div className="st-row"><div className="st-card-ico c1"><Icon name="users" size={18} /></div>
          <div className="grow"><b>{t("st.users")}</b><small>{t("st.usersHint")}</small></div></div>
        <div className="st-users-grid">
          <div>
            <div className="small muted">{t("st.usersIncluded")}</div>
            <Stepper value={f.included} min={1} max={500} suffix={t("st.usersSfx")} onChange={(n) => setF({ ...f, included: n })} />
          </div>
          {CURRENCIES.map((c) => (
            <label key={c} className="field">
              <span>{t("st.perUser", { cur: c })}</span>
              <MoneyInput value={f.perUser[c] ?? ""} placeholder={t("st.perUserAuto", { n: f.included })}
                onChange={(v) => setF({ ...f, perUser: { ...f.perUser, [c]: v } })} />
            </label>
          ))}
        </div>
        <div className="small muted">{t("st.usersExample", { n: f.included, n1: f.included + 1 })}</div>
      </div>
      <div className="st-cards">
        <div className="st-card wide">
          <div className="st-row"><div className="st-card-ico c3"><Icon name="pin" size={18} /></div>
            <div className="grow"><b>{t("st.regions")}</b><small>{t("st.chipsHint")}</small></div><Badge>{f.regions.length}</Badge></div>
          <ChipList items={f.regions} onChange={(v) => setF({ ...f, regions: v })} placeholder={t("st.addRegion")} />
        </div>
        <div className="st-card wide">
          <div className="st-row"><div className="st-card-ico c4"><Icon name="briefcase" size={18} /></div>
            <div className="grow"><b>{t("st.products")}</b><small>{t("st.chipsHint")}</small></div><Badge>{f.products.length}</Badge></div>
          <ChipList items={f.products} onChange={(v) => setF({ ...f, products: v })} placeholder={t("st.addProduct")} />
        </div>
      </div>
      <div className={`st-savebar${dirty ? " show" : ""}`}>
        <span><Icon name="info" size={15} /> {t("st.unsavedLong")}</span>
        <button className="btn" onClick={() => setF(start)} disabled={busy}>{t("st.reset")}</button>
        <button className="btn primary" onClick={save} disabled={busy || !dirty}><Icon name="check" size={14} /> {t("common.save")}</button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ pipelines */

const KIND_TONE: Record<string, string> = { open: "info", won: "success", lost: "danger" };

function PipelinesTab() {
  const { t } = useI18n();
  const pipelines = useApi<Pipeline[]>("/pipelines");
  const [newStage, setNewStage] = useState<Record<number, string>>({});
  const { busy, run } = useAction();

  if (!pipelines.data) return <Spinner />;
  return (
    <div className="stack">
      <SectionHead icon="funnel" title={t("st.pipelines")} hint={t("st.pipelinesHint")} />
      {pipelines.data.map((p) => (
        <div className="card card-pad pl-pipe" key={p.id}>
          <div className="st-row">
            <h3 className="grow">{pipelineLabel(p.name)}</h3>
            {p.is_default && <Badge tone="info">{t("set.default")}</Badge>}
            <Badge>{plural(p.stages.length, "st.stages")}</Badge>
          </div>
          <div className="pp-flow">
            {p.stages.map((s, i) => (
              <div key={s.id} className={`pp-stage k-${s.kind}`}>
                <span className="pp-num" style={{ background: s.color ?? "#94a3b8" }}>{i + 1}</span>
                <input className="pp-name" defaultValue={stageLabel(s.name)} key={`${s.id}:${s.name}`}
                  onBlur={async (e) => { if (e.target.value && e.target.value !== stageLabel(s.name) && (await run(() => api.patch(`/pipeline-stages/${s.id}`, { name: e.target.value }), t("common.saved")))) pipelines.reload(); }} />
                <select className={`pp-kind tone-${KIND_TONE[s.kind]}`} value={s.kind}
                  onChange={async (e) => { if (await run(() => api.patch(`/pipeline-stages/${s.id}`, { kind: e.target.value }), t("common.saved"))) pipelines.reload(); }}>
                  <option value="open">{t("stageKind.open")}</option>
                  <option value="won">{t("stageKind.won")}</option>
                  <option value="lost">{t("stageKind.lost")}</option>
                </select>
                <button className="icon-btn del" disabled={busy} title={t("common.delete")} aria-label={t("common.delete")}
                  onClick={async () => { if ((await confirmDialog(t("set.stageDeleteConfirm"), { danger: true })) && (await run(() => api.del(`/pipeline-stages/${s.id}`).then(() => true), t("common.deleted")))) pipelines.reload(); }}>
                  <Icon name="trash" size={15} />
                </button>
              </div>
            ))}
            <div className="pp-stage add">
              <span className="pp-num ghost"><Icon name="plus" size={13} /></span>
              <input className="pp-name" placeholder={t("set.newStage")} value={newStage[p.id] ?? ""}
                onChange={(e) => setNewStage({ ...newStage, [p.id]: e.target.value })}
                onKeyDown={async (e) => { if (e.key === "Enter" && newStage[p.id]) { e.preventDefault(); if (await run(() => api.post(`/pipelines/${p.id}/stages`, { name: newStage[p.id] }), t("common.added"))) { setNewStage({ ...newStage, [p.id]: "" }); pipelines.reload(); } } }} />
              <button className="btn sm primary" disabled={busy || !newStage[p.id]}
                onClick={async () => { if (await run(() => api.post(`/pipelines/${p.id}/stages`, { name: newStage[p.id] }), t("common.added"))) { setNewStage({ ...newStage, [p.id]: "" }); pipelines.reload(); } }}>
                {t("common.add")}
              </button>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ integrations */

type BotStatus = { configured: boolean; path: string; events_received: number; last_event_at: string | null };

function IntegrationsTab() {
  const { t } = useI18n();
  const { settings, users, reloadSettings } = useAuth();
  const status = useApi<BotStatus>("/integrations/bot/status");
  const [responsible, setResponsible] = useState(String(settings?.bot_responsible_id ?? 0));
  const { busy, run } = useAction();
  const url = `${API_ORIGIN || window.location.origin}/api/v1/integrations/bot/webhook`;

  const save = async () => {
    if (await run(() => api.put("/settings/bot_responsible_id", { value: Number(responsible) }), t("common.saved"))) reloadSettings();
  };
  const toggleNotify = async (value: boolean) => {
    if (await run(() => api.put("/settings/bot_notify_customer", { value }), t("common.saved"))) reloadSettings();
  };

  return (
    <div className="stack">
      <SectionHead icon="globe" title={t("set.tab.integrations")} hint={t("st.integrationsHint")} />
      <ChannelCards />
      <div className="card card-pad st-bot">
        <div className="st-row">
          <div className="integration-icon"><Icon name="send" size={22} /></div>
          <div className="grow">
            <h3>{t("bot.title")}</h3>
            <div className="muted small" style={{ marginTop: 2 }}>{t("bot.sub")}</div>
          </div>
          {status.data && (status.data.configured
            ? <Badge tone="success">{t("bot.on")}</Badge>
            : <Badge tone="warning">{t("bot.off")}</Badge>)}
        </div>
        {status.data && (
          <div className="st-bot-stats">
            <div><small>{t("bot.received")}</small><b>{status.data.events_received}</b></div>
            <div><small>{t("bot.last")}</small><b className="sm">{fmtDateTime(status.data.last_event_at)}</b></div>
            <div className="wide"><small>{t("bot.leadsTo")}</small>
              <div className="st-row" style={{ gap: 8, marginTop: 6 }}>
                <select className="input" value={responsible} onChange={(e) => setResponsible(e.target.value)}>
                  <option value="0">{t("bot.autoResponsible")}</option>
                  {users.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                </select>
                <button className="btn primary sm" disabled={busy} onClick={save}>{t("common.save")}</button>
              </div>
            </div>
          </div>
        )}
        <div className="st-toggle">
          <div className="grow">
            <b>{t("bot.notifyCustomer")}</b>
            <small>{t("bot.notifyCustomer.hint")}</small>
          </div>
          <Switch on={settings?.bot_notify_customer !== false} onChange={toggleNotify} label={t("bot.notifyCustomer")} />
        </div>
        <details className="st-setup">
          <summary>{t("bot.setup")}</summary>
          <ol className="steps">
            <li>{t("bot.step1")}</li>
            <li>{t("bot.step2")}
              <pre className="code">{`CRM_WEBHOOK_URL=${url}\nCRM_WEBHOOK_SECRET=<${t("bot.sameSecret")}>`}</pre>
            </li>
            <li>{t("bot.step3")}</li>
          </ol>
        </details>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ page */

type Gw = { provider: string; enabled: boolean };

export default function SettingsPage() {
  const { can, settings } = useAuth();
  const { t } = useI18n();
  const admin = can("settings.manage");
  const tariffs = useApi<Tariff[]>(can("tariffs.manage") ? "/tariffs" : null);
  const gateways = useApi<Gw[]>(admin ? "/paylinks/gateways" : null);
  const bot = useApi<BotStatus>(admin ? "/integrations/bot/status" : null);
  const tabs = [
    { key: "tariffs", icon: "list", label: t("set.tab.tariffs"), sub: t("st.sub.tariffs"), show: can("tariffs.manage") },
    { key: "general", icon: "gear", label: t("set.tab.general"), sub: t("st.sub.general"), show: admin },
    { key: "pipelines", icon: "funnel", label: t("set.tab.pipelines"), sub: t("st.sub.pipelines"), show: can("pipelines.manage") },
    { key: "gateways", icon: "card", label: t("set.tab.gateways"), sub: t("st.sub.gateways"), show: admin },
    { key: "integrations", icon: "globe", label: t("set.tab.integrations"), sub: t("st.sub.integrations"), show: admin },
  ].filter((x) => x.show);
  const fromHash = window.location.hash.slice(1);
  const [tab, setTab] = useState(tabs.some((x) => x.key === fromHash) ? fromHash : tabs[0]?.key ?? "tariffs");
  const pick = (k: string) => { setTab(k); window.history.replaceState(null, "", `#${k}`); };
  const keys = tabs.map((x) => x.key).join(",");
  const { hash } = useLocation();
  useEffect(() => {
    // a link to /settings#gateways while already here switches the section too
    const k = hash.slice(1);
    if (k && keys.split(",").includes(k)) setTab(k);
  }, [hash, keys]);

  const gwOn = (gateways.data ?? []).filter((g) => g.enabled).length;
  const stats = [
    tariffs.data && { icon: "list", label: t("st.stat.plans"), value: String(tariffs.data.filter((x) => x.months > 0 && !x.is_trial).length) },
    admin && { icon: "clock", label: t("st.stat.trial"), value: plural(settings?.trial_days ?? 14, "days.n") },
    gateways.data && { icon: "card", label: t("st.stat.gateways"), value: `${gwOn} / ${gateways.data.length}`, tone: gwOn ? "ok" : "warn" },
    bot.data && { icon: "send", label: t("st.stat.bot"), value: bot.data.configured ? t("bot.on") : t("bot.off"), tone: bot.data.configured ? "ok" : "warn" },
  ].filter(Boolean) as { icon: string; label: string; value: string; tone?: string }[];

  return (
    <>
      <div className="st-hero">
        <div className="st-hero-text">
          <span className="st-hero-ico"><Icon name="gear" size={26} /></span>
          <div>
            <h1>{t("nav.settings")}</h1>
            <p>{t("st.heroSub")}</p>
          </div>
        </div>
        <div className="st-hero-stats">
          {stats.map((s) => (
            <div key={s.label} className={`st-stat${s.tone ? ` ${s.tone}` : ""}`}>
              <Icon name={s.icon} size={15} />
              <div><small>{s.label}</small><b>{s.value}</b></div>
            </div>
          ))}
        </div>
      </div>
      <div className="st-layout">
        <nav className="st-nav" aria-label={t("nav.settings")}>
          {tabs.map((x) => (
            <button key={x.key} className={`st-nav-item${tab === x.key ? " active" : ""}`} onClick={() => pick(x.key)}>
              <span className="st-nav-ico"><Icon name={x.icon} size={17} /></span>
              <span className="st-nav-text"><b>{x.label}</b><small>{x.sub}</small></span>
              <Icon name="chevron" size={14} />
            </button>
          ))}
        </nav>
        <div className="st-body">
          {tab === "tariffs" && <TariffsTab />}
          {tab === "general" && <GeneralTab />}
          {tab === "pipelines" && <PipelinesTab />}
          {tab === "gateways" && <GatewaysTab />}
          {tab === "integrations" && <IntegrationsTab />}
        </div>
      </div>
    </>
  );
}
