import { useState, type FormEvent } from "react";
import { Avatar } from "../components/installations";
import { api } from "../api";
import { useAuth } from "../auth";
import { Badge, ConfirmDelete, Empty, Field, Icon, Modal, Spinner, useAction, useToast } from "../components/ui";
import { fmtDateTime, regionLabel, roleName } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import { ExcelButton } from "../components/excel";
import type { Role, User } from "../types";
import { PhoneActions, PhoneInput } from "../components/phone";

function UserForm({ user, roles, onClose, onSaved }: { user?: User; roles: Role[]; onClose: () => void; onSaved: () => void }) {
  const { settings, can } = useAuth();
  const { t } = useI18n();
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
    }, t("common.saved"));
    if (ok) onSaved();
  };

  return (
    <Modal title={user ? t("team.edit") : t("team.new")} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>{t("common.cancel")}</button><button className="btn primary" form="user-form" disabled={busy}>{t("common.save")}</button></>}>
      <form id="user-form" className="form-grid" onSubmit={submit}>
        <Field label={t("team.fullName")} required full><input className="input" value={f.full_name} onChange={set("full_name")} required autoFocus /></Field>
        <Field label="Email"><input className="input" type="email" value={f.email} onChange={set("email")} /></Field>
        <Field label={t("f.phone")}><PhoneInput value={f.phone} onChange={(v) => setF((s) => ({ ...s, phone: v }))} /></Field>
        <Field label={user ? t("team.newPassword") : t("login.password")} required={!user} hint={t("team.password.hint")}>
          <input className="input" type="password" value={f.password} onChange={set("password")} required={!user} minLength={8} autoComplete="new-password" />
        </Field>
        <Field label={t("f.region")}>
          <select className="input" value={f.region} onChange={set("region")}>
            <option value="">—</option>
            {settings?.regions.map((r) => <option key={r} value={r}>{regionLabel(r)}</option>)}
          </select>
        </Field>
        <Field label={t("f.tgId")} hint={t("f.tgId.hint")}><input className="input" value={f.tg_id} onChange={set("tg_id")} inputMode="numeric" /></Field>
        {can("roles.manage") && (
          <div className="field full">
            <span>{t("nav.roles")}</span>
            <div className="row" style={{ gap: 14 }}>
              {roles.map((r) => (
                <label key={r.id} className="check">
                  <input type="checkbox" checked={roleIds.includes(r.id)}
                    onChange={(e) => setRoleIds((ids) => (e.target.checked ? [...ids, r.id] : ids.filter((x) => x !== r.id)))} />
                  {roleName(r)}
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
  const { t } = useI18n();
  const users = useApi<{ items: User[] }>("/users", { limit: 500 });
  const roles = useApi<Role[]>("/roles");
  const [editing, setEditing] = useState<User | null | "new">(null);
  const [removing, setRemoving] = useState<User | null>(null);
  const { run } = useAction();

  const open = async (u: User) => setEditing(await api.get<User>(`/users/${u.id}`));
  const saved = () => { setEditing(null); users.reload(); reloadUsers(); };

  return (
    <>
      <div className="page-head">
        <div className="grow"><h1>{t("nav.team")}</h1></div>
        <ExcelButton entity="team" />
        {can("users.manage") && <button className="btn primary" onClick={() => setEditing("new")}><Icon name="plus" size={16} /> {t("team.add")}</button>}
      </div>
      <div className="card">
        {!users.data ? <Spinner /> : users.data.items.length === 0 ? <Empty>{t("team.empty")}</Empty> : (
          <div className="table-wrap">
          <table className="table team-table">
            <thead><tr><th>{t("team.user")}</th><th>{t("team.contact")}</th><th className="hide-md">{t("f.region")}</th><th>{t("col.status")}</th><th className="hide-md">{t("team.lastLogin")}</th><th /></tr></thead>
            <tbody>
              {users.data.items.map((u) => (
                <tr key={u.id}>
                  <td><div className="biz"><Avatar name={u.full_name} size={36} /><div><div className="title">{u.full_name}</div>{u.is_superadmin && <span className="pill">{t("user.superadmin")}</span>}</div></div></td>
                  <td>{u.email}{u.phone && <div className="small muted card-phone">{u.phone}<PhoneActions phone={u.phone} sm /></div>}</td>
                  <td className="hide-md">{regionLabel(u.region)}</td>
                  <td>{u.is_active ? <Badge tone="success">{t("team.active")}</Badge> : <Badge>{t("team.disabled")}</Badge>}</td>
                  <td className="small-date hide-md">{fmtDateTime(u.last_login_at)}</td>
                  <td className="right nowrap">
                    {can("users.manage") && (!u.is_superadmin || me?.user.is_superadmin) && (
                      <>
                        <button className="btn sm" onClick={() => open(u)}>{t("common.edit")}</button>{" "}
                        {u.id !== me?.user.id && (
                          <button className="btn sm ghost"
                            onClick={async () => { if (await run(() => api.patch(`/users/${u.id}`, { is_active: !u.is_active }), u.is_active ? t("team.disabledToast") : t("team.enabledToast"))) saved(); }}>
                            {u.is_active ? t("team.disable") : t("team.enable")}
                          </button>
                        )}
                        {u.id !== me?.user.id && (
                          <button className="icon-btn del" title={t("team.delete")} aria-label={t("team.delete")} onClick={() => setRemoving(u)}>
                            <Icon name="trash" size={17} />
                          </button>
                        )}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
        {removing && users.data && (
          <DeleteMember user={removing} others={users.data.items.filter((x) => x.id !== removing.id && x.is_active)}
            onClose={() => setRemoving(null)} onDone={saved} />
        )}
      </div>
      {editing && (
        <UserForm user={editing === "new" ? undefined : editing} roles={roles.data ?? []} onClose={() => setEditing(null)} onSaved={saved} />
      )}
    </>
  );
}

type Holdings = { leads: number; tasks: number; customers: number; tickets: number };

/** Deleting a person for good: whatever they were responsible for goes to someone else first. */
function DeleteMember({ user, others, onClose, onDone }: { user: User; others: User[]; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n();
  const toast = useToast();
  const held = useApi<Holdings>(`/users/${user.id}/holdings`);
  const [to, setTo] = useState<string>("");
  const h = held.data;
  const any = !!h && h.leads + h.tasks + h.customers + h.tickets > 0;
  const must = !!h && h.leads + h.tasks > 0;
  return (
    <ConfirmDelete title={t("team.delete")} name={user.full_name} text={t("team.deleteText")} disabled={!h || (must && !to)}
      onClose={onClose}
      onConfirm={async () => {
        await api.del(`/users/${user.id}${to ? `?reassign_to=${to}` : ""}`);
        toast(t("common.deleted"));
        onDone();
      }}>
      {!h ? <Spinner /> : any && (
        <div className="del-reassign">
          <div className="small muted">{t("team.holds")}</div>
          <div className="del-holds">
            {h.leads > 0 && <span className="chip">{t("team.holds.leads", { n: h.leads })}</span>}
            {h.tasks > 0 && <span className="chip">{t("team.holds.tasks", { n: h.tasks })}</span>}
            {h.customers > 0 && <span className="chip">{t("team.holds.customers", { n: h.customers })}</span>}
            {h.tickets > 0 && <span className="chip">{t("team.holds.tickets", { n: h.tickets })}</span>}
          </div>
          <Field label={t("team.reassignTo") + (must ? " *" : "")} full>
            <select className="input" value={to} onChange={(e) => setTo(e.target.value)}>
              <option value="">{must ? t("team.reassignPick") : t("team.reassignNobody")}</option>
              {others.map((o) => <option key={o.id} value={o.id}>{o.full_name}</option>)}
            </select>
          </Field>
        </div>
      )}
    </ConfirmDelete>
  );
}
