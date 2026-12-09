import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Field, Icon, Modal, Spinner, useAction } from "../components/ui";
import { daysLabel, pipelineLabel, productLabel, regionLabel, sourceLabel, stageLabel } from "../format";
import { useApi, useDebounced } from "../hooks";
import { useI18n } from "../i18n";
import { ExcelButton } from "../components/excel";
import type { Board, Lead, Pipeline } from "../types";
import { PhoneActions, PhoneInput } from "../components/phone";

export function LeadForm({ lead, onClose, onSaved }: { lead?: Lead; onClose: () => void; onSaved: (l: Lead) => void }) {
  const { settings, users, me, can } = useAuth();
  const { t } = useI18n();
  const [f, setF] = useState({
    title: lead?.title ?? "",
    contact_name: lead?.contact_name ?? "",
    phone: lead?.phone ?? "",
    company: lead?.company ?? "",
    source: lead?.source ?? "call",
    region: lead?.region ?? "",
    product_interest: lead?.product_interest ?? "",
    responsible_id: lead ? String(lead.responsible_id) : "",
    note: "",
  });
  const { busy, run } = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((s) => ({ ...s, [k]: e.target.value }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = {
      title: f.title || null,
      contact_name: f.contact_name || null,
      phone: f.phone || null,
      company: f.company || null,
      source: f.source,
      region: f.region || null,
      product_interest: f.product_interest || null,
    };
    if (f.responsible_id && (!lead || Number(f.responsible_id) !== lead.responsible_id)) body.responsible_id = Number(f.responsible_id);
    if (!lead && f.note) body.note = f.note;
    if (lead && !body.title) delete body.title;
    const saved = await run(
      () => (lead ? api.patch<Lead>(`/leads/${lead.id}`, body) : api.post<Lead>("/leads", body)),
      lead ? t("common.saved") : t("lead.added"),
    );
    if (saved) onSaved(saved);
  };

  return (
    <Modal wide title={lead ? t("lead.edit") : t("lead.new")} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>{t("common.cancel")}</button><button className="btn primary" form="lead-form" disabled={busy}>{t("common.save")}</button></>}>
      <form id="lead-form" className="form-grid" onSubmit={submit}>
        <Field label={t("lead.company")}>
          <input className="input" value={f.company} onChange={set("company")} autoFocus />
        </Field>
        <Field label={t("lead.contact")}>
          <input className="input" value={f.contact_name} onChange={set("contact_name")} />
        </Field>
        <Field label={t("f.phone")}>
          <PhoneInput value={f.phone} onChange={(v) => setF((s) => ({ ...s, phone: v }))} />
        </Field>
        <Field label={t("lead.title")} hint={t("lead.title.hint")}>
          <input className="input" value={f.title} onChange={set("title")} />
        </Field>
        <Field label={t("lead.source")}>
          <select className="input" value={f.source} onChange={set("source")}>
            {(settings?.lead_sources ?? ["call", "manual"]).map((s) => <option key={s} value={s}>{sourceLabel(s)}</option>)}
          </select>
        </Field>
        <Field label={t("f.region")}>
          <select className="input" value={f.region} onChange={set("region")}>
            <option value="">—</option>
            {settings?.regions.map((r) => <option key={r} value={r}>{regionLabel(r)}</option>)}
          </select>
        </Field>
        <Field label={t("lead.interest")}>
          <select className="input" value={f.product_interest} onChange={set("product_interest")}>
            <option value="">—</option>
            {settings?.products.map((p) => <option key={p} value={p}>{productLabel(p)}</option>)}
          </select>
        </Field>
        <Field label={t("col.responsible")}>
          <select className="input" value={f.responsible_id} onChange={set("responsible_id")} disabled={!can("leads.assign")}>
            {!lead && <option value="">{t("common.me")} ({me?.user.full_name})</option>}
            {users.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        {!lead && (
          <Field label={t("lead.firstNote")} full>
            <textarea className="input" value={f.note} onChange={set("note")} placeholder={t("lead.firstNote.ph")} />
          </Field>
        )}
      </form>
    </Modal>
  );
}

/** Archive a lead or delete it for good, with its history and tasks. */
export function LeadDeleteModal({ lead, onClose, onDone }: { lead: Lead; onClose: () => void; onDone: (permanent: boolean) => void }) {
  const { t } = useI18n();
  const { busy, run } = useAction();
  const [mode, setMode] = useState<"archive" | "delete">(lead.archived_at ? "delete" : "archive");
  const go = async () => {
    const permanent = mode === "delete";
    const ok = await run(() => api.del(`/leads/${lead.id}${permanent ? "?permanent=true" : ""}`).then(() => true),
      permanent ? t("lead.deleted") : t("common.archivedToast"));
    if (ok) onDone(permanent);
  };
  return (
    <Modal title={t("lead.deleteTitle")} onClose={onClose} footer={
      <>
        <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
        <button className={`btn ${mode === "delete" ? "danger-solid" : "primary"}`} disabled={busy} onClick={go}>
          <Icon name={mode === "delete" ? "trash" : "check"} size={15} /> {mode === "delete" ? t("lead.deleteForever") : t("common.archive")}
        </button>
      </>
    }>
      <p className="del-lead-name"><b>{lead.title}</b>{lead.phone ? ` · ${lead.phone}` : ""}</p>
      <div className="del-options">
        {!lead.archived_at && (
          <label className={`del-option${mode === "archive" ? " on" : ""}`}>
            <input type="radio" checked={mode === "archive"} onChange={() => setMode("archive")} />
            <span><b>{t("common.archive")}</b><small>{t("lead.archive.hint")}</small></span>
          </label>
        )}
        <label className={`del-option danger${mode === "delete" ? " on" : ""}`}>
          <input type="radio" checked={mode === "delete"} onChange={() => setMode("delete")} />
          <span><b>{t("lead.deleteForever")}</b><small>{t("lead.delete.hint")}</small></span>
        </label>
      </div>
    </Modal>
  );
}

export default function LeadsPage() {
  const { can, users, userName } = useAuth();
  const { t } = useI18n();
  const navigate = useNavigate();
  const pipelines = useApi<Pipeline[]>("/pipelines");
  const [pipelineId, setPipelineId] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [responsible, setResponsible] = useState("");
  const [adding, setAdding] = useState(false);
  const [dragId, setDragId] = useState<number | null>(null);
  const [overStage, setOverStage] = useState<number | null>(null);
  const [removing, setRemoving] = useState<Lead | null>(null);
  const { run } = useAction();

  useEffect(() => {
    if (pipelineId === null && pipelines.data?.length) {
      setPipelineId((pipelines.data.find((p) => p.is_default) ?? pipelines.data[0]).id);
    }
  }, [pipelines.data, pipelineId]);

  const board = useApi<Board>(pipelineId ? `/pipelines/${pipelineId}/board` : null, { q: dq, responsible_id: responsible });

  // New leads from the Telegram bot show up without reloading the page.
  useEffect(() => {
    const id = setInterval(() => { if (dragId === null && document.visibilityState === "visible") board.reload(); }, 20_000);
    return () => clearInterval(id);
  }, [board.reload, dragId]);

  const drop = async (stageId: number) => {
    setOverStage(null);
    const id = dragId;
    setDragId(null);
    if (!id || !board.data) return;
    const from = board.data.columns.find((c) => c.leads.some((l) => l.id === id));
    if (!from || from.stage.id === stageId) return;
    // Optimistic move, then save.
    const lead = from.leads.find((l) => l.id === id)!;
    board.setData({
      ...board.data,
      columns: board.data.columns.map((c) =>
        c.stage.id === from.stage.id
          ? { ...c, total: c.total - 1, leads: c.leads.filter((l) => l.id !== id) }
          : c.stage.id === stageId
            ? { ...c, total: c.total + 1, leads: [{ ...lead, stage_id: stageId }, ...c.leads] }
            : c,
      ),
    });
    const ok = await run(() => api.patch(`/leads/${id}`, { stage_id: stageId }));
    if (!ok) board.reload();
  };

  if (pipelines.error) return <ErrorBox error={pipelines.error} />;

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.leads")}</h1>
        </div>
        <ExcelButton entity="leads" />
        {pipelines.data && pipelines.data.length > 1 && (
          <select className="input" style={{ width: "auto" }} value={pipelineId ?? ""} onChange={(e) => setPipelineId(Number(e.target.value))}>
            {pipelines.data.map((p) => <option key={p.id} value={p.id}>{pipelineLabel(p.name)}</option>)}
          </select>
        )}
        <input className="input" style={{ width: 220 }} placeholder={t("common.search")} value={q} onChange={(e) => setQ(e.target.value)} />
        {users.length > 0 && (
          <select className="input" style={{ width: "auto" }} value={responsible} onChange={(e) => setResponsible(e.target.value)}>
            <option value="">{t("filter.allResponsible")}</option>
            {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        )}
        {can("leads.create") && (
          <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> {t("lead.new")}</button>
        )}
      </div>

      {!board.data ? <Spinner /> : (
        <div className="board">
          {board.data.columns.map((col) => (
            <div key={col.stage.id} className={`column${overStage === col.stage.id ? " drop" : ""}`}
              onDragOver={(e) => { if (can("leads.edit")) { e.preventDefault(); setOverStage(col.stage.id); } }}
              onDragLeave={() => setOverStage(null)}
              onDrop={() => drop(col.stage.id)}>
              <div className="column-head">
                <span className="dot" style={{ background: col.stage.color ?? "var(--muted)" }} />
                {stageLabel(col.stage.name)}
                <span className="n">{col.total}</span>
              </div>
              <div className="column-body">
                {col.leads.map((l) => (
                  <div key={l.id} className="lead-card" draggable={can("leads.edit")}
                    onDragStart={() => setDragId(l.id)} onClick={() => navigate(`/leads/${l.id}`)}>
                    <div className="t">
                      {l.external_source === "cora_bot" && <span className="ai-chip" title="Cora AI">AI</span>}
                      {l.title}
                      {l.extra?.bot?.tier && <span className={`tier tier-${l.extra.bot.tier}`}>{l.extra.bot.tier}</span>}
                      {can("leads.delete") && (
                        <button className="lead-del" title={t("common.delete")} aria-label={t("common.delete")}
                          onClick={(e) => { e.stopPropagation(); setRemoving(l); }}>
                          <Icon name="trash" size={14} />
                        </button>
                      )}
                    </div>
                    <div className="m">
                      {l.phone && <span className="card-phone">{l.phone}<PhoneActions phone={l.phone} sm /></span>}
                      {l.product_interest && <span className="pill">{productLabel(l.product_interest)}</span>}
                    </div>
                    <div className="m">
                      <span>{sourceLabel(l.source)}</span>
                      {l.region && <span>{regionLabel(l.region)}</span>}
                      <span>{userName(l.responsible_id)}</span>
                    </div>
                    {l.last_touch_at && <div className="m">{t("lead.lastTouch")}: {daysLabel(l.last_touch_at)}</div>}
                  </div>
                ))}
                {col.leads.length === 0 && <div className="small muted" style={{ textAlign: "center", padding: 12 }}>{t("common.empty")}</div>}
                {col.total > col.leads.length && <div className="small muted" style={{ textAlign: "center" }}>{t("leads.more", { n: col.total - col.leads.length })}</div>}
              </div>
            </div>
          ))}
        </div>
      )}
      {pipelines.data?.length === 0 && <Empty>{t("leads.noPipeline")}</Empty>}
      {removing && (
        <LeadDeleteModal lead={removing} onClose={() => setRemoving(null)} onDone={() => { setRemoving(null); board.reload(); }} />
      )}
      {adding && <LeadForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); board.reload(); }} />}
    </>
  );
}
