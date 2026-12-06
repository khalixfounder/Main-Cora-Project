import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { CustomerTable, InstallationForm } from "../components/installations";
import { ErrorBox, Icon, Pager, Spinner, useAction } from "../components/ui";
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

  const base = { q: dq, region, product, attached_user_id: user, archived };
  const { data, error, loading } = useApi<Page<Customer>>("/customers", {
    ...base, subscription_status: status, sort, limit: LIMIT, offset,
  });
  const counts: Record<string, number | undefined> = {
    "": useApi<Page<Customer>>("/customers", { ...base, limit: 1 }).data?.total,
    trial: useApi<Page<Customer>>("/customers", { ...base, subscription_status: "trial", limit: 1 }).data?.total,
    active: useApi<Page<Customer>>("/customers", { ...base, subscription_status: "active", limit: 1 }).data?.total,
    overdue: useApi<Page<Customer>>("/customers", { ...base, subscription_status: "overdue", limit: 1 }).data?.total,
    blocked: useApi<Page<Customer>>("/customers", { ...base, subscription_status: "blocked", limit: 1 }).data?.total,
  };
  const filtered = Boolean(q || region || product || user || archived);
  const clear = () => { setQ(""); setParams(new URLSearchParams(), { replace: true }); };

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.installations")} {counts[""] !== undefined && <span className="count-pill">{counts[""]}</span>}</h1>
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

      <div className="status-tabs">
        {(["", ...SUB_STATUSES] as string[]).map((k) => (
          <button key={k || "all"} className={`status-tab ${k || "all"}${status === k ? " on" : ""}`} onClick={() => setParam("status", k)}>
            <span className="dot" />
            <span className="name">{k ? t(`sub.${k}`) : t("common.all")}</span>
            <span className="n">{counts[k] ?? "·"}</span>
          </button>
        ))}
      </div>

      <div className="card inst-card">
        <div className="filters toolbar">
          <div className="search-box">
            <Icon name="search" size={16} />
            <input className="input" placeholder={t("inst.search")} value={q} onChange={(e) => setQ(e.target.value)} />
            {q && <button className="clear-x" onClick={() => setQ("")} aria-label="clear"><Icon name="x" size={14} /></button>}
          </div>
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
          <label className={`toggle-chip${archived ? " on" : ""}`}>
            <input type="checkbox" checked={archived} onChange={(e) => setParam("archived", e.target.checked ? "1" : "")} />
            {t("filter.archive")}
          </label>
          {filtered && <button className="btn ghost sm" onClick={clear}><Icon name="x" size={14} /> {t("filter.reset")}</button>}
        </div>
        {error && <div className="card-pad"><ErrorBox error={error} /></div>}
        {loading && !data ? <Spinner /> : data && data.items.length ? (
          <>
            <CustomerTable items={data.items} />
            <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(o) => setParam("offset", String(o))} />
          </>
        ) : (
          <div className="empty-state">
            <div className="empty-ico"><Icon name="store" size={28} /></div>
            <h3>{t("inst.empty")}</h3>
            <p>{filtered || status ? t("inst.empty.filtered") : t("inst.empty.first")}</p>
            {filtered || status
              ? <button className="btn" onClick={clear}><Icon name="x" size={14} /> {t("filter.reset")}</button>
              : can("customers.create") && <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> {t("inst.new")}</button>}
          </div>
        )}
      </div>

      {adding && <InstallationForm onClose={() => setAdding(false)} onSaved={(c) => navigate(`/installations/${c.id}`)} />}
    </>
  );
}
