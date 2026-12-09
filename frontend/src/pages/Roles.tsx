import { useEffect, useMemo, useState } from "react";
import { confirmDialog } from "../components/dialogs";
import { api } from "../api";
import { useAuth } from "../auth";
import { Avatar } from "../components/installations";
import { Field, Icon, Modal, Spinner, useAction } from "../components/ui";
import { fmtDateTime, plural, roleName, SCOPE_KEYS } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { Permission, Role } from "../types";

const MODULE_ICON: Record<string, string> = {
  users: "users", roles: "shield", audit: "list", leads: "funnel", pipelines: "trend", tasks: "check",
  customers: "store", payments: "card", tariffs: "wallet", reports: "chart", export: "download",
  settings: "gear", support: "lifebuoy",
};
const MODULE_ORDER = ["leads", "pipelines", "tasks", "customers", "payments", "tariffs", "support", "reports", "export", "users", "roles", "audit", "settings"];
/** Rights that open money, people or the whole system: shown with a warning. */
const SENSITIVE = new Set(["users.manage", "roles.manage", "settings.manage", "export.data", "payments.confirm", "audit.view", "tariffs.manage", "leads.delete", "customers.archive"]);
const HUES = ["#1d6fd1", "#7c5cff", "#12a46b", "#f59e0b", "#e5484d", "#0ea5b7", "#d946ef", "#64748b"];
const hue = (code: string) => HUES[[...code].reduce((a, c) => a + c.charCodeAt(0), 0) % HUES.length];
const SYSTEM = new Set(["admin", "manager", "sales", "call_operator", "support", "finance", "viewer"]);
const order = (m: string) => { const i = MODULE_ORDER.indexOf(m); return i < 0 ? 99 : i; };

type Draft = Record<string, string>;
type T = (k: string, v?: Record<string, string | number>) => string;
const grantsOf = (r: Role | null): Draft => Object.fromEntries((r?.permissions ?? []).map((g) => [g.code, g.scope]));

function permLabel(p: Permission, t: T) {
  const k = `perm.${p.code}`;
  const v = t(k);
  return v === k ? p.description : v;
}

function roleDesc(r: Role, t: T) {
  if (r.description) return r.description;
  const k = `role.desc.${r.code}`;
  const v = t(k);
  return v === k ? t("roles.noDesc") : v;
}

export default function RolesPage() {
  const { t } = useI18n();
  const roles = useApi<Role[]>("/roles");
  const perms = useApi<Permission[]>("/permissions");
  const [selected, setSelected] = useState<number | null>(null);
  const [creating, setCreating] = useState<null | { copyOf?: Role }>(null);

  useEffect(() => {
    if (roles.data?.length && !roles.data.some((r) => r.id === selected)) setSelected(roles.data[0].id);
  }, [roles.data, selected]);

  if (!roles.data || !perms.data) return <Spinner />;
  const role = roles.data.find((r) => r.id === selected) ?? null;
  const total = perms.data.length;
  const members = roles.data.reduce((a, r) => a + r.user_count, 0);

  return (
    <>
      <div className="page-head">
        <div className="grow"><h1>{t("roles.title")}</h1></div>
        <button className="btn primary" onClick={() => setCreating({})}><Icon name="plus" size={16} /> {t("roles.new")}</button>
      </div>

      <div className="rl-stats">
        <div className="rl-stat"><span className="sec-ico c-blue"><Icon name="shield" size={17} /></span><div><b>{roles.data.length}</b><small>{t("roles.s.roles")}</small></div></div>
        <div className="rl-stat"><span className="sec-ico c-green"><Icon name="users" size={17} /></span><div><b>{members}</b><small>{t("roles.s.members")}</small></div></div>
        <div className="rl-stat"><span className="sec-ico c-violet"><Icon name="key" size={17} /></span><div><b>{total}</b><small>{t("roles.s.perms")}</small></div></div>
        <div className="rl-stat note"><Icon name="info" size={15} /><span>{t("roles.superNote")}</span></div>
      </div>

      <div className="rl-layout">
        <aside className="rl-list card">
          {roles.data.map((r) => {
            const n = r.permissions.length;
            return (
              <button key={r.id} className={`rl-item${r.id === selected ? " on" : ""}`} onClick={() => setSelected(r.id)}>
                <span className="rl-badge" style={{ ["--c" as string]: hue(r.code) }}>{roleName(r).slice(0, 1).toUpperCase()}</span>
                <span className="rl-item-main">
                  <b>{roleName(r)} {SYSTEM.has(r.code) && <em className="rl-sys">{t("roles.system")}</em>}</b>
                  <small>{plural(r.user_count, "users.n")} · {t("roles.nPerms", { n })}</small>
                  <span className="rl-cover"><span style={{ width: `${Math.round((n / Math.max(1, total)) * 100)}%`, background: hue(r.code) }} /></span>
                </span>
              </button>
            );
          })}
        </aside>
        {role ? (
          <RoleEditor key={role.id} role={role} perms={perms.data} onSaved={roles.reload}
            onCopy={() => setCreating({ copyOf: role })}
            onDeleted={() => { setSelected(null); roles.reload(); }} />
        ) : <div className="card rl-empty">{t("roles.pick")}</div>}
      </div>

      {creating && (
        <NewRole copyOf={creating.copyOf} onClose={() => setCreating(null)}
          onCreated={async (r) => { setCreating(null); await roles.reload(); setSelected(r.id); }} />
      )}
    </>
  );
}

