import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Empty, Field, Icon, Modal, Spinner, useAction } from "../components/ui";
import { plural, SCOPE_KEYS } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { Permission, Role } from "../types";


export default function RolesPage() {
  const { t } = useI18n();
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
    if (await run(() => api.put(`/roles/${role.id}/permissions`, grants), t("roles.saved"))) roles.reload();
  };

  const create = async () => {
    const r = await run(() => api.post<Role>("/roles", newRole), t("roles.created"));
    if (r) {
      setCreating(false);
      setNewRole({ code: "", name: "" });
      await roles.reload();
      setSelected(r.id);
    }
  };

  const remove = async () => {
    if (!role || !window.confirm(t("roles.deleteConfirm", { name: role.name }))) return;
    const ok = await run(() => api.del(`/roles/${role.id}${role.user_count ? "?force=true" : ""}`).then(() => true), t("common.deleted"));
    if (ok) { setSelected(null); roles.reload(); }
  };

  if (!roles.data || !perms.data) return <Spinner />;

  return (
    <>
      <div className="page-head">
        <div className="grow"><h1>{t("roles.title")}</h1><div className="sub">{t("roles.sub")}</div></div>
        <button className="btn primary" onClick={() => setCreating(true)}><Icon name="plus" size={16} /> {t("roles.new")}</button>
      </div>
      <div className="grid" style={{ gridTemplateColumns: "260px 1fr" }}>
        <div className="card" style={{ alignSelf: "start" }}>
          {roles.data.map((r) => (
            <div key={r.id} onClick={() => setSelected(r.id)}
              style={{ padding: "12px 16px", cursor: "pointer", borderBottom: "1px solid var(--border)", background: r.id === selected ? "var(--accent-50)" : undefined }}>
              <div style={{ fontWeight: 600 }}>{r.name}</div>
              <div className="small muted">{r.code} · {plural(r.user_count, "users.n")}</div>
            </div>
          ))}
        </div>
        {!role ? <Empty>{t("roles.pick")}</Empty> : (
          <div className="card">
            <div className="card-head">
              <h2 className="grow">{role.name}</h2>
              <button className="btn danger sm" onClick={remove} disabled={busy}>{t("common.delete")}</button>
              <button className="btn primary" onClick={save} disabled={busy}>{t("common.save")}</button>
            </div>
            <div className="table-wrap">
            <table className="table">
              <thead><tr><th>{t("roles.permission")}</th><th style={{ width: 200 }}>{t("roles.scope")}</th></tr></thead>
              <tbody>
                {Object.entries(grouped).map(([mod, list]) => (
                  <Fragment key={mod}>
                    <tr><td colSpan={2} style={{ background: "var(--bg)", fontWeight: 700 }}>{t(`module.${mod}`)}</td></tr>
                    {list.map((p) => (
                      <tr key={p.code}>
                        <td>{t(`perm.${p.code}`) === `perm.${p.code}` ? p.description : t(`perm.${p.code}`)}<div className="small muted">{p.code}</div></td>
                        <td>
                          <select className="input" value={draft[p.code] ?? ""} onChange={(e) => setDraft((d) => ({ ...d, [p.code]: e.target.value }))}>
                            <option value="">— {t("scope.none")} —</option>
                            {SCOPE_KEYS.map((k) => <option key={k} value={k}>{t(`scope.${k}`)}</option>)}
                          </select>
                        </td>
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
            </div>
          </div>
        )}
      </div>
      {creating && (
        <Modal title={t("roles.new")} onClose={() => setCreating(false)}
          footer={<><button className="btn" onClick={() => setCreating(false)}>{t("common.cancel")}</button><button className="btn primary" onClick={create} disabled={busy || !newRole.code || !newRole.name}>{t("common.create")}</button></>}>
          <div className="stack">
            <Field label={t("common.name")} required><input className="input" value={newRole.name} onChange={(e) => setNewRole({ ...newRole, name: e.target.value })} autoFocus /></Field>
            <Field label={t("roles.code")} required hint={t("roles.code.hint")}>
              <input className="input" value={newRole.code} onChange={(e) => setNewRole({ ...newRole, code: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "") })} />
            </Field>
          </div>
        </Modal>
      )}
    </>
  );
}
