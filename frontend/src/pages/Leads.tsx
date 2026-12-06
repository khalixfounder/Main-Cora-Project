import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Field, Icon, Modal, Spinner, useAction } from "../components/ui";
import { daysLabel, SOURCES } from "../format";
import { useApi, useDebounced } from "../hooks";
import type { Board, Lead, Pipeline } from "../types";

export function LeadForm({ lead, onClose, onSaved }: { lead?: Lead; onClose: () => void; onSaved: (l: Lead) => void }) {
  const { settings, users, me, can } = useAuth();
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
      lead ? "Saqlandi" : "Lid qo'shildi",
    );
    if (saved) onSaved(saved);
  };

  return (
    <Modal wide title={lead ? "Lidni tahrirlash" : "Yangi lid"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Bekor qilish</button><button className="btn primary" form="lead-form" disabled={busy}>Saqlash</button></>}>
      <form id="lead-form" className="form-grid" onSubmit={submit}>
        <Field label="Kompaniya / do'kon">
          <input className="input" value={f.company} onChange={set("company")} autoFocus />
        </Field>
        <Field label="Kontakt shaxs">
          <input className="input" value={f.contact_name} onChange={set("contact_name")} />
        </Field>
        <Field label="Telefon">
          <input className="input" value={f.phone} onChange={set("phone")} placeholder="+998…" />
        </Field>
        <Field label="Sarlavha" hint="Bo'sh bo'lsa, kompaniya nomi olinadi">
          <input className="input" value={f.title} onChange={set("title")} />
        </Field>
        <Field label="Manba">
          <select className="input" value={f.source} onChange={set("source")}>
            {(settings?.lead_sources ?? Object.keys(SOURCES)).map((s) => <option key={s} value={s}>{SOURCES[s] ?? s}</option>)}
          </select>
        </Field>
        <Field label="Viloyat">
          <select className="input" value={f.region} onChange={set("region")}>
            <option value="">—</option>
            {settings?.regions.map((r) => <option key={r}>{r}</option>)}
          </select>
        </Field>
        <Field label="Qiziqish (mahsulot)">
          <select className="input" value={f.product_interest} onChange={set("product_interest")}>
            <option value="">—</option>
            {settings?.products.map((p) => <option key={p}>{p}</option>)}
          </select>
        </Field>
        <Field label="Mas'ul">
          <select className="input" value={f.responsible_id} onChange={set("responsible_id")} disabled={!can("leads.assign")}>
            {!lead && <option value="">Men ({me?.user.full_name})</option>}
            {users.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        </Field>
        {!lead && (
          <Field label="Birinchi izoh" full>
            <textarea className="input" value={f.note} onChange={set("note")} placeholder="Nima so'radi, qachon qayta bog'lanish kerak…" />
          </Field>
        )}
      </form>
    </Modal>
  );
}

export default function LeadsPage() {
  const { can, users, userName } = useAuth();
  const navigate = useNavigate();
  const pipelines = useApi<Pipeline[]>("/pipelines");
  const [pipelineId, setPipelineId] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const [responsible, setResponsible] = useState("");
  const [adding, setAdding] = useState(false);
  const [dragId, setDragId] = useState<number | null>(null);
  const [overStage, setOverStage] = useState<number | null>(null);
  const { run } = useAction();

  useEffect(() => {
    if (pipelineId === null && pipelines.data?.length) {
      setPipelineId((pipelines.data.find((p) => p.is_default) ?? pipelines.data[0]).id);
    }
  }, [pipelines.data, pipelineId]);

  const board = useApi<Board>(pipelineId ? `/pipelines/${pipelineId}/board` : null, { q: dq, responsible_id: responsible });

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
          <h1>Lidlar</h1>
          <div className="sub">Kartochkani bosqichdan bosqichga sudrab o'tkazing</div>
        </div>
        {pipelines.data && pipelines.data.length > 1 && (
          <select className="input" style={{ width: "auto" }} value={pipelineId ?? ""} onChange={(e) => setPipelineId(Number(e.target.value))}>
            {pipelines.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        )}
        <input className="input" style={{ width: 220 }} placeholder="Qidirish…" value={q} onChange={(e) => setQ(e.target.value)} />
        {users.length > 0 && (
          <select className="input" style={{ width: "auto" }} value={responsible} onChange={(e) => setResponsible(e.target.value)}>
            <option value="">Barcha mas'ullar</option>
            {users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
          </select>
        )}
        {can("leads.create") && (
          <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={16} /> Yangi lid</button>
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
                {col.stage.name}
                <span className="n">{col.total}</span>
              </div>
              <div className="column-body">
                {col.leads.map((l) => (
                  <div key={l.id} className="lead-card" draggable={can("leads.edit")}
                    onDragStart={() => setDragId(l.id)} onClick={() => navigate(`/leads/${l.id}`)}>
                    <div className="t">{l.title}</div>
                    <div className="m">
                      {l.phone && <span>{l.phone}</span>}
                      {l.product_interest && <span className="pill">{l.product_interest}</span>}
                    </div>
                    <div className="m">
                      <span>{SOURCES[l.source] ?? l.source}</span>
                      {l.region && <span>{l.region}</span>}
                      <span>{userName(l.responsible_id)}</span>
                    </div>
                    {l.last_touch_at && <div className="m">Oxirgi aloqa: {daysLabel(l.last_touch_at).replace("o'tdi", "oldin")}</div>}
                  </div>
                ))}
                {col.leads.length === 0 && <div className="small muted" style={{ textAlign: "center", padding: 12 }}>Bo'sh</div>}
                {col.total > col.leads.length && <div className="small muted" style={{ textAlign: "center" }}>+{col.total - col.leads.length} ta</div>}
              </div>
            </div>
          ))}
        </div>
      )}
      {pipelines.data?.length === 0 && <Empty>Voronka yo'q. Sozlamalarda yarating.</Empty>}
      {adding && <LeadForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); board.reload(); }} />}
    </>
  );
}
