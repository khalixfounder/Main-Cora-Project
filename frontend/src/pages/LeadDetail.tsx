import { Fragment, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { ChatCard } from "../components/chat";
import { TaskList } from "../components/tasks";
import { Badge, ErrorBox, Field, Icon, Modal, Spinner, useAction, useToast } from "../components/ui";
import { checkDeal, ContractFields, emptyContract, feeExtras, InstallFeeField, parseAmount, saveContract, type ContractDraft, type FeeDraft } from "../components/contract";
import { fmtDateTime, productLabel, regionLabel, sourceLabel, stageLabel } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { BotInfo, Lead, LeadEvent, Pipeline } from "../types";
import { LeadDeleteModal, LeadForm } from "./Leads";
import { PhoneLine } from "../components/phone";

const NOTE_KINDS = ["note", "call", "meeting", "message"] as const;

/** SMS to the lead through Eskiz / OsonSMS. Hidden while SMS is off. */
function SmsButton({ leadId, phone, onSent }: { leadId: number; phone: string | null; onSent: () => void }) {
  const { t } = useI18n();
  const status = useApi<{ enabled: boolean; provider: string | null }>("/integrations/sms/status");
  const { busy, run } = useAction();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  if (!phone || !status.data?.enabled) return null;
  // 160 Latin / 70 Cyrillic characters per SMS part
  const perPart = /[^\x00-\x7F]/.test(text) ? 70 : 160;
  const parts = Math.max(1, Math.ceil(text.length / perPart));
  const send = async () => {
    if (await run(() => api.post("/integrations/sms/send", { lead_id: leadId, text: text.trim() }), t("sms.sent"))) {
      setOpen(false); setText(""); onSent();
    }
  };
  return (
    <>
      <button className="btn sm pbx-call" onClick={() => setOpen(true)}><Icon name="send" size={14} /> {t("sms.send")}</button>
      {open && (
        <Modal title={`${t("sms.send")} · ${phone}`} onClose={() => setOpen(false)} footer={<>
          <button className="btn" onClick={() => setOpen(false)}>{t("common.cancel")}</button>
          <button className="btn primary" disabled={busy || !text.trim()} onClick={send}>{t("sms.sendNow")}</button>
        </>}>
          <textarea className="input" rows={5} maxLength={1000} autoFocus value={text} onChange={(e) => setText(e.target.value)}
            placeholder={t("sms.placeholder")} />
          <div className="sms-count">{text.length} · {t("sms.parts", { n: parts })}</div>
          {status.data.provider === "eskiz" && <p className="muted small">{t("sms.eskizNote")}</p>}
        </Modal>
      )}
    </>
  );
}

/** "1:05" from 65 seconds. */
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

/** OnlinePBX click-to-call: rings the manager's own extension, then the customer. Hidden without an extension. */
function PbxCallButton({ leadId, phone, onCalled }: { leadId: number; phone: string | null; onCalled: () => void }) {
  const { t } = useI18n();
  const me = useApi<{ enabled: boolean; extension: string | null }>("/integrations/onlinepbx/me");
  const { busy, run } = useAction();
  if (!phone || !me.data?.enabled || !me.data.extension) return null;
  return (
    <button className="btn sm pbx-call" disabled={busy} title={t("pbx.call.hint", { ext: me.data.extension })}
      onClick={async () => {
        if (await run(() => api.post("/integrations/onlinepbx/call", { lead_id: leadId }), t("pbx.calling", { ext: me.data!.extension! }))) onCalled();
      }}>
      <Icon name="phone" size={14} /> {t("pbx.call")}
    </button>
  );
}

/** Bot codes like "cash_control" or "500_1500" read as words and ranges. */
function pretty(v: string | null | undefined): string | null | undefined {
  if (!v || /^https?:/.test(v)) return v;
  return v.replace(/^(\$?\d[\d ]*)_(\d)/, "$1–$2").replace(/_/g, " ");
}

function BotCard({ bot }: { bot: BotInfo }) {
  const { t } = useI18n();
  const rows: [string, string | null | undefined][] = [
    [t("bot.system"), bot.current_system],
    [t("bot.sector"), bot.sector],
    [t("bot.city"), bot.city],
    [t("bot.budget"), bot.budget_exact_usd ? `$${bot.budget_exact_usd}` : bot.budget_usd ? `$${bot.budget_usd}` : null],
    [t("bot.package"), bot.package],
    [t("bot.modules"), bot.modules?.join(", ")],
    [t("bot.pains"), bot.pains?.join(", ")],
    [t("bot.goal"), bot.goal],
    [t("bot.urgency"), bot.urgency],
    [t("bot.decision"), bot.decision_maker],
    [t("bot.branches"), bot.branches != null ? String(bot.branches) : null],
    [t("bot.employees"), bot.employees != null ? String(bot.employees) : null],
    [t("bot.warehouses"), bot.warehouses != null ? String(bot.warehouses) : null],
    [t("bot.sku"), bot.sku_count != null ? String(bot.sku_count) : null],
    [t("bot.maturity"), bot.maturity != null ? `${bot.maturity}/100` : null],
    [t("bot.loss"), bot.annual_loss],
    [t("bot.gain"), bot.base_gain],
    [t("bot.psycho"), bot.psycho],
    [t("bot.instagram"), bot.instagram],
    [t("bot.demo"), bot.demo],
    [t("bot.manager"), bot.manager],
    [t("ticket.rating"), bot.rating ? `${"★".repeat(bot.rating)}${"☆".repeat(Math.max(0, 5 - bot.rating))}${bot.rating_reason ? ` — «${bot.rating_reason}»` : ""}` : null],
  ];
  return (
    <div className="card card-pad bot-card">
      <div className="row" style={{ gap: 10, marginBottom: 12 }}>
        <div className="integration-icon sm"><Icon name="bot" size={18} /></div>
        <h2 className="grow">{t("bot.auditTitle")}</h2>
        {bot.tier && <span className={`tier tier-${bot.tier}`}>{bot.tier}</span>}
      </div>
      {typeof bot.score === "number" && (
        <div style={{ marginBottom: 14 }}>
          <div className="row small" style={{ justifyContent: "space-between" }}>
            <span className="muted">{t("bot.score")}</span><b>{bot.score}/100</b>
          </div>
          <div className="progress thin"><div style={{ width: `${Math.max(0, Math.min(100, bot.score))}%` }} /></div>
        </div>
      )}
      <dl className="kv">
        {rows.filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{pretty(v)}</dd></Fragment>)}
      </dl>
      {bot.conversation_url && (
        <a className="btn sm" style={{ marginTop: 12 }} href={bot.conversation_url} target="_blank" rel="noreferrer">
          <Icon name="external" size={14} /> {t("bot.openChat")}
        </a>
      )}
    </div>
  );
}

