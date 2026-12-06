import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { TaskList } from "../components/tasks";
import { Badge, ErrorBox, Field, Modal, Spinner, useAction } from "../components/ui";
import { EVENT_LABELS, fmtDateTime, SOURCES } from "../format";
import { useApi } from "../hooks";
import type { Lead, LeadEvent, Pipeline } from "../types";
import { LeadForm } from "./Leads";

const NOTE_KINDS: Record<string, string> = { note: "Izoh", call: "Qo'ng'iroq", meeting: "Uchrashuv", message: "Xabar" };

export default function LeadDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { can, userName } = useAuth();
  const lead = useApi<Lead>(`/leads/${id}`);
  const events = useApi<LeadEvent[]>(`/leads/${id}/events`);
  const pipelines = useApi<Pipeline[]>("/pipelines");
  const [note, setNote] = useState("");
  const [kind, setKind] = useState("call");
  const [editing, setEditing] = useState(false);
  const [converting, setConverting] = useState(false);
  const [bizName, setBizName] = useState("");
  const { busy, run } = useAction();

  if (lead.loading && !lead.data) return <Spinner />;
  if (lead.error) return <ErrorBox error={lead.error} />;
  const l = lead.data;
  if (!l) return null;

  const pipeline = pipelines.data?.find((p) => p.id === l.pipeline_id);
  const stageName = (sid: number) => pipelines.data?.flatMap((p) => p.stages).find((s) => s.id === sid)?.name ?? `#${sid}`;
  const reload = () => { lead.reload(); events.reload(); };

  const describe = (e: LeadEvent) => {
    const p = e.payload;
    switch (e.type) {
      case "stage_changed": return `${stageName(p.from_stage_id)} → ${stageName(p.to_stage_id)}`;
      case "responsible_changed": return `${userName(p.from_user_id)} → ${userName(p.to_user_id)}`;
      case "updated": return (p.fields ?? []).join(", ");
      case "converted": return <Link to={`/installations/${p.customer_id}`}>Ustanovka #{p.customer_id}</Link>;
      case "task_created": case "task_done": return p.title;
      case "created": return SOURCES[p.source] ?? p.source;
      default: return null;
    }
  };

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <div className="small"><a onClick={() => navigate("/leads")} style={{ cursor: "pointer" }}>← Lidlar</a></div>
          <h1 style={{ marginTop: 4 }}>{l.title}</h1>
          <div className="row sub">
            <Badge tone={l.status === "won" ? "success" : l.status === "lost" ? "danger" : "info"}>
              {l.status === "won" ? "Sotildi" : l.status === "lost" ? "Rad etildi" : "Ochiq"}
            </Badge>
            <span>{SOURCES[l.source] ?? l.source}</span>
            {l.product_interest && <span className="pill">{l.product_interest}</span>}
          </div>
        </div>
        {l.customer_id ? (
          <Link className="btn" to={`/installations/${l.customer_id}`}>Ustanovkani ochish</Link>
        ) : can("leads.convert") && can("customers.create") && (
          <button className="btn primary" onClick={() => { setBizName(l.company ?? l.title); setConverting(true); }}>Ustanovkaga aylantirish</button>
        )}
        {can("leads.edit") && <button className="btn" onClick={() => setEditing(true)}>Tahrirlash</button>}
        {can("leads.delete") && !l.archived_at && (
          <button className="btn ghost" disabled={busy}
            onClick={async () => { if (window.confirm("Lidni arxivlaysizmi?") && (await run(() => api.del(`/leads/${l.id}`).then(() => true), "Arxivlandi"))) navigate("/leads"); }}>
            Arxivlash
          </button>
        )}
      </div>

      <div className="detail-grid">
        <div className="stack">
          {can("leads.edit") && (
            <div className="card card-pad">
              <div className="row" style={{ marginBottom: 8 }}>
                {Object.entries(NOTE_KINDS).map(([k, v]) => (
                  <button key={k} className={`btn sm${kind === k ? " primary" : ""}`} onClick={() => setKind(k)}>{v}</button>
                ))}
              </div>
              <textarea className="input" placeholder="Nima bo'ldi? Natija, kelishuv, keyingi qadam…" value={note} onChange={(e) => setNote(e.target.value)} />
              <div className="row" style={{ justifyContent: "flex-end", marginTop: 8 }}>
                <button className="btn primary" disabled={busy || !note.trim()}
                  onClick={async () => { if (await run(() => api.post(`/leads/${l.id}/notes`, { text: note, kind }), "Saqlandi")) { setNote(""); reload(); } }}>
                  Qo'shish
                </button>
              </div>
            </div>
          )}

          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>Tarix</h2>
            <ul className="timeline">
              {events.data?.map((e) => (
                <li key={e.id}>
                  <div>
                    <b>{e.type === "note" ? NOTE_KINDS[e.payload.kind] ?? "Izoh" : EVENT_LABELS[e.type] ?? e.type}</b>
                    {" "}<span className="muted">{describe(e)}</span>
                  </div>
                  <div className="when">{userName(e.actor_id)} · {fmtDateTime(e.created_at)}</div>
                  {e.type === "note" && <div className="note">{e.payload.text}</div>}
                </li>
              ))}
            </ul>
          </div>

          {can("tasks.view") && <TaskList leadId={l.id} title="Vazifalar" />}
        </div>

        <div className="stack">
          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>Bosqich</h2>
            {pipeline && (
              <select className="input" value={l.stage_id} disabled={!can("leads.edit") || busy}
                onChange={async (e) => { if (await run(() => api.patch(`/leads/${l.id}`, { stage_id: Number(e.target.value) }), "Bosqich o'zgardi")) reload(); }}>
                {pipeline.stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            )}
          </div>
          <div className="card card-pad">
            <h2 style={{ marginBottom: 14 }}>Ma'lumotlar</h2>
            <dl className="kv">
              <dt>Kompaniya</dt><dd>{l.company ?? "—"}</dd>
              <dt>Kontakt</dt><dd>{l.contact_name ?? "—"}</dd>
              <dt>Telefon</dt><dd>{l.phone ? <a href={`tel:${l.phone}`}>{l.phone}</a> : "—"}</dd>
              <dt>Viloyat</dt><dd>{l.region ?? "—"}</dd>
              <dt>Mas'ul</dt><dd>{userName(l.responsible_id)}</dd>
              <dt>Yaratilgan</dt><dd>{fmtDateTime(l.created_at)}</dd>
              <dt>Oxirgi aloqa</dt><dd>{fmtDateTime(l.last_touch_at)}</dd>
            </dl>
          </div>
        </div>
      </div>

      {editing && <LeadForm lead={l} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); reload(); }} />}
      {converting && (
        <Modal title="Ustanovkaga aylantirish" onClose={() => setConverting(false)}
          footer={
            <>
              <button className="btn" onClick={() => setConverting(false)}>Bekor qilish</button>
              <button className="btn primary" disabled={busy}
                onClick={async () => {
                  const r = await run(() => api.post<{ customer_id: number }>(`/leads/${l.id}/convert`, { business_name: bizName }), "Ustanovka yaratildi, sinov muddati boshlandi");
                  if (r) navigate(`/installations/${r.customer_id}`);
                }}>
                Yaratish
              </button>
            </>
          }>
          <div className="stack">
            <Field label="Biznes nomi">
              <input className="input" value={bizName} onChange={(e) => setBizName(e.target.value)} />
            </Field>
            <div className="muted small">Kontakt, telefon, viloyat va mahsulot lid kartochkasidan olinadi. Bugundan sinov muddati boshlanadi.</div>
          </div>
        </Modal>
      )}
    </>
  );
}
