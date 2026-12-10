import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { noticeDialog } from "../components/dialogs";
import { Avatar } from "../components/installations";
import { Badge, Icon, Spinner, useAction } from "../components/ui";
import { fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";

export type Approval = {
  id: number; action: string; group: "money" | "settings" | "customers"; status: string;
  summary: { what?: string | null; lines?: [string, string][] };
  requester_id: number; requester_name: string | null; approver_name: string | null;
  has_receipt: boolean; error: string | null; result_id: number | null; created_at: string; decided_at: string | null;
};

const FIELD_ICON: Record<string, string> = {
  amount: "💰", months: "📅", tariff: "📦", account: "💳", from: "↗️", to: "↘️", provider: "🏦", method: "🏦", kind: "🏷",
  period: "🗓", reason: "❓", note: "📝", name: "✏️", setting: "⚙️", value: "➡️", users: "👥", fee: "🛠",
};
const STATUS_TONE: Record<string, string> = {
  pending: "warning", done: "success", rejected: "danger", failed: "danger", cancelled: "muted", expired: "muted",
  approved: "info", executing: "info",
};
const GROUP_ICON: Record<string, string> = { money: "wallet", settings: "gear", customers: "store" };

/** Mounted once: tells a staff member their change went to the owner. */
export function ApprovalNotice() {
  const { t } = useI18n();
  useEffect(() => {
    const on = (e: Event) => {
      const id = (e as CustomEvent).detail?.id;
      noticeDialog(t("apr.sentLong", { id: id ?? "" }), { title: t("apr.sentTitle"), ok: t("apr.gotIt"), icon: "shield" });
    };
    window.addEventListener("cora:approval-sent", on);
    return () => window.removeEventListener("cora:approval-sent", on);
  }, [t]);
  return null;
}

function Card({ a, owner, onDone }: { a: Approval; owner: boolean; onDone: () => void }) {
  const { t } = useI18n();
  const { busy, run } = useAction();
  const fieldLabel = (k: string) => { const key = `apr.f.${k}`; const v = t(key); return v === key ? k : v; };
  const tx = (key: string, fallback: string) => { const v = t(key); return v === key ? fallback : v; };
  const show = (k: string, v: string) =>
    k === "months" ? `${v} ${t("common.monthsShort")}` : k === "provider" ? tx(`provider.${v}`, v) : k === "method" ? tx(`provider.${v}`, tx(`exp.method.${v}`, v)) : v;
  const act = async (what: "approve" | "reject" | "cancel") => {
    const r = await run(() => api.post<Approval>(`/approvals/${a.id}/${what}`, {}));
    if (!r) return;
    onDone();
    if (r.status === "failed") noticeDialog(t("apr.failedLong", { why: r.error ?? "" }), { icon: "alert" });
  };
  return (
    <div className={`apr-card st-${a.status}`}>
      <div className="apr-head">
        <span className={`apr-ico g-${a.group}`}><Icon name={GROUP_ICON[a.group] ?? "shield"} size={18} /></span>
        <div className="grow">
          <b>{t(`apr.a.${a.action}`)}</b>
          {a.summary.what && <div className="apr-what">{a.summary.what}</div>}
        </div>
        <Badge tone={STATUS_TONE[a.status] ?? "muted"}>{t(`apr.s.${a.status}`)}</Badge>
      </div>
      {(a.summary.lines?.length ?? 0) > 0 && (
        <div className="apr-lines">
          {a.summary.lines!.map(([k, v], i) => (
            <div key={i} className={`apr-line${k === "amount" ? " big" : ""}`}>
              <span>{FIELD_ICON[k] ?? "•"} {fieldLabel(k)}</span><b>{show(k, v)}</b>
            </div>
          ))}
          {a.has_receipt && <div className="apr-line"><span>🧾 {t("apr.f.receipt")}</span><b>✓</b></div>}
        </div>
      )}
      <div className="apr-foot">
        <span className="apr-who"><Avatar name={a.requester_name ?? "?"} size={22} /> {a.requester_name} · {fmtDateTime(a.created_at)}</span>
        {a.approver_name && a.status !== "pending" && <span className="muted small">{t("apr.by", { name: a.approver_name })}</span>}
        {a.error && <span className="apr-err small">{t(`err.${a.error}`) !== `err.${a.error}` ? t(`err.${a.error}`) : a.error}</span>}
        {a.status === "pending" && (
          <div className="apr-actions">
            {owner ? (
              <>
                <button className="btn sm" disabled={busy} onClick={() => act("reject")}><Icon name="x" size={14} /> {t("apr.reject")}</button>
                <button className="btn sm primary" disabled={busy} onClick={() => act("approve")}><Icon name="check" size={14} /> {t("apr.approve")}</button>
              </>
            ) : (
              <button className="btn sm" disabled={busy} onClick={() => act("cancel")}>{t("apr.withdraw")}</button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default function ApprovalsPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  const owner = !!me?.user.is_superadmin;
  const [tab, setTab] = useState<"pending" | "done">("pending");
  const list = useApi<Approval[]>("/approvals", { status: tab });
  useEffect(() => {
    const id = setInterval(() => { if (document.visibilityState === "visible") list.reload(); }, 20_000);
    return () => clearInterval(id);
  }, [list.reload]);

  return (
    <div className="stack">
      <div className="apr-hero">
        <span className="apr-hero-ico"><Icon name="shield" size={22} /></span>
        <div className="grow">
          <h1>{t("apr.title")}</h1>
          <p>{owner ? t("apr.heroOwner") : t("apr.heroStaff")}</p>
        </div>
      </div>
      <div className="seg">
        <button className={tab === "pending" ? "on" : ""} onClick={() => setTab("pending")}>{t("apr.tabPending")}</button>
        <button className={tab === "done" ? "on" : ""} onClick={() => setTab("done")}>{t("apr.tabDone")}</button>
      </div>
      {!list.data ? <Spinner /> : list.data.length === 0 ? (
        <div className="apr-empty"><Icon name="check" size={28} /><b>{tab === "pending" ? t("apr.emptyPending") : t("apr.emptyDone")}</b></div>
      ) : (
        <div className="apr-grid">
          {list.data.map((a) => <Card key={a.id} a={a} owner={owner} onDone={list.reload} />)}
        </div>
      )}
    </div>
  );
}
