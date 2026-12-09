import { useEffect, useState } from "react";
import { GatewaysTab } from "../components/gateways";
import { MoneyInput } from "../components/money";
import { api } from "../api";
import { useAuth } from "../auth";
import { Badge, ConfirmDelete, Field, Icon, Spinner, useAction, useToast } from "../components/ui";
import { CURRENCIES, fmtDateTime, fmtMoney, pipelineLabel, plural } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { ChannelCards } from "../components/channels";
import type { Pipeline, Tariff } from "../types";

function TariffsTab() {
  const { t } = useI18n();
  const { settings } = useAuth();
  const currencies = settings?.currencies?.length ? settings.currencies : [...CURRENCIES];
  const tariffs = useApi<Tariff[]>("/tariffs", { include_inactive: true });
  const [rows, setRows] = useState<Tariff[]>([]);
  const [newT, setNewT] = useState<{ name: string; months: string; bonus: string; prices: Record<string, string> }>({ name: "", months: "1", bonus: "0", prices: {} });
  const { busy, run } = useAction();
  const toast = useToast();
  const [del, setDel] = useState<Tariff | null>(null);

  // Older tariffs only have `price` + `currency`; show that in its column.
  const withPrices = (x: Tariff): Tariff => {
    const prices = { ...(x.prices ?? {}) };
    if (!prices[x.currency] && Number(x.price) > 0) prices[x.currency] = String(Number(x.price));
    return { ...x, prices };
  };
  useEffect(() => setRows((tariffs.data ?? []).map(withPrices)), [tariffs.data]);
  const edit = (id: number, patch: Partial<Tariff>) => setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  const setPrice = (r: Tariff, cur: string, v: string) => edit(r.id, { prices: { ...r.prices, [cur]: v } });

  const body = (name: string, months: number, prices: Record<string, string>, bonus_months = 0) => {
    const clean = Object.fromEntries(Object.entries(prices).filter(([, v]) => v !== "" && Number(v) > 0));
    const base = currencies.find((c) => clean[c]) ?? currencies[0];
    return { name, months, bonus_months: Math.max(0, bonus_months || 0), prices: clean, price: clean[base] ?? "0", currency: base };
  };

  const save = async (x: Tariff) => {
    if (await run(() => api.patch(`/tariffs/${x.id}`, { ...body(x.name, x.months, x.prices, x.bonus_months), is_active: x.is_active }), t("common.saved"))) tariffs.reload();
  };
  const add = async () => {
    const months = Number(newT.months);
    const ok = await run(() => api.post("/tariffs", { ...body(newT.name || plural(months, "months.n"), months, newT.prices, Number(newT.bonus)), position: rows.length }), t("common.added"));
    if (ok) { setNewT({ name: "", months: "1", bonus: "0", prices: {} }); tariffs.reload(); }
  };

  if (!tariffs.data) return <Spinner />;
  const remove = async (x: Tariff) => {
    await api.del(`/tariffs/${x.id}`);
    toast(t("common.deleted"));
    tariffs.reload();
  };
  return (
    <div className="card">
      <div className="card-head">
        <div className="grow">
          <h2>{t("set.tariffs.title")}</h2>
          <div className="small muted">{t("set.tariffs.hint")}</div>
        </div>
      </div>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>{t("common.name")}</th>
              <th style={{ width: 90 }}>{t("set.months")}</th>
              <th style={{ width: 110 }} title={t("set.bonusHint")}>{t("set.bonus")}</th>
              {currencies.map((c) => <th key={c} style={{ width: 150 }}>{t("set.price")} · {c}</th>)}
              <th>{t("col.status")}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td><input className="input" value={r.name} onChange={(e) => edit(r.id, { name: e.target.value })} /></td>
                <td><input className="input" type="number" min={1} value={r.months} onChange={(e) => edit(r.id, { months: Number(e.target.value) })} /></td>
                <td>
                  <input className="input" type="number" min={0} max={60} value={r.bonus_months ?? 0} onChange={(e) => edit(r.id, { bonus_months: Number(e.target.value) })} />
                  {(r.bonus_months ?? 0) > 0 && <div className="small bonus-note">{t("set.bonusTotal", { n: r.months + (r.bonus_months ?? 0) })}</div>}
                </td>
                {currencies.map((c) => (
                  <td key={c}>
                    <MoneyInput placeholder="—" value={r.prices?.[c] ?? ""} onChange={(v) => setPrice(r, c, v)} />
                    {r.months + (r.bonus_months ?? 0) > 1 && Number(r.prices?.[c]) > 0 && (
                      <div className="small muted" style={{ marginTop: 4 }}>{fmtMoney(Number(r.prices[c]) / (r.months + (r.bonus_months ?? 0)), c)} / {t("common.monthsShort")}</div>
                    )}
                  </td>
                ))}
                <td>
                  <label className="check">
                    <input type="checkbox" checked={r.is_active} onChange={(e) => edit(r.id, { is_active: e.target.checked })} />
                    {r.is_active ? <Badge tone="success">{t("team.active")}</Badge> : <Badge>{t("set.off")}</Badge>}
                  </label>
                </td>
                <td className="right">
                  <div className="row-acts">
                    <button className="btn sm primary" disabled={busy} onClick={() => save(r)}>{t("common.save")}</button>
                    <button className="icon-btn del" title={t("common.delete")} aria-label={t("common.delete")} onClick={() => setDel(r)}>
                      <Icon name="trash" size={17} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
            <tr>
              <td><input className="input" placeholder={t("set.newTariff")} value={newT.name} onChange={(e) => setNewT({ ...newT, name: e.target.value })} /></td>
              <td><input className="input" type="number" min={1} value={newT.months} onChange={(e) => setNewT({ ...newT, months: e.target.value })} /></td>
              <td><input className="input" type="number" min={0} max={60} value={newT.bonus} onChange={(e) => setNewT({ ...newT, bonus: e.target.value })} /></td>
              {currencies.map((c) => (
                <td key={c}>
                  <MoneyInput placeholder={c} value={newT.prices[c] ?? ""}
                    onChange={(v) => setNewT({ ...newT, prices: { ...newT.prices, [c]: v } })} />
                </td>
              ))}
              <td />
              <td className="right"><button className="btn sm" disabled={busy} onClick={add}><Icon name="plus" size={14} /> {t("common.add")}</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      {del && <ConfirmDelete title={t("tariff.delete")} name={del.name} text={t("tariff.deleteText")}
        onConfirm={() => remove(del)} onClose={() => setDel(null)} />}
    </div>
  );
}

