import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { CustomerTable, InstallationForm } from "../components/installations";
import { Empty, ErrorBox, Icon, Pager, Spinner, useAction } from "../components/ui";
import { SUB_STATUSES } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import type { Customer, Page } from "../types";

const LIMIT = 50;

export default function InstallationsPage() {
  const { can, settings, users } = useAuth();
  const { t } = useI18n();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const dq = useDebounced(q);
  const [adding, setAdding] = useState(false);
  const navigate = useNavigate();
  const { run } = useAction();

  const status = params.get("status") ?? "";
  const region = params.get("region") ?? "";
  const product = params.get("product") ?? "";
  const user = params.get("user") ?? "";
  const archived = params.get("archived") === "1";
  const sort = params.get("sort") ?? "created_desc";
  const offset = Number(params.get("offset") ?? 0);

  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "offset") next.delete("offset");
    setParams(next, { replace: true });
  };

  const { data, error, loading } = useApi<Page<Customer>>("/customers", {
    q: dq, subscription_status: status, region, product, attached_user_id: user,
    archived, sort, limit: LIMIT, offset,
  });

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.installations")}</h1>
          <div className="sub">{t("inst.sub")}</div>
        </div>
        {can("export.data") && (
          <button className="btn" onClick={() => run(() => api.download("/export/customers.csv", "installations.csv"))}>
            <Icon name="download" size={16} /> {t("common.export")}
          </button>
        )}
        {can("customers.create") && (
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Icon name="plus" size={16} /> {t("inst.new")}
          </button>
        )}
      </div>

      <div className="card">
        <div className="filters">
          <input className="input search" placeholder={t("inst.search")} value={q} onChange={(e) => setQ(e.target.value)} />
          <select className="input" value={status} onChange={(e) => setParam("status", e.target.value)}>
            <option value="">{t("filter.allStatuses")}</option>
            {SUB_STATUSES.map((k) => <option key={k} value={k}>{t(`sub.${k}`)}</option>)}
          </select>
          <select className="input" value={region} onChange={(e) => setParam("region", e.target.value)}>
            <option value="">{t("filter.allRegions")}</option>
            {settings?.regions.map((r) => <option key={r}>{r}</option>)}
          </select>
          <select className="input" value={product} onChange={(e) => setParam("product", e.target.value)}>
            <option value="">{t("filter.allProducts")}</option>
            {settings?.products.map((p) => <option key={p}>{p}</option>)}
          </select>
          {users.length > 0 && (
            <select className="input" value={user} onChange={(e) => setParam("user", e.target.value)}>
              <option value="">{t("filter.allUsers")}</option>
              {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
            </select>
          )}
          <select className="input" value={sort} onChange={(e) => setParam("sort", e.target.value)}>
            <option value="created_desc">{t("sort.newest")}</option>
            <option value="next_payment">{t("sort.nextPayment")}</option>
            <option value="name">{t("sort.name")}</option>
          </select>
          <label className="check">
            <input type="checkbox" checked={archived} onChange={(e) => setParam("archived", e.target.checked ? "1" : "")} />
            {t("filter.archive")}
          </label>
        </div>
        {error && <div className="card-pad"><ErrorBox error={error} /></div>}
        {loading && !data ? <Spinner /> : data && data.items.length ? (
          <>
            <CustomerTable items={data.items} />
            <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(o) => setParam("offset", String(o))} />
          </>
        ) : (
          <Empty>{t("inst.empty")}</Empty>
        )}
      </div>

      {adding && <InstallationForm onClose={() => setAdding(false)} onSaved={(c) => navigate(`/installations/${c.id}`)} />}
    </>
  );
}
