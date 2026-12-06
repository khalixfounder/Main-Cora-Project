import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Empty, Field, Icon, Modal, Spinner, useAction } from "../components/ui";
import { SCOPES } from "../format";
import { useApi } from "../hooks";
import type { Permission, Role } from "../types";

const MODULES: Record<string, string> = {
  users: "Xodimlar", roles: "Rollar", audit: "Audit", leads: "Lidlar", pipelines: "Voronkalar", tasks: "Vazifalar",
  customers: "Ustanovkalar", payments: "To'lovlar", tariffs: "Tariflar", reports: "Hisobotlar", export: "Eksport", settings: "Sozlamalar",
};

export default function RolesPage() {
  const roles = useApi<Role[]>("/roles");
  const perms = useApi<Permission[]>("/permissions");
  const [selected, setSelected] = useState<number | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [creating, setCreating] = useState(false);
  const [newRole, setNewRole] = useState({ code: "", name: "" });
  const { busy, run } = useAction();

  const role = roles.data?.find((r) => r.id === selected) ?? null;
  useEffect(() => {
    if (selected === null && roles.data?.length) setSelected(roles.data[0].id);
  }, [roles.data, selected]);
  useEffect(() => {
    setDraft(Object.fromEntries((role?.permissions ?? []).map((g) => [g.code, g.scope])));
  }, [role]);

  const grouped = useMemo(() => {
    const g: Record<string, Permission[]> = {};
    for (const p of perms.data ?? []) (g[p.module] ??= []).push(p);
    return g;
  }, [perms.data]);

  const save = async () => {
    if (!role) return;
    const grants = Object.entries(draft).filter(([, s]) => s).map(([code, scope]) => ({ code, scope }));
    if (await run(() => api.put(`/roles/${role.id}/permissions`, grants), "Huquqlar saqlandi. Darhol kuchga kirdi.")) roles.reload();
  };

  const create = async () => {
    const r = await run(() => api.post<Role>("/roles", newRole), "Rol yaratildi");
    if (r) {
      setCreating(false);
      setNewRole({ code: "", name: "" });
      await roles.reload();
      setSelected(r.id);
    }
  };

  const remove = async () => {
    if (!role || !window.confirm(`"${role.name}" rolini o'chirasizmi?`)) return;
    const ok = await run(() => api.del(`/roles/${role.id}${role.user_count ? "?force=true" : ""}`).then(() => true), "O'chirildi");
    if (ok) { setSelected(null); roles.reload(); }
  };

  if (!roles.data || !perms.data) return <Spinner />;

  return (
    <>
      <div className="page-head">
        <div className="grow"><h1>Rollar va huquqlar</h1><div className="sub">Har bir huquq uchun doira: o'ziniki, jamoasi, viloyati yoki hammasi</div></div>
        <button className="btn primary" onClick={() => setCreating(true)}><Icon name="plus" size={16} /> Yangi rol</button>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "260px 1fr" }}>
        <div className="card" style={{ alignSelf: "start" }}>
          {roles.data.map((r) => (
            <div key={r.id} onClick={() => setSelected(r.id)}
              style={{ padding: "12px 16px", cursor: "pointer", borderBottom: "1px solid var(--border)", background: r.id === selected ? "var(--accent-50)" : undefined }}>
              <div style={{ fontWeight: 600 }}>{r.name}</div>
              <div className="small muted">{r.code} · {r.user_count} xodim</div>
            </div>
          ))}
        </div>
        {!role ? <Empty>Rolni tanlang</Empty> : (
          <div className="card">
            <div className="card-head">
              <h2 className="grow">{role.name}</h2>
              <button className="btn danger sm" onClick={remove} disabled={busy}>O'chirish</button>
              <button className="btn primary" onClick={save} disabled={busy}>Saqlash</button>
            </div>
            <table className="table">
              <thead><tr><th>Huquq</th><th style={{ width: 200 }}>Doira</th></tr></thead>
              <tbody>
                {Object.entries(grouped).map(([mod, list]) => (
                  <Fragment key={mod}>
                    <tr><td colSpan={2} style={{ background: "#fafbfd", fontWeight: 700 }}>{MODULES[mod] ?? mod}</td></tr>
                    {list.map((p) => (
                      <tr key={p.code}>
                        <td>{p.description}<div className="small muted">{p.code}</div></td>
                        <td>
                          <select className="input" value={draft[p.code] ?? ""} onChange={(e) => setDraft((d) => ({ ...d, [p.code]: e.target.value }))}>
                            <option value="">— Yo'q —</option>
                            {Object.entries(SCOPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                          </select>
                        </td>
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {creating && (
        <Modal title="Yangi rol" onClose={() => setCreating(false)}
          footer={<><button className="btn" onClick={() => setCreating(false)}>Bekor qilish</button><button className="btn primary" onClick={create} disabled={busy || !newRole.code || !newRole.name}>Yaratish</button></>}>
          <div className="stack">
            <Field label="Nomi" required><input className="input" value={newRole.name} onChange={(e) => setNewRole({ ...newRole, name: e.target.value })} autoFocus /></Field>
            <Field label="Kod" required hint="Lotin kichik harflar, raqam va _ (masalan: installer)">
              <input className="input" value={newRole.code} onChange={(e) => setNewRole({ ...newRole, code: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "") })} />
            </Field>
          </div>
        </Modal>
      )}
    </>
  );
}