type BotStatus = { configured: boolean; path: string; events_received: number; last_event_at: string | null };

function IntegrationsTab() {
  const { t } = useI18n();
  const { settings, users, reloadSettings } = useAuth();
  const status = useApi<BotStatus>("/integrations/bot/status");
  const [responsible, setResponsible] = useState(String(settings?.bot_responsible_id ?? 0));
  const { busy, run } = useAction();
  const url = `${window.location.origin}/api/v1/integrations/bot/webhook`;

  const save = async () => {
    if (await run(() => api.put("/settings/bot_responsible_id", { value: Number(responsible) }), t("common.saved"))) reloadSettings();
  };
  const toggleNotify = async (value: boolean) => {
    if (await run(() => api.put("/settings/bot_notify_customer", { value }), t("common.saved"))) reloadSettings();
  };

  return (
    <div className="stack">
      <ChannelCards />
      <div className="card card-pad">
        <div className="row" style={{ gap: 14, alignItems: "flex-start" }}>
          <div className="integration-icon"><Icon name="send" size={22} /></div>
          <div className="grow">
            <h2>{t("bot.title")}</h2>
            <div className="muted" style={{ marginTop: 4 }}>{t("bot.sub")}</div>
          </div>
          {status.data && (status.data.configured
            ? <Badge tone="success">{t("bot.on")}</Badge>
            : <Badge tone="warning">{t("bot.off")}</Badge>)}
        </div>
        {status.data && (
          <div className="grid grid-3" style={{ marginTop: 18 }}>
            <div className="mini-stat"><div className="label">{t("bot.received")}</div><div className="value">{status.data.events_received}</div></div>
            <div className="mini-stat"><div className="label">{t("bot.last")}</div><div className="value sm">{fmtDateTime(status.data.last_event_at)}</div></div>
            <div className="mini-stat"><div className="label">{t("bot.leadsTo")}</div>
              <div className="row" style={{ gap: 8, marginTop: 6 }}>
                <select className="input" value={responsible} onChange={(e) => setResponsible(e.target.value)}>
                  <option value="0">{t("bot.autoResponsible")}</option>
                  {users.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
                </select>
                <button className="btn primary sm" disabled={busy} onClick={save}>{t("common.save")}</button>
              </div>
            </div>
          </div>
        )}
        <label className="toggle-row" style={{ marginTop: 18 }}>
          <input type="checkbox" checked={settings?.bot_notify_customer !== false} disabled={busy}
            onChange={(e) => toggleNotify(e.target.checked)} />
          <span>
            <b>{t("bot.notifyCustomer")}</b>
            <span className="muted small" style={{ display: "block", marginTop: 2 }}>{t("bot.notifyCustomer.hint")}</span>
          </span>
        </label>
      </div>
      <div className="card card-pad">
        <h3 style={{ marginBottom: 10 }}>{t("bot.setup")}</h3>
        <ol className="steps">
          <li>{t("bot.step1")}</li>
          <li>{t("bot.step2")}
            <pre className="code">{`CRM_WEBHOOK_URL=${url}\nCRM_WEBHOOK_SECRET=<${t("bot.sameSecret")}>`}</pre>
          </li>
          <li>{t("bot.step3")}</li>
        </ol>
      </div>
    </div>
  );
}

function GeneralTab() {
  const { settings, reloadSettings } = useAuth();
  const { t } = useI18n();
  const [trial, setTrial] = useState(String(settings?.trial_days ?? 14));
  const [remind, setRemind] = useState(String(settings?.payment_reminder_days ?? 3));
  const [lists, setLists] = useState({
    regions: (settings?.regions ?? []).join("\n"),
    products: (settings?.products ?? []).join("\n"),
  });
  const { busy, run } = useAction();

  const put = (key: string, value: unknown) => api.put(`/settings/${key}`, { value });
  const save = async () => {
    const ok = await run(async () => {
      await put("trial_days", Number(trial));
      await put("payment_reminder_days", Number(remind));
      await put("regions", lists.regions.split("\n").map((s) => s.trim()).filter(Boolean));
      await put("products", lists.products.split("\n").map((s) => s.trim()).filter(Boolean));
      return true;
    }, t("common.saved"));
    if (ok) reloadSettings();
  };

  return (
    <div className="card card-pad">
      <div className="form-grid">
        <Field label={t("set.trialDays")} hint={t("set.trialDays.hint")}>
          <input className="input" type="number" min={0} value={trial} onChange={(e) => setTrial(e.target.value)} />
        </Field>
        <Field label={t("set.remindDays")}>
          <input className="input" type="number" min={0} value={remind} onChange={(e) => setRemind(e.target.value)} />
        </Field>
        <Field label={t("set.regions")}>
          <textarea className="input" rows={8} value={lists.regions} onChange={(e) => setLists({ ...lists, regions: e.target.value })} />
        </Field>
        <Field label={t("set.products")}>
          <textarea className="input" rows={8} value={lists.products} onChange={(e) => setLists({ ...lists, products: e.target.value })} />
        </Field>
      </div>
      <div className="row" style={{ justifyContent: "flex-end", marginTop: 16 }}>
        <button className="btn primary" disabled={busy} onClick={save}>{t("common.save")}</button>
      </div>
    </div>
  );
}

function PipelinesTab() {
  const { t } = useI18n();
  const pipelines = useApi<Pipeline[]>("/pipelines");
  const [newStage, setNewStage] = useState<Record<number, string>>({});
  const { busy, run } = useAction();

  if (!pipelines.data) return <Spinner />;
  return (
    <div className="stack">
      {pipelines.data.map((p) => (
        <div className="card" key={p.id}>
          <div className="card-head"><h2 className="grow">{pipelineLabel(p.name)}</h2>{p.is_default && <span className="pill">{t("set.default")}</span>}</div>
          <div className="table-wrap">
          <table className="table">
            <tbody>
              {p.stages.map((s) => (
                <tr key={s.id}>
                  <td style={{ width: 30 }}><span style={{ display: "inline-block", width: 12, height: 12, borderRadius: 6, background: s.color ?? "#ccc" }} /></td>
                  <td>
                    <input className="input" defaultValue={s.name}
                      onBlur={async (e) => { if (e.target.value && e.target.value !== s.name && (await run(() => api.patch(`/pipeline-stages/${s.id}`, { name: e.target.value }), t("common.saved")))) pipelines.reload(); }} />
                  </td>
                  <td style={{ width: 170 }}>
                    <select className="input" value={s.kind}
                      onChange={async (e) => { if (await run(() => api.patch(`/pipeline-stages/${s.id}`, { kind: e.target.value }), t("common.saved"))) pipelines.reload(); }}>
                      <option value="open">{t("stageKind.open")}</option>
                      <option value="won">{t("stageKind.won")}</option>
                      <option value="lost">{t("stageKind.lost")}</option>
                    </select>
                  </td>
                  <td className="right" style={{ width: 90 }}>
                    <button className="btn sm danger" disabled={busy}
                      onClick={async () => { if (window.confirm(t("set.stageDeleteConfirm")) && (await run(() => api.del(`/pipeline-stages/${s.id}`).then(() => true), t("common.deleted")))) pipelines.reload(); }}>
                      {t("common.delete")}
                    </button>
                  </td>
                </tr>
              ))}
              <tr>
                <td />
                <td><input className="input" placeholder={t("set.newStage")} value={newStage[p.id] ?? ""} onChange={(e) => setNewStage({ ...newStage, [p.id]: e.target.value })} /></td>
                <td colSpan={2} className="right">
                  <button className="btn sm" disabled={busy || !newStage[p.id]}
                    onClick={async () => { if (await run(() => api.post(`/pipelines/${p.id}/stages`, { name: newStage[p.id] }), t("common.added"))) { setNewStage({ ...newStage, [p.id]: "" }); pipelines.reload(); } }}>
                    <Icon name="plus" size={14} /> {t("lead.stage")}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
          </div>
        </div>
      ))}
    </div>
  );
}

export default function SettingsPage() {
  const { can } = useAuth();
  const { t } = useI18n();
  const tabs = [
    { key: "tariffs", label: t("set.tab.tariffs"), show: can("tariffs.manage") },
    { key: "general", label: t("set.tab.general"), show: can("settings.manage") },
    { key: "pipelines", label: t("set.tab.pipelines"), show: can("pipelines.manage") },
    { key: "gateways", label: t("set.tab.gateways"), show: can("settings.manage") },
    { key: "integrations", label: t("set.tab.integrations"), show: can("settings.manage") },
  ].filter((x) => x.show);
  const fromHash = window.location.hash.slice(1);
  const [tab, setTab] = useState(tabs.some((x) => x.key === fromHash) ? fromHash : tabs[0]?.key ?? "tariffs");

  return (
    <>
      <div className="page-head"><div className="grow"><h1>{t("nav.settings")}</h1></div></div>
      <div className="tabs">
        {tabs.map((x) => <button key={x.key} className={`tab${tab === x.key ? " active" : ""}`} onClick={() => setTab(x.key)}>{x.label}</button>)}
      </div>
      {tab === "tariffs" && <TariffsTab />}
      {tab === "general" && <GeneralTab />}
      {tab === "pipelines" && <PipelinesTab />}
      {tab === "gateways" && <GatewaysTab />}
      {tab === "integrations" && <IntegrationsTab />}
    </>
  );
}
