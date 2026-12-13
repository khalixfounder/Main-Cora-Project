import { Fragment, useEffect, useRef, useState, type ClipboardEvent, type DragEvent } from "react";
import { api, API_ORIGIN } from "../api";
import { requisitesText, type Requisites } from "./paycard";
import { fmtDateTime, TZ } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { BotFile, BotMessage } from "../types";
import { Icon, Modal, useAction, useToast } from "./ui";

const MAX_FILE = 20 * 1024 * 1024; // what a Telegram bot can handle
const TAGS = ["photo", "video", "voice", "audio", "file", "document", "location", "animation", "video_note", "sticker"];
const TAG_RE = new RegExp(`^\\[(${TAGS.join("|")})\\]\\s*`);

type Who = "client" | "bot" | "staff";
type Parsed = { who: Who; tag: string | null; body: string };

const ENT: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" };
/** The bot writes Telegram HTML (<b>, <i>, <code>…): show it formatted, never as raw tags. */
function rich(text: string): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const re = /<(b|strong|i|em|u|s|code)>([\s\S]*?)<\/\1>|<[^>]+>/g;
  const plain = (x: string) => x.replace(/&(amp|lt|gt|quot|#39);/g, (e) => ENT[e]);
  let last = 0;
  for (const m of text.matchAll(re)) {
    out.push(plain(text.slice(last, m.index)));
    if (m[1]) {
      const inner = plain(m[2].replace(/<[^>]+>/g, ""));
      const k = out.length;
      out.push(m[1] === "b" || m[1] === "strong" ? <b key={k}>{inner}</b> : m[1] === "code" ? <code key={k}>{inner}</code>
        : m[1] === "u" ? <u key={k}>{inner}</u> : m[1] === "s" ? <s key={k}>{inner}</s> : <i key={k}>{inner}</i>);
    }
    last = (m.index ?? 0) + m[0].length;
  }
  out.push(plain(text.slice(last)));
  return out;
}

/** Who wrote a line, what it carries ("[photo] caption", "[location] lat,lng") and its text. */
function parse(m: BotMessage): Parsed {
  let text = m.text;
  let who: Who = m.who ?? (m.role === "user" ? "client" : "bot");
  if (!m.who && m.role !== "user" && text.startsWith("[manager]")) {
    who = "staff";
    text = text.replace(/^\[manager\]\s*/, "");
  }
  const tag = TAG_RE.exec(text);
  return tag ? { who, tag: tag[1], body: text.slice(tag[0].length) } : { who, tag: null, body: text };
}

type Coords = { lat: number; lng: number };

/** Coordinates from "38.56, 68.78" or a full Google Maps link. */
function coordsIn(text: string): Coords | null {
  const patterns = [/!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)/, /@(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)/,
    /[?&](?:q|query|ll)=(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)/, /(-?\d{1,2}\.\d+)\s*[,;\s]\s*(-?\d{1,3}\.\d+)/];
  for (const re of patterns) {
    const m = re.exec(text);
    if (m) {
      const lat = Number(m[1]);
      const lng = Number(m[2]);
      if (Math.abs(lat) <= 90 && Math.abs(lng) <= 180) return { lat, lng };
    }
  }
  return null;
}

const mapsUrl = (c: Coords) => `https://maps.google.com/?q=${c.lat},${c.lng}`;

function MapPreview({ c, height = 150 }: { c: Coords; height?: number }) {
  const d = 0.006;
  const src = `https://www.openstreetmap.org/export/embed.html?bbox=${c.lng - d},${c.lat - d / 2},${c.lng + d},${c.lat + d / 2}&layer=mapnik&marker=${c.lat},${c.lng}`;
  return <iframe className="map-frame" title="map" src={src} style={{ height }} loading="lazy" referrerPolicy="no-referrer" />;
}

