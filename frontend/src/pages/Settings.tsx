import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Badge, Field, Icon, Spinner, useAction } from "../components/ui";
import { fmtMoney } from "../format";
import { useApi } from "../hooks";
import type { Pipeline, Tariff } from "../types";

function TariffsTab() {
  const tariffs = useApi<Tariff[]>("/tariffs", { include_inactive: true });
  const [rows, setRows] = useState<Tariff[]>([]);
  const [newT, setNewT] = useState({ name: "", months: "1", price: "" });
  const { busy, run } = useAction();

  useEffect(() => setRows(tariffs.data ?? []), [tariffs.data]);
  const edit = (id: number, patch: Partial<Tariff>) => setRows((rs) => rs.map((r) => (r.id === id ? { ...r, ...patch } : r)));

  const save = async (t: Tariff) => {
    if (await run(() => api.patch(`/tariffs/${t.id}`, { name: t.name, months: t.months, price: t.price || "0", is_active: t.is_active }), "Tarif saqlandi")) tariffs.reload();
  };
  const add = async () => {
    const ok = await run(() => api.post("/tariffs", { name: newT.name || `${newT.months} oylik`, months: Number(newT.months), price: newT.price || "0", position: rows.length }), "Tarif qo'shildi");
    if (ok) { setNewT({ name: "", months: "1", price: "" }); tariffs.reload(); }
  };

  if (!tariffs.data) return <Spinner />;
  return (
    <div className="card">
      <div className="card-head">
        <div className="grow">
          <h2>Obuna tariflari</h2>
          <div className="small muted">Sinov muddati tugagach mijoz shu muddatlardan birini to'laydi. Narxni kiriting va saqlang.</div>
        </div>
      </div>
      <table className="table">
        <thead><tr><th>Nomi</th><th style={{ width: 110 }}>Muddat (oy)</th><th style={{ width: 200 }}>Narx (so'm)</th><th>Oyiga</th><th>Holat</th><th /></tr></thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.id}>
              <td><input className="input" value={t.name} onChange={(e) => edit(t.id, { name: e.target.value })} /></td>
              <td><input className="input" type="number" min={1} value={t.months} onChange={(e) => edit(t.id, { months: Number(e.target.value) })} /></td>
              <td><input className="input" type="number" min={0} step="any" value={Number(t.price) || ""} placeholder="0" onChange={(e) => edit(t.id, { price: e.target.value })} /></td>
              <td className="muted nowrap">{t.months > 0 && Number(t.price) > 0 ? fmtMoney(Number(t.price) / t.months) : "—"}</td>
              <td>
                <label className="check">
                  <input type="checkbox" checked={t.is_active} onChange={(e) => edit(t.id, { is_active: e.target.checked })} />
                  {t.is_active ? <Badge tone="success">Faol</Badge> : <Badge>O'chiq</Badge>}
                </label>
              </td>
              <td className="right"><button className="btn sm primary" disabled={busy} onClick={() => save(t)}>Saqlash</button></td>
            </tr>
          ))}
          <tr>
            <td><input className="input" placeholder="Yangi tarif nomi" value={newT.name} onChange={(e) => setNewT({ ...newT, name: e.target.value })} /></td>
            <td><input className="input" type="number" min={1} value={newT.months} onChange={(e) => setNewT({ ...newT, months: e.target.value })} /></td>
            <td><input className="input" type="number" min={0} placeholder="Narx" value={newT.price} onChange={(e) => setNewT({ ...newT, price: e.target.value })} /></td>
            <td colSpan={2} />
            <td className="right"><button className="btn sm" disabled={busy} onClick={add}><Icon name="plus" size={14} /> Qo'shish</button></td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

function GeneralTab() {
  const { settings, reloadSettings } = useAuth();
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
    }, "Sozlamalar saqlandi");
    if (ok) reloadSettings();
  };

  return (
    <div className="card card-pad">
      <div className="form-grid">
        <Field label="Tekin sinov muddati (kun)" hint="Yangi ustanovkalarga qo'llanadi">
          <input className="input" type="number" min={0} value={trial} onChange={(e) => setTrial(e.target.value)} />
        </Field>
        <Field label="To'lovdan necha kun oldin eslatish">
          <input className="input" type="number" min={0} value={remind} onChange={(e) => setRemind(e.target.value)} />
        </Field>
        <Field label="Viloyatlar (har qatorda bittadan)">
          <textarea className="input" rows={8} value={lists.regions} onChange={(e) => setLists({ ...lists, regions: e.target.value })} />
        </Field>
        <Field label="Mahsulotlar (har qatorda bittadan)">
          <textarea className="input" rows={8} value={lists.products} onChange={(e) => setLists({ ...lists, products: e.target.value })} />
        </Field>
      </div>
      <div className="row" style={{ justifyContent: "flex-end", marginTop: 16 }}>
        <button className="btn primary" disabled={busy} onClick={save}>Saqlash</button>
      </div>
    </div>
  );
}

