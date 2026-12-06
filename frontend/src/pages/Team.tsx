import { useState, type FormEvent } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Badge, Empty, Field, Icon, Modal, Spinner, useAction } from "../components/ui";
import { fmtDateTime } from "../format";
import { useApi } from "../hooks";
import type { Role, User } from "../types";

function UserForm({ user, roles, onClose, onSaved }: { user?: User; roles: Role[]; onClose: () => void; onSaved: () => void }) {
  const { settings, can } = useAuth();
  const [f, setF] = useState({
    full_name: user?.full_name ?? "",
    email: user?.email ?? "",
    phone: user?.phone ?? "",
    password: "",
    region: user?.region ?? "",
    tg_id: user?.tg_id ? String(user.tg_id) : "",
  });
  const [roleIds, setRoleIds] = useState<number[]>(user?.role_ids ?? []);
  const { busy, run } = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {
      full_name: f.full_name,
      email: f.email || null,
      phone: f.phone || null,
      region: f.region || null,
      tg_id: f.tg_id ? Number(f.tg_id) : null,
    };
    if (f.password) body.password = f.password;
    const ok = await run(async () => {
      if (user) {
        await api.patch(`/users/${user.id}`, body);
        if (can("roles.manage")) await api.put(`/users/${user.id}/roles`, { role_ids: roleIds });
      } else {
        await api.post("/users", { ...body, role_ids: can("roles.manage") ? roleIds : [] });
      }
      return true;
    }, "Saqlandi");
    if (ok) onSaved();
  };

  return (
    <Modal title={user ? "Xodimni tahrirlash" : "Yangi xodim"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Bekor qilish</button><button className="btn primary" form="user-form" disabled={busy}>Saqlash</button></>}>
      <form id="user-form" className="form-grid" onSubmit={submit}>
        <Field label="F.I.Sh." required full><input className="input" value={f.full_name} onChange={set("full_name")} required autoFocus /></Field>
        <Field label="Email"><input className="input" type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label="Telefon"><input className="input" value={f.phone} onChange={set("phone")} /></Field>
        <Field label={user ? "Yangi parol" : "Parol"} required={!user} hint="Kamida 8 belgi">
          <input className="input" type="password" value={f.password} onChange={set("password")} required={!user} minLength={8} autoComplete="new-password" />
        </Field>
        <Field label="Viloyat">
          <select className="input" value={f.region} onChange={set("region")}>
            <option value="">—</option>
            {settings?.regions.map((r) => <option key={r}>{r}</option>)}
          </select>
        </Field>
        <Field label="Telegram ID"><input className="input" value={f.tg_id} onChange={set("tg_id")} inputMode="numeric" /></Field>
        {can("roles.manage") && (
          <div className="field full">
            <span>Rollar</span>
            <div className="row" style={{ gap: 14 }}>
              {roles.map((r) => (
                <label key={r.id} className="check">
                  <input type="checkbox" checked={roleIds.includes(r.id)}
                    onChange={(e) => setRoleIds((ids) => (e.target.checked ? [...ids, r.id] : ids.filter((x) => x !== r.id)))} />
                  {r.name}
                </label>
              ))}
            </div>
          </div>
        )}
      </form>
    </Modal>
  );
}

export default function TeamPage() {
  const { can, me, reloadUsers } = useAuth();
  const users = useApi<{ items: User[] }>("/users", { limit: 500 });
  const roles = useApi<Role[]>("/roles");
  const [editing, setEditing] = useState<User | null | "new">(null);
  const { run } = useAction();

  const open = async (u: User) => setEditing(await api.get<User>(`/users/${u.id}`));
  const saved = () => { setEditing(null); users.reload(); reloadUsers(); };

  return (
    <>
      <div className="page-head">
        <div className="grow"><h1>Xodimlar</h1><div className="sub">Jamoa a'zolari va ularning rollari</div></div>
        {can("users.manage") && <button className="btn primary" onClick={() => setEditing("new")}><Icon name="plus" size={16} /> Xodim qo'shish</button>}
      </div>
      <div className="card">
        {!users.data ? <Spinner /> : users.data.items.length === 0 ? <Empty>Xodim yo'q</Empty> : (
          <table className="table">
            <thead><tr><th>Xodim</th><th>Aloqa</th><th>Viloyat</th><th>Holat</th><th>Oxirgi kirish</th><th /></tr></thead>
            <tbody>
              {users.data.items.map((u) => (
                <tr key={u.id}>
                  <td><div className="title">{u.full_name}</div>{u.is_superadmin && <span className="pill">Superadmin</span>}</td>
                  <td>{u.email}<div className="small muted">{u.phone}</div></td>
                  <td>{u.region ?? "—"}</td>
                  <td>{u.is_active ? <Badge tone="success">Faol</Badge> : <Badge>O'chirilgan</Badge>}</td>
                  <td className="nowrap">{fmtDateTime(u.last_login_at)}</td>
                  <td className="right nowrap">
                    {can("users.manage") && (!u.is_superadmin || me?.user.is_superadmin) && (
                      <>
                        <button className="btn sm" onClick={() => open(u)}>Tahrirlash</button>{" "}
                        {u.id !== me?.user.id && (
                          <button className="btn sm ghost"
                            onClick={async () => { if (await run(() => api.patch(`/users/${u.id}`, { is_active: !u.is_active }), u.is_active ? "O'chirildi" : "Faollashtirildi")) saved(); }}>
                            {u.is_active ? "O'chirish" : "Faollashtirish"}
                          </button>
                        )}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {editing && (
        <UserForm user={editing === "new" ? undefined : editing} roles={roles.data ?? []} onClose={() => setEditing(null)} onSaved={saved} />
      )}
    </>
  );
}