function size(n: number) {
  return n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** A photo, video, voice message, file or map pin inside a chat bubble. */
function Attachment({ tag, file: raw, body }: { tag: string; file?: BotFile | null; body: string }) {
  const { t } = useI18n();
  // signed file links are "/api/v1/...": when the site and the API live apart, they point at the API
  const file = raw && raw.url.startsWith("/") ? { ...raw, url: `${API_ORIGIN}${raw.url}` } : raw;
  if (tag === "location") {
    const c = coordsIn(body.split("\n")[0]);
    if (!c) return null;
    return (
      <div className="att-loc">
        <MapPreview c={c} />
        <a href={mapsUrl(c)} target="_blank" rel="noreferrer"><Icon name="pin" size={13} /> {t("loc.open")}</a>
      </div>
    );
  }
  if (!file) {
    const icon = tag === "voice" || tag === "audio" ? "mic" : tag === "photo" || tag === "video" ? "image" : "file";
    return <div className="att-missing"><Icon name={icon} size={14} /> {t(`chat.kind.${tag}`)}</div>;
  }
  const kind = file.kind;
  if (kind === "photo" || kind === "animation" || (kind === "document" && file.mime.startsWith("image/"))) {
    return <a href={file.url} target="_blank" rel="noreferrer" className="att-img"><img src={file.url} alt={file.name ?? ""} loading="lazy" /></a>;
  }
  if (kind === "video" || kind === "video_note") {
    return <video className={`att-video${kind === "video_note" ? " round" : ""}`} src={file.url} controls preload="metadata" />;
  }
  if (kind === "voice" || kind === "audio") {
    return (
      <div className="att-audio">
        {kind === "audio" && file.name && <div className="att-name">{file.name}</div>}
        <audio src={file.url} controls preload="metadata" />
      </div>
    );
  }
  return (
    <a className="att-file" href={file.url} target="_blank" rel="noreferrer" download={file.name ?? undefined}>
      <span className="att-file-ico"><Icon name="file" size={18} /></span>
      <span className="att-file-text"><b>{file.name ?? t("chat.kind.document")}</b><small>{size(file.size)} · {t("chat.download")}</small></span>
    </a>
  );
}

function LocationModal({ onClose, onSend, busy }: { onClose: () => void; onSend: (c: Coords) => void; busy: boolean }) {
  const { t } = useI18n();
  const toast = useToast();
  const [value, setValue] = useState("");
  const [locating, setLocating] = useState(false);
  const c = coordsIn(value);

  const mine = () => {
    if (!navigator.geolocation) return toast(t("loc.denied"), true);
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { setValue(`${p.coords.latitude.toFixed(6)}, ${p.coords.longitude.toFixed(6)}`); setLocating(false); },
      () => { toast(t("loc.denied"), true); setLocating(false); },
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  };

  return (
    <Modal title={t("loc.title")} onClose={onClose} footer={
      <>
        <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
        <button className="btn primary" disabled={!c || busy} onClick={() => c && onSend(c)}>
          <Icon name="send" size={14} /> {t("loc.send")}
        </button>
      </>
    }>
      <div className="stack" style={{ gap: 12 }}>
        <label className="field">
          <span>{t("loc.input")}</span>
          <input className="input" autoFocus value={value} onChange={(e) => setValue(e.target.value)} placeholder="38.559800, 68.787000" />
        </label>
        <div className="row" style={{ gap: 10, justifyContent: "space-between" }}>
          <span className={`small ${value && !c ? "text-danger" : "muted"}`}>{value && !c ? t("loc.bad") : t("loc.hint")}</span>
          <button className="btn sm" onClick={mine} disabled={locating}><Icon name="crosshair" size={14} /> {t("loc.mine")}</button>
        </div>
        {c && <MapPreview c={c} height={220} />}
      </div>
    </Modal>
  );
}

/** A recording format this browser can make; the Hub turns any of them into a Telegram voice message. */
function pickMime(): { mime: string; ext: string } {
  const options = [["audio/ogg;codecs=opus", "ogg"], ["audio/webm;codecs=opus", "webm"], ["audio/mp4", "m4a"], ["audio/webm", "webm"]];
  for (const [mime, ext] of options) {
    if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(mime)) return { mime, ext };
  }
  return { mime: "", ext: "webm" };
}