export default function LeadDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { can, userName, settings } = useAuth();
  const { t } = useI18n();
  const lead = useApi<Lead>(`/leads/${id}`);
  const events = useApi<LeadEvent[]>(`/leads/${id}/events`);
  const pipelines = useApi<Pipeline[]>("/pipelines");
  const [note, setNote] = useState("");
  const [kind, setKind] = useState("call");
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [converting, setConverting] = useState(false);
  const [bizName, setBizName] = useState("");
  const { busy, run } = useAction();
  const toast = useToast();
  const cur0 = settings?.default_currency ?? "TJS";
  const [fee, setFee] = useState<FeeDraft>({ amount: "", currency: cur0 });
  const [deal, setDeal] = useState<ContractDraft>(() => emptyContract(cur0));

  if (lead.loading && !lead.data) return <Spinner />;
  if (lead.error) return <ErrorBox error={lead.error} />;
  const l = lead.data;
  if (!l) return null;

  const pipeline = pipelines.data?.find((p) => p.id === l.pipeline_id);
  const stageName = (sid: number) => pipelines.data?.flatMap((p) => p.stages).find((s) => s.id === sid)?.name;
  const stageText = (sid: number) => { const n = stageName(sid); return n ? stageLabel(n) : `#${sid}`; };
  const reload = () => { lead.reload(); events.reload(); };

  const describe = (e: LeadEvent) => {
    const p = e.payload;
    switch (e.type) {
      case "stage_changed": return `${stageText(p.from_stage_id)} → ${stageText(p.to_stage_id)}`;
      case "responsible_changed": return `${userName(p.from_user_id)} → ${userName(p.to_user_id)}`;
      case "updated": return (p.fields ?? []).join(", ");
      case "converted": return <Link to={`/installations/${p.customer_id}`}>{t("common.installation")} #{p.customer_id}</Link>;
      case "task_created": case "task_done": return p.title;
      case "created": return p.via === "cora_bot" ? `${sourceLabel(p.source)} · Cora AI` : sourceLabel(p.source);
      case "call": return [
        t(p.direction === "out" ? "pbx.out" : "pbx.in"),
        p.answered ? (p.talk != null ? mmss(p.talk) : t("pbx.answered")) : t("pbx.missed"),
        p.extension && `${t("pbx.ext")} ${p.extension}`,
      ].filter(Boolean).join(" · ");
      case "sms": return p.phone;
      case "call_started": return `${t("pbx.ext")} ${p.extension} → +${p.phone}`;
      case "bot": return [t(`botEvent.${p.event}`), p.tier && `${t("bot.tier")} ${p.tier}`, p.manager].filter(Boolean).join(" · ");
      default: return null;
    }
  };

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <div className="small"><a onClick={() => navigate("/leads")} style={{ cursor: "pointer" }}>← {t("nav.leads")}</a></div>
          <h1 style={{ marginTop: 4 }}>{l.title}</h1>
          <div className="row sub">
            <Badge tone={l.status === "won" ? "success" : l.status === "lost" ? "danger" : "info"}>
              {t(`leadStatus.${l.status}`)}
            </Badge>
            <span>{sourceLabel(l.source)}</span>
            {l.product_interest && <span className="pill">{productLabel(l.product_interest)}</span>}
          </div>
        </div>
        {l.customer_id ? (
          <Link className="btn" to={`/installations/${l.customer_id}`}>{t("lead.openInstallation")}</Link>
        ) : can("leads.convert") && can("customers.create") && (
          <button className="btn primary" onClick={() => { setBizName(l.company ?? l.title); setConverting(true); }}>{t("lead.convert")}</button>
        )}
        {can("leads.edit") && <button className="btn" onClick={() => setEditing(true)}>{t("common.edit")}</button>}
        {can("leads.delete") && (
          <button className="btn danger" onClick={() => setRemoving(true)}>
            <Icon name="trash" size={15} /> {t("common.delete")}
          </button>
        )}
      </div>

      <div className="detail-grid">
        <div className="stack">
          {can("leads.edit") && (
            <div className="card card-pad">
              <div className="row" style={{ marginBottom: 8 }}>
                {NOTE_KINDS.map((k) => (
                  <button key={k} className={`btn sm${kind === k ? " primary" : ""}`} onClick={() => setKind(k)}>{t(`noteKind.${k}`)}</button>
                ))}
              </div>
              <textarea className="input" placeholder={t("lead.note.ph")} value={note} onChange={(e) => setNote(e.target.value)} />
              <div className="row" style={{ justifyContent: "flex-end", marginTop: 8 }}>
                <button className="btn primary" disabled={busy || !note.trim()}
                  onClick={async () => { if (await run(() => api.post(`/leads/${l.id}/notes`, { text: note, kind }), t("common.saved"))) { setNote(""); reload(); } }}>
                  {t("common.add")}
                </button>
              </div>
            </div>
          )}

          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>{t("lead.history")}</h2>
            <ul className="timeline">
              {events.data?.map((e) => (
                <li key={e.id}>
                  <div>
                    <b>{e.type === "note" ? t(`noteKind.${e.payload.kind ?? "note"}`) : t(`event.${e.type}`)}</b>
                    {" "}<span className="muted">{describe(e)}</span>
                  </div>
                  <div className="when">{e.actor_id !== null ? userName(e.actor_id) : e.type === "bot" || e.payload.via === "cora_bot" ? "Cora AI" : t("common.system")} · {fmtDateTime(e.created_at)}</div>
                  {(e.type === "note" || e.type === "sms") && <div className="note">{e.payload.text}</div>}
                  {e.type === "call" && e.payload.record && <audio className="call-record" controls preload="none" src={e.payload.record} />}
                </li>
              ))}
            </ul>
          </div>

          {l.external_source === "cora_bot" && <ChatCard path={`/integrations/bot/leads/${l.id}/messages`} sendPath={can("leads.edit") ? `/integrations/bot/leads/${l.id}/send` : undefined} />}
          {can("tasks.view") && <TaskList leadId={l.id} title={t("nav.tasks")} />}
        </div>

        <div className="stack">
          {l.extra?.bot && <BotCard bot={l.extra.bot} />}
          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>{t("lead.stage")}</h2>
            {pipeline && (
              <select className="input" value={l.stage_id} disabled={!can("leads.edit") || busy}
                onChange={async (e) => { if (await run(() => api.patch(`/leads/${l.id}`, { stage_id: Number(e.target.value) }), t("event.stage_changed"))) reload(); }}>
                {pipeline.stages.map((s) => <option key={s.id} value={s.id}>{stageLabel(s.name)}</option>)}
              </select>
            )}
          </div>
          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>{t("inst.info")}</h2>
            <dl className="kv">
              <dt>{t("lead.company")}</dt><dd>{l.company ?? "—"}</dd>
              <dt>{t("lead.contact")}</dt><dd>{l.contact_name ?? "—"}</dd>
              <dt>{t("f.phone")}</dt><dd><PhoneLine phone={l.phone} /> <PbxCallButton leadId={l.id} phone={l.phone} onCalled={() => events.reload()} />
                {can("leads.edit") && <SmsButton leadId={l.id} phone={l.phone} onSent={() => events.reload()} />}</dd>
              <dt>{t("f.region")}</dt><dd>{regionLabel(l.region)}</dd>
              <dt>{t("col.responsible")}</dt><dd>{userName(l.responsible_id)}</dd>
              <dt>{t("common.createdAt")}</dt><dd>{fmtDateTime(l.created_at)}</dd>
              <dt>{t("lead.lastTouch")}</dt><dd>{fmtDateTime(l.last_touch_at)}</dd>
            </dl>
          </div>
        </div>
      </div>

      {removing && <LeadDeleteModal lead={l} onClose={() => setRemoving(false)} onDone={(gone) => { setRemoving(false); if (gone) navigate("/leads"); else reload(); }} />}
      {editing && <LeadForm lead={l} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); reload(); }} />}
      {converting && (
        <Modal wide title={t("lead.convert")} onClose={() => setConverting(false)}
          footer={
            <>
              <button className="btn" onClick={() => setConverting(false)}>{t("common.cancel")}</button>
              <button className="btn primary" disabled={busy}
                onClick={async () => {
                  const problem = checkDeal(fee, deal, t);
                  if (problem) return toast(problem, true);
                  const r = await run(() => api.post<{ customer_id: number }>(`/leads/${l.id}/convert`, {
                    business_name: bizName, install_fee: parseAmount(fee.amount), install_fee_currency: fee.currency, ...feeExtras(fee),
                  }), t("lead.converted"));
                  if (r) {
                    if (deal.has === "yes") await run(() => saveContract(r.customer_id, deal));
                    navigate(`/installations/${r.customer_id}`);
                  }
                }}>
                {t("common.create")}
              </button>
            </>
          }>
          <div className="stack">
            <Field label={t("f.businessName")}>
              <input className="input" value={bizName} onChange={(e) => setBizName(e.target.value)} />
            </Field>
            <div className="muted small">{t("lead.convert.hint")}</div>
            <InstallFeeField value={fee} onChange={setFee} />
            <ContractFields value={deal} onChange={setDeal} />
          </div>
        </Modal>
      )}
    </>
  );
}
