import { useState } from "react";
import { useAuth } from "../auth";
import { Empty, Pager, Spinner } from "../components/ui";
import { auditLabel, fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { AuditRow, Page } from "../types";

const LIMIT = 50;

function short(v: Record<string, unknown> | null): string {
  if (!v) return "";
  return Object.entries(v)
    .slice(0, 4)
    .map(([k, x]) => `${k}: ${typeof x === "object" ? JSON.stringify(x) : String(x)}`)
    .join(" · ");
}

export default function AuditPage() {
  const { userName, users } = useAuth();
  const { t } = useI18n();
  const [offset, setOffset] = useState(0);
  const [actor, setActor] = useState("");
  const [entity, setEntity] = useState("");
  const { data, loading } = useApi<Page<AuditRow>>("/audit", { actor_id: actor, entity_type: entity, limit: LIMIT, offset });

  return (
    <>
      <div className="page-head">
        <div className="grow"><h1>{t("nav.audit")}</h1><div className="sub">{t("audit.sub")}</div></div>
      </div>
      <div className="card">
        <div className="filters">
          <select className="input" value={actor} onChange={(e) => { setActor(e.target.value); setOffset(0); }}>
            <option value="">{t("filter.allUsers")}</option>
            {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
          <select className="input" value={entity} onChange={(e) => { setEntity(e.target.value); setOffset(0); }}>
            <option value="">{t("audit.allObjects")}</option>
            {["customers", "payments", "leads", "tasks", "users", "roles", "tariffs", "system_settings"].map((k) => (
              <option key={k} value={k}>{t(`entity.${k}`)}</option>
            ))}
          </select>
        </div>
        {loading && !data ? <Spinner /> : data && data.items.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>{t("audit.time")}</th><th>{t("audit.actor")}</th><th>{t("audit.action")}</th><th>{t("audit.object")}</th><th>{t("audit.change")}</th></tr></thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.id}>
                    <td className="nowrap">{fmtDateTime(r.created_at)}</td>
                    <td>{r.actor_id ? userName(r.actor_id) : t("common.system")}</td>
                    <td>{auditLabel(r.action)}<div className="small muted"><code>{r.action}</code></div></td>
                    <td className="nowrap">{r.entity_type ? `${t(`entity.${r.entity_type}`)} #${r.entity_id}` : "—"}</td>
                    <td className="small" style={{ maxWidth: 420 }}>
                      {r.before && <div className="muted">{short(r.before)}</div>}
                      {r.after && <div>{short(r.after)}</div>}
                      {!r.before && !r.after && Object.keys(r.meta).length > 0 && <div className="muted">{short(r.meta)}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager total={data.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </div>
        ) : <Empty>{t("audit.empty")}</Empty>}
      </div>
    </>
  );
}