function PipelinesTab() {
  const pipelines = useApi<Pipeline[]>("/pipelines");
  const [newStage, setNewStage] = useState<Record<number, string>>({});
  const { busy, run } = useAction();

  if (!pipelines.data) return <Spinner />;
  return (
    <div className="stack">
      {pipelines.data.map((p) => (
        <div className="card" key={p.id}>
          <div className="card-head"><h2 className="grow">{p.name}</h2>{p.is_default && <span className="pill">Asosiy</span>}</div>
          <table className="table">
            <tbody>
              {p.stages.map((s) => (
                <tr key={s.id}>
                  <td style={{ width: 30 }}><span style={{ display: "inline-block", width: 12, height: 12, borderRadius: 6, background: s.color ?? "#ccc" }} /></td>
                  <td>
                    <input className="input" defaultValue={s.name}
                      onBlur={async (e) => { if (e.target.value && e.target.value !== s.name && (await run(() => api.patch(`/pipeline-stages/${s.id}`, { name: e.target.value }), "Saqlandi"))) pipelines.reload(); }} />
                  </td>
                  <td style={{ width: 170 }}>
                    <select className="input" value={s.kind}
                      onChange={async (e) => { if (await run(() => api.patch(`/pipeline-stages/${s.id}`, { kind: e.target.value }), "Saqlandi")) pipelines.reload(); }}>
                      <option value="open">Jarayonda</option>
                      <option value="won">Sotildi</option>
                      <option value="lost">Rad etildi</option>
                    </select>
                  </td>
                  <td className="right" style={{ width: 90 }}>
                    <button className="btn sm danger" disabled={busy}
                      onClick={async () => { if (window.confirm("Bosqichni o'chirasizmi?") && (await run(() => api.del(`/pipeline-stages/${s.id}`).then(() => true), "O'chirildi"))) pipelines.reload(); }}>
                      O'chirish
                    </button>
                  </td>
                </tr>
              ))}
              <tr>
                <td />
                <td><input className="input" placeholder="Yangi bosqich nomi" value={newStage[p.id] ?? ""} onChange={(e) => setNewStage({ ...newStage, [p.id]: e.target.value })} /></td>
                <td colSpan={2} className="right">
                  <button className="btn sm" disabled={busy || !newStage[p.id]}
                    onClick={async () => { if (await run(() => api.post(`/pipelines/${p.id}/stages`, { name: newStage[p.id] }), "Qo'shildi")) { setNewStage({ ...newStage, [p.id]: "" }); pipelines.reload(); } }}>
                    <Icon name="plus" size={14} /> Bosqich
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

export default function SettingsPage() {
  const { can } = useAuth();
  const tabs = [
    { key: "tariffs", label: "Tariflar va narxlar", show: can("tariffs.manage") },
    { key: "general", label: "Umumiy", show: can("settings.manage") },
    { key: "pipelines", label: "Voronkalar", show: can("pipelines.manage") },
  ].filter((t) => t.show);
  const [tab, setTab] = useState(tabs[0]?.key ?? "tariffs");

  return (
    <>
      <div className="page-head"><div className="grow"><h1>Sozlamalar</h1><div className="sub">Tariflar, sinov muddati va boshqa qoidalar kodsiz o'zgaradi</div></div></div>
      <div className="tabs">
        {tabs.map((t) => <button key={t.key} className={`tab${tab === t.key ? " active" : ""}`} onClick={() => setTab(t.key)}>{t.label}</button>)}
      </div>
      {tab === "tariffs" && <TariffsTab />}
      {tab === "general" && <GeneralTab />}
      {tab === "pipelines" && <PipelinesTab />}
    </>
  );
}