function tagOf(f: File, kind: "auto" | "document"): string {
  if (kind === "document") return "document";
  if (f.type === "image/gif") return "animation";
  if (f.type.startsWith("image/")) return "photo";
  if (f.type.startsWith("video/")) return "video";
  if (f.type.startsWith("audio/")) return "audio";
  return "document";
}

type Status = "queued" | "sent" | "done" | "failed";
type Pending = { key: number; tag: string | null; body: string; label: string; at: number; cmd?: number; status: Status; error?: string | null };

const TIME = new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
const DAY = (d: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(d);

/** "Bugun", "Kecha" or the date, for the separators between days. */
function dayLabel(iso: string, t: (k: string) => string): string {
  const d = new Date(iso);
  if (DAY(d) === DAY(new Date())) return t("chat.today");
  if (DAY(d) === DAY(new Date(Date.now() - 86_400_000))) return t("chat.yesterday");
  return new Intl.DateTimeFormat("ru-RU", { timeZone: TZ, day: "numeric", month: "long", year: "numeric" }).format(d);
}

/** Telegram-like marks: a clock while it waits, one tick once the customer has it, two once they wrote back. */
function Ticks({ state, title }: { state: "wait" | "one" | "two" | "fail"; title: string }) {
  if (state === "fail") return <span className="ticks fail" title={title}>!</span>;
  if (state === "wait") return <span className="ticks wait" title={title}><Icon name="clock" size={11} /></span>;
  return (
    <span className={`ticks ${state}`} title={title}>
      <svg viewBox="0 0 18 12" width="16" height="11" aria-hidden>
        <path d="M1 6.5 4.5 10 11 2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        {state === "two" && <path d="M7.5 9.2 8.5 10 15 2" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />}
      </svg>
    </span>
  );
}
type Picked = { f: File; kind: "auto" | "document"; preview: string | null };

/**
 * The bot conversation behind a lead or a support ticket, live (refreshes every few seconds).
 * With `sendPath`, staff write to the customer through the bot: text, photos and videos,
 * files, voice messages recorded right here, and map pins.
 */
export function ChatCard({ path, title, sendPath, bare, direct }: {
  path: string; title?: string; sendPath?: string; bare?: boolean;
  /** team chat: a line is saved at once (no bot in between), the ticks come from `seen` */
  direct?: boolean;
}) {
  const { t } = useI18n();
  const toast = useToast();
  const { data, reload } = useApi<BotMessage[]>(path);
  const box = useRef<HTMLDivElement>(null);
  const [text, setText] = useState("");
  const [file, setFile] = useState<Picked | null>(null);
  const [pending, setPending] = useState<Pending[]>([]);
  const [locOpen, setLocOpen] = useState(false);
  const [rec, setRec] = useState<{ started: number; secs: number } | null>(null);
  const [drag, setDrag] = useState(false);
  const [menu, setMenu] = useState(false);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const sendOnStop = useRef(false);
  const mediaInput = useRef<HTMLInputElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const { busy, run } = useAction();
  const filePath = sendPath?.replace(/\/send$/, "/files");

  useEffect(() => {
    const ms = pending.length ? 2_000 : 5_000;
    const id = setInterval(() => { if (document.visibilityState === "visible") reload(); }, ms);
    return () => clearInterval(id);
  }, [reload, pending.length]);

  // Where each waiting message is: with the bot, delivered, or failed.
  const waitingIds = pending.filter((p) => p.cmd && p.status !== "failed" && p.status !== "done").map((p) => p.cmd).join(",");
  useEffect(() => {
    if (!waitingIds) return;
    let alive = true;
    const check = async () => {
      try {
        const r = await api.get<{ items: { id: number; status: Status; error: string | null }[] }>("/integrations/commands/status", { ids: waitingIds });
        if (!alive) return;
        setPending((ps) => ps.map((p) => {
          const c = r.items.find((i) => i.id === p.cmd);
          return c ? { ...p, status: c.status === "pending" as string ? "queued" : c.status, error: c.error } : p;
        }));
      } catch { /* the next tick tries again */ }
    };
    check();
    const id = setInterval(check, 1_500);
    return () => { alive = false; clearInterval(id); };
  }, [waitingIds]);

  // A pending line disappears once the bot has delivered it and it shows up in the conversation.
  useEffect(() => {
    if (!data || !pending.length) return;
    const staff = data.map((m) => ({ ...parse(m), at: new Date(m.sent_at).getTime() })).filter((m) => m.who === "staff");
    setPending((ps) => ps.filter((p) => !staff.some((m) =>
      m.tag === p.tag && m.at >= p.at - 60_000 && (p.tag ? !p.body || m.body.includes(p.body) : m.body.trim() === p.body.trim()))));
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [data?.length, pending.length]);

  // Photos and maps load after the first scroll: keep the newest line in view unless the user scrolled up.
  const stick = () => {
    const el = box.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 400) el.scrollTop = el.scrollHeight;
  };

  // The box shrinks when the page around it settles (a header loads above it): stay at the newest line.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(stick);
    ro.observe(el);
    return () => ro.disconnect();
  }, [!!data]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!rec) return;
    const id = setInterval(() => setRec((r) => r && { ...r, secs: Math.floor((Date.now() - r.started) / 1000) }), 250);
    return () => clearInterval(id);
  }, [rec?.started]); // eslint-disable-line react-hooks/exhaustive-deps

  // The box grows with the text, up to a few lines, like Telegram.
  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text]);

  useEffect(() => () => { if (file?.preview) URL.revokeObjectURL(file.preview); }, [file]);
  useEffect(() => () => recorder.current?.stream.getTracks().forEach((tr) => tr.stop()), []);

  const addPending = (tag: string | null, body: string, label: string, cmd?: number) => {
    if (direct) { reload(); return; } // already in the conversation
    setPending((ps) => [...ps, { key: Date.now() + Math.random(), tag, body, label, at: Date.now(), cmd, status: "queued" }]);
  };
  type Sent = { command_id?: number };

  const choose = (f: File | undefined, kind: "auto" | "document") => {
    if (!f) return;
    if (f.size > MAX_FILE) return toast(t("chat.tooBig"), true);
    setFile({ f, kind, preview: f.type.startsWith("image/") ? URL.createObjectURL(f) : null });
  };

  const upload = (blob: Blob, name: string, kind: string, caption: string) => {
    const form = new FormData();
    form.append("file", blob, name);
    form.append("kind", kind);
    if (caption) form.append("caption", caption);
    return run(() => api.upload<Sent>(filePath!, form));
  };

  const send = async () => {
    if (!sendPath) return;
    const body = text.trim();
    if (file) {
      const tag = tagOf(file.f, file.kind);
      const r = await upload(file.f, file.f.name, file.kind, body);
      if (r) {
        addPending(tag, body, `${t(`chat.kind.${tag}`)} · ${file.f.name}`, r.command_id);
        setFile(null);
        setText("");
      }
      return;
    }
    if (!body) return;
    setText("");
    const r = await run(() => api.post<Sent>(sendPath, { text: body }));
    if (r) addPending(null, body, body, r.command_id);
    else setText(body);
  };

  const sendLocation = async (c: Coords) => {
    const caption = text.trim();
    const r = await run(() => api.post<Sent>(sendPath!, { location: c, text: caption || null }));
    if (r) {
      addPending("location", `${c.lat.toFixed(6)},${c.lng.toFixed(6)}`, `📍 ${c.lat.toFixed(5)}, ${c.lng.toFixed(5)}`, r.command_id);
      setText("");
      setLocOpen(false);
    }
  };

  const startRec = async () => {
    if (typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia) return toast(t("chat.micDenied"), true);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      return toast(t("chat.micDenied"), true);
    }
    const { mime, ext } = pickMime();
    const r = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    chunks.current = [];
    r.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data); };
    r.onstop = async () => {
      stream.getTracks().forEach((tr) => tr.stop());
      recorder.current = null;
      if (!sendOnStop.current) return;
      const blob = new Blob(chunks.current, { type: r.mimeType || mime || "audio/webm" });
      const caption = text.trim();
      const sent = await upload(blob, `voice.${ext}`, "voice", caption);
      if (sent) {
        addPending("voice", caption, `🎤 ${t("chat.kind.voice")}`, sent.command_id);
        setText("");
      }
    };
    recorder.current = r;
    sendOnStop.current = false;
    r.start(250);
    setRec({ started: Date.now(), secs: 0 });
  };

  const stopRec = (andSend: boolean) => {
    sendOnStop.current = andSend;
    recorder.current?.stop();
    setRec(null);
  };

  const onPaste = (e: ClipboardEvent) => {
    const f = Array.from(e.clipboardData.files)[0];
    if (f) { e.preventDefault(); choose(f, "auto"); }
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    choose(e.dataTransfer.files[0], "auto");
  };

  if (!data) return bare ? <div className="chat-loading"><span className="spinner" /></div> : null;
  const lastClientAt = data.reduce((acc, m) => (m.role === "user" && m.sent_at > acc ? m.sent_at : acc), "");
  if (data.length === 0 && !sendPath) return null;
  const mmss = rec ? `${Math.floor(rec.secs / 60)}:${String(rec.secs % 60).padStart(2, "0")}` : "";

  return (
    <div className={bare ? "chat-card bare" : "card chat-card"}>
      {!bare && (
        <div className="card-head">
          <div className="integration-icon sm"><Icon name="send" size={16} /></div>
          <h2 className="grow">{title ?? t("chat.title")}</h2>
          <span className="pill">{data.length}</span>
        </div>
      )}
      {(data.length > 0 || pending.length > 0) && (
        <div className="chat" ref={box} onLoadCapture={stick}>
          {data.map((m, i) => {
            const p = parse(m);
            const caption = p.tag === "location" ? p.body.split("\n").slice(1).join("\n") : p.body;
            const hidden = p.tag === "file" && !m.file; // "[file] name" with no file yet: the chip already says it
            const newDay = i === 0 || DAY(new Date(data[i - 1].sent_at)) !== DAY(new Date(m.sent_at));
            const out = p.who !== "client";
            const seen = out && (m.seen ?? m.sent_at <= lastClientAt);
            return (
              <Fragment key={m.id}>
                {newDay && <div className="chat-day"><span>{dayLabel(m.sent_at, t)}</span></div>}
                <div className={`bubble ${p.who}${p.tag && (m.file || p.tag === "location") ? " media" : ""}`}>
                  {!direct && <div className="who">{p.who === "client" ? t("chat.client") : p.who === "staff" ? (m.author ? `${t("chat.staff")} · ${m.author}` : t("chat.staff")) : "Cora AI"}</div>}
                  {p.tag && <Attachment tag={p.tag} file={m.file} body={p.body} />}
                  {caption && !hidden && <div className="text">{rich(caption)}</div>}
                  <div className="at" title={fmtDateTime(m.sent_at)}>
                    {TIME.format(new Date(m.sent_at))}
                    {out && <Ticks state={seen ? "two" : "one"} title={seen ? t("chat.seen") : t("chat.delivered")} />}
                  </div>
                </div>
              </Fragment>
            );
          })}
          {pending.map((p) => (
            <div key={p.key} className={`bubble staff pending${p.status === "failed" ? " failed" : ""}`}>
              <div className="who">{t("chat.staff")}</div>
              <div className="text">{p.label}{p.tag && p.body && p.tag !== "location" ? `\n${p.body}` : ""}</div>
              <div className="at">
                {p.status === "failed" ? <span className="fail-text">{t("chat.failed")}</span> : TIME.format(new Date(p.at))}
                <Ticks state={p.status === "failed" ? "fail" : p.status === "done" ? "one" : "wait"}
                  title={p.status === "failed" ? `${t("chat.failed")}${p.error ? `: ${p.error}` : ""}` : p.status === "done" ? t("chat.delivered") : t("chat.pending")} />
              </div>
            </div>
          ))}
        </div>
      )}
      {sendPath && (
        <div className={`chat-compose${drag ? " drag" : ""}`} onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
          onDragLeave={() => setDrag(false)} onDrop={onDrop}>
          {file && (
            <div className="attach-chip">
              {file.preview ? <img src={file.preview} alt="" />
                : <span className="att-file-ico"><Icon name={file.f.type.startsWith("video/") ? "image" : "file"} size={18} /></span>}
              <span className="att-file-text">
                <b>{file.f.name}</b>
                <small>{size(file.f.size)} · {t(`chat.kind.${tagOf(file.f, file.kind)}`)}</small>
              </span>
              <button className="icon-x" onClick={() => setFile(null)} aria-label={t("common.cancel")}><Icon name="x" size={14} /></button>
            </div>
          )}
          {rec ? (
            <div className="rec-bar">
              <span className="rec-dot" /> <b>{t("chat.recording")}</b> <span className="mono">{mmss}</span>
              <span className="grow" />
              <button className="btn sm ghost" onClick={() => stopRec(false)}>{t("common.cancel")}</button>
              <button className="send-round" onClick={() => stopRec(true)} disabled={rec.secs < 1} title={t("chat.send")} aria-label={t("chat.send")}>
                <Icon name="send" size={17} />
              </button>
            </div>
          ) : (
            <div className="compose-row">
              <div className="attach-wrap">
                <button className={`tool attach-btn${menu ? " on" : ""}`} title={t("chat.attach")} aria-label={t("chat.attach")} aria-expanded={menu}
                  onClick={() => setMenu((v) => !v)} disabled={busy}>
                  <Icon name="clip" size={20} />
                </button>
                {menu && (
                  <div className="attach-menu" role="menu" onMouseLeave={() => setMenu(false)}>
                    <button role="menuitem" onClick={() => { setMenu(false); mediaInput.current?.click(); }}>
                      <span className="am-ico photo"><Icon name="image" size={16} /></span>{t("chat.attachMedia")}
                    </button>
                    <button role="menuitem" onClick={() => { setMenu(false); fileInput.current?.click(); }}>
                      <span className="am-ico file"><Icon name="file" size={16} /></span>{t("chat.attachFile")}
                    </button>
                    <button role="menuitem" disabled={!!file} onClick={() => { setMenu(false); setLocOpen(true); }}>
                      <span className="am-ico loc"><Icon name="pin" size={16} /></span>{t("chat.location")}
                    </button>
                    {!direct && <button role="menuitem" onClick={async () => {
                      setMenu(false);
                      const r = await api.get<{ account: Requisites | null }>("/accounts/requisites");
                      if (!r.account) { toast(t("acc.noPrimary")); return; }
                      setText(requisitesText(r.account, t));
                      area.current?.focus();
                    }}>
                      <span className="am-ico card"><Icon name="card" size={16} /></span>{t("acc.sendCard")}
                    </button>}
                  </div>
                )}
                <input ref={mediaInput} type="file" hidden accept="image/*,video/*" onChange={(e) => { choose(e.target.files?.[0], "auto"); e.target.value = ""; }} />
                <input ref={fileInput} type="file" hidden onChange={(e) => { choose(e.target.files?.[0], "document"); e.target.value = ""; }} />
              </div>
              <textarea ref={area} className="compose-input" rows={1} maxLength={3000} value={text}
                placeholder={file ? t("chat.captionPlaceholder") : t("chat.placeholder")}
                onChange={(e) => setText(e.target.value)} onPaste={onPaste}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
              {text.trim() || file ? (
                <button className="send-round" disabled={busy} onClick={send} title={t("chat.send")} aria-label={t("chat.send")}>
                  <Icon name="send" size={17} />
                </button>
              ) : (
                <button className="send-round mic" onClick={startRec} disabled={busy} title={t("chat.voice")} aria-label={t("chat.voice")}>
                  <Icon name="mic" size={18} />
                </button>
              )}
            </div>
          )}
        </div>
      )}
      {locOpen && <LocationModal busy={busy} onClose={() => setLocOpen(false)} onSend={sendLocation} />}
    </div>
  );
}