function NewRole({ copyOf, onClose, onCreated }: { copyOf?: Role; onClose: () => void; onCreated: (r: Role) => void }) {
  const { t } = useI18n();
  const { busy, run } = useAction();
  const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 60);
  const [f, setF] = useState({
    name: copyOf ? `${roleName(copyOf)} (${t("roles.copySuffix")})` : "",
    code: copyOf ? `${copyOf.code}_copy` : "",
    description: copyOf?.description ?? "",
  });
  const create = async () => {
    const r = await run(() => api.post<Role>("/roles", { ...f, description: f.description || null, permissions: copyOf?.permissions ?? [] }),
      t("roles.created"));
    if (r) onCreated(r);
  };
  return (
    <Modal title={copyOf ? t("roles.copyTitle", { name: roleName(copyOf) }) : t("roles.new")} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>{t("common.cancel")}</button>
        <button className="btn primary" onClick={create} disabled={busy || f.code.length < 2 || !f.name.trim()}>{t("common.create")}</button></>}>
      <div className="stack">
        <Field label={t("common.name")} required>
          <input className="input" value={f.name} autoFocus
            onChange={(e) => { const name = e.target.value; setF((s) => ({ ...s, name, code: !s.code || s.code === slug(s.name) ? slug(name) : s.code })); }} />
        </Field>
        <Field label={t("roles.code")} required hint={t("roles.code.hint")}>
          <input className="input mono" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "") })} />
        </Field>
        <Field label={t("roles.desc")}>
          <textarea className="input" rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
        </Field>
        {copyOf && <div className="sec-note"><Icon name="copy" size={13} /> {t("roles.copyNote", { n: copyOf.permissions.length })}</div>}
      </div>
    </Modal>
  );
}

function RoleEditor({ role, perms, onSaved, onCopy, onDeleted }: {
  role: Role; perms: Permission[]; onSaved: () => Promise<void> | void; onCopy: () => void; onDeleted: () => void;
}) {
  const { t } = useI18n();
  const { busy, run } = useAction();
  const [tab, setTab] = useState<"perms" | "people">("perms");
  const saved = useMemo(() => grantsOf(role), [role]);
  const [draft, setDraft] = useState<Draft>(saved);
  const [q, setQ] = useState("");
  const [editing, setEditing] = useState(false);
  const [meta, setMeta] = useState({ name: roleName(role), description: role.description ?? "" });
  useEffect(() => setDraft(saved), [saved]);

  const groups = useMemo(() => {
    const g: Record<string, Permission[]> = {};
    const needle = q.trim().toLowerCase();
    for (const p of perms) {
      if (needle && !permLabel(p, t).toLowerCase().includes(needle) && !p.code.includes(needle)
        && !t(`module.${p.module}`).toLowerCase().includes(needle)) continue;
      (g[p.module] ??= []).push(p);
    }
    return Object.entries(g).sort(([a], [b]) => order(a) - order(b));
  }, [perms, q, t]);

  const changes = useMemo(() => {
    const keys = new Set([...Object.keys(draft), ...Object.keys(saved)]);
    return [...keys].filter((k) => (draft[k] || "") !== (saved[k] || "")).length;
  }, [draft, saved]);
  const granted = perms.filter((p) => draft[p.code]).length;
  const modules = new Set(perms.filter((p) => draft[p.code]).map((p) => p.module)).size;
  const risky = perms.filter((p) => draft[p.code] && SENSITIVE.has(p.code)).length;

  const set = (code: string, scope: string) => setDraft((d) => ({ ...d, [code]: scope }));
  const setMany = (list: Permission[], scope: string) => setDraft((d) => ({ ...d, ...Object.fromEntries(list.map((p) => [p.code, scope])) }));
  const preset = (kind: "all" | "view" | "none") => setDraft(Object.fromEntries(perms.map((p) => [p.code,
    kind === "all" ? "all" : kind === "view" && /\.view$/.test(p.code) ? "all" : ""])));

  const save = async () => {
    const grants = Object.entries(draft).filter(([, s]) => s).map(([code, scope]) => ({ code, scope }));
    if (await run(() => api.put(`/roles/${role.id}/permissions`, grants), t("roles.saved"))) await onSaved();
  };
  const saveMeta = async () => {
    const body = { name: meta.name.trim(), description: meta.description.trim() || null };
    if (await run(() => api.patch(`/roles/${role.id}`, body), t("common.saved"))) { setEditing(false); await onSaved(); }
  };
  const remove = async () => {
    const msg = role.user_count ? t("roles.deleteConfirmUsers", { name: roleName(role), n: role.user_count }) : t("roles.deleteConfirm", { name: roleName(role) });
    if (!(await confirmDialog(msg))) return;
    const ok = await run(async () => { await api.del(`/roles/${role.id}${role.user_count ? "?force=true" : ""}`); return true; }, t("common.deleted"));
    if (ok) onDeleted();
  };

  return (
    <section className="rl-editor">
      <div className="card rl-hero" style={{ ["--c" as string]: hue(role.code) }}>
        <span className="rl-hero-badge">{roleName(role).slice(0, 1).toUpperCase()}</span>
        <div className="rl-hero-main">
          {editing ? (
            <div className="rl-meta-edit">
              <input className="input" value={meta.name} onChange={(e) => setMeta({ ...meta, name: e.target.value })} autoFocus />
              <input className="input" value={meta.description} placeholder={t("roles.desc")} onChange={(e) => setMeta({ ...meta, description: e.target.value })} />
              <div className="row" style={{ gap: 8 }}>
                <button className="btn primary sm" disabled={busy || !meta.name.trim()} onClick={saveMeta}>{t("common.save")}</button>
                <button className="btn sm" onClick={() => { setEditing(false); setMeta({ name: roleName(role), description: role.description ?? "" }); }}>{t("common.cancel")}</button>
              </div>
            </div>
          ) : (
            <>
              <h2>{roleName(role)} <button className="rl-edit" title={t("roles.rename")} onClick={() => setEditing(true)}><Icon name="file" size={13} /> {t("roles.rename")}</button></h2>
              <p>{roleDesc(role, t)}</p>
              <div className="rl-chips">
                <span><Icon name="key" size={13} /> {t("roles.nPerms", { n: granted })}</span>
                <span><Icon name="list" size={13} /> {t("roles.nModules", { n: modules })}</span>
                <span><Icon name="users" size={13} /> {plural(role.user_count, "users.n")}</span>
                {risky > 0 && <span className="warn"><Icon name="alert" size={13} /> {t("roles.nRisky", { n: risky })}</span>}
                <span className="mono">{role.code}</span>
              </div>
            </>
          )}
        </div>
        <div className="rl-hero-actions">
          <button className="btn sm" onClick={onCopy}><Icon name="copy" size={14} /> {t("roles.copy")}</button>
          <button className="btn danger sm" onClick={remove} disabled={busy}><Icon name="trash" size={14} /> {t("common.delete")}</button>
        </div>
      </div>

      <div className="rl-tabs">
        <button className={tab === "perms" ? "on" : ""} onClick={() => setTab("perms")}><Icon name="key" size={14} /> {t("roles.tab.perms")}</button>
        <button className={tab === "people" ? "on" : ""} onClick={() => setTab("people")}><Icon name="users" size={14} /> {t("roles.tab.people")} <em>{role.user_count}</em></button>
      </div>

      {tab === "people" ? <Members role={role} onChanged={onSaved} /> : (
        <>
          <div className="rl-tools">
            <div className="rl-search"><Icon name="search" size={15} /><input value={q} placeholder={t("roles.search")} onChange={(e) => setQ(e.target.value)} /></div>
            <div className="rl-presets">
              <button className="btn sm" onClick={() => preset("view")}>{t("roles.preset.view")}</button>
              <button className="btn sm" onClick={() => preset("all")}>{t("roles.preset.all")}</button>
              <button className="btn sm ghost" onClick={() => preset("none")}>{t("roles.preset.none")}</button>
            </div>
          </div>
          <div className="rl-legend">
            {["", ...SCOPE_KEYS].map((k) => (
              <span key={k}><i className={`sc-${k || "none"}`} /> <b>{k ? t(`scope.${k}`) : t("scope.none")}</b> {t(`roles.scopeHelp.${k || "none"}`)}</span>
            ))}
          </div>
          <div className="rl-modules">
            {groups.map(([mod, list]) => {
              const on = list.filter((p) => draft[p.code]).length;
              return (
                <div key={mod} className={`card rl-mod${on ? " has" : ""}`}>
                  <div className="rl-mod-head">
                    <span className="rl-mod-ico"><Icon name={MODULE_ICON[mod] ?? "list"} size={16} /></span>
                    <b>{t(`module.${mod}`)}</b>
                    <span className="rl-mod-count">{on}/{list.length}</span>
                    <label className="switch" title={t("roles.moduleAll")}>
                      <input type="checkbox" checked={on === list.length} onChange={(e) => setMany(list, e.target.checked ? "all" : "")} />
                      <span />
                    </label>
                  </div>
                  {list.map((p) => {
                    const v = draft[p.code] ?? "";
                    const dirty = v !== (saved[p.code] ?? "");
                    return (
                      <div key={p.code} className={`rl-perm${dirty ? " dirty" : ""}${v ? " on" : ""}`}>
                        <div className="rl-perm-text">
                          <b>{permLabel(p, t)} {SENSITIVE.has(p.code) && <em className="rl-risk" title={t("roles.riskHint")}><Icon name="alert" size={11} /> {t("roles.risk")}</em>}</b>
                          <small className="mono">{p.code}</small>
                        </div>
                        <div className="rl-seg" role="radiogroup" aria-label={permLabel(p, t)}>
                          {["", ...SCOPE_KEYS].map((k) => (
                            <button key={k} type="button" role="radio" aria-checked={v === k} className={`sc-${k || "none"}${v === k ? " on" : ""}`}
                              title={t(`roles.scopeHelp.${k || "none"}`)} onClick={() => set(p.code, k)}>
                              {k ? t(`scope.${k}`) : t("scope.none")}
                            </button>
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              );
            })}
            {groups.length === 0 && <div className="card rl-empty">{t("roles.nothing")}</div>}
          </div>
          {changes > 0 && (
            <div className="rl-savebar">
              <span><Icon name="info" size={15} /> {t("roles.unsaved", { n: changes })}</span>
              <button className="btn" onClick={() => setDraft(saved)} disabled={busy}>{t("roles.discard")}</button>
              <button className="btn primary" onClick={save} disabled={busy}><Icon name="check" size={14} /> {t("common.save")}</button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

function Members({ role, onChanged }: { role: Role; onChanged: () => Promise<void> | void }) {
  const { t } = useI18n();
  const { users, reloadUsers } = useAuth();
  const { busy, run } = useAction();
  const [pick, setPick] = useState("");
  const inRole = users.filter((u) => u.role_ids?.includes(role.id));
  const others = users.filter((u) => u.is_active && !u.role_ids?.includes(role.id));

  const change = async (userId: number, add: boolean) => {
    const u = users.find((x) => x.id === userId);
    if (!u) return;
    const ids = add ? [...(u.role_ids ?? []), role.id] : (u.role_ids ?? []).filter((x) => x !== role.id);
    const ok = await run(async () => { await api.put(`/users/${userId}/roles`, { role_ids: ids }); return true; },
      add ? t("roles.memberAdded") : t("roles.memberRemoved"));
    if (ok) { setPick(""); await reloadUsers(); await onChanged(); }
  };

  return (
    <div className="card rl-people">
      <div className="rl-add">
        <select className="input" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">{t("roles.addMember")}</option>
          {others.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
        </select>
        <button className="btn primary" disabled={!pick || busy} onClick={() => change(Number(pick), true)}><Icon name="plus" size={14} /> {t("roles.add")}</button>
      </div>
      {inRole.length === 0 ? <div className="rl-empty">{t("roles.noMembers")}</div> : inRole.map((u) => (
        <div key={u.id} className="rl-person">
          <Avatar name={u.full_name} size={36} />
          <div className="grow">
            <b>{u.full_name} {!u.is_active && <em className="rl-sys">{t("roles.inactive")}</em>}</b>
            <small>{u.email ?? u.phone ?? "—"} · {u.last_login_at ? t("roles.lastSeen", { d: fmtDateTime(u.last_login_at) }) : t("roles.neverSeen")}</small>
          </div>
          <button className="btn ghost sm" disabled={busy} onClick={() => change(u.id, false)}><Icon name="x" size={13} /> {t("roles.removeMember")}</button>
        </div>
      ))}
    </div>
  );
}
