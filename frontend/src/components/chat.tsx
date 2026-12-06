import { useEffect, useRef, useState, type ClipboardEvent, type DragEvent } from "react";
import { api } from "../api";
import { fmtDateTime } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";
import type { BotFile, BotMessage } from "../types";
import { Icon, Modal, useAction, useToast } from "./ui";

const MAX_FILE = 20 * 1024 * 1024; // what a Telegram bot can handle
const TAGS = ["photo", "video", "voice", "audio", "file", "document", "location", "animation", "video_note", "sticker"];
const TAG_RE = new RegExp(`^\\[(${TAGS.join("|")})\\]\\s*`);

type Who = "client" | "bot" | "staff";
type Parsed = { who: Who; tag: string | null; body: string };

/** Who wrote a line, what it carries ("[photo] caption", "[location] lat,lng") and its text. */
function parse(m: BotMessage): Parsed {
  let text = m.text;
  let who: Who = m.role === "user" ? "client" : "bot";
  if (m.role !== "user" && text.startsWith("[manager]")) {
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
function Attachment({ tag, file, body }: { tag: string; file?: BotFile | null; body: string }) {
  const { t } = useI18n();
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

type Pending = { key: number; tag: string | null; body: string; label: string; at: number };
type Picked = { f: File; kind: "auto" | "document"; preview: string | null };

/**
 * The bot conversation behind a lead or a support ticket, live (refreshes every 15 s).
 * With `sendPath`, staff write to the customer through the bot: text, photos and videos,
 * files, voice messages recorded right here, and map pins.
 */
export function ChatCard({ path, title, sendPath, bare }: { path: string; title?: string; sendPath?: string; bare?: boolean }) {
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
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const sendOnStop = useRef(false);
  const mediaInput = useRef<HTMLInputElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const { busy, run } = useAction();
  const filePath = sendPath?.replace(/\/send$/, "/files");

  useEffect(() => {
    const ms = pending.length ? 5_000 : 15_000;
    const id = setInterval(() => { if (document.visibilityState === "visible") reload(); }, ms);
    return () => clearInterval(id);
  }, [reload, pending.length]);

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

  useEffect(() => () => { if (file?.preview) URL.revokeObjectURL(file.preview); }, [file]);
  useEffect(() => () => recorder.current?.stream.getTracks().forEach((tr) => tr.stop()), []);

  const addPending = (tag: string | null, body: string, label: string) =>
    setPending((ps) => [...ps, { key: Date.now() + Math.random(), tag, body, label, at: Date.now() }]);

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
    return run(() => api.upload(filePath!, form), t("chat.sent"));
  };

  const send = async () => {
    if (!sendPath) return;
    const body = text.trim();
    if (file) {
      const tag = tagOf(file.f, file.kind);
      if (await upload(file.f, file.f.name, file.kind, body)) {
        addPending(tag, body, `${t(`chat.kind.${tag}`)} · ${file.f.name}`);
        setFile(null);
        setText("");
      }
      return;
    }
    if (!body) return;
    if (await run(() => api.post(sendPath, { text: body }), t("chat.sent"))) {
      addPending(null, body, body);
      setText("");
    }
  };

  const sendLocation = async (c: Coords) => {
    const caption = text.trim();
    if (await run(() => api.post(sendPath!, { location: c, text: caption || null }), t("chat.sent"))) {
      addPending("location", `${c.lat.toFixed(6)},${c.lng.toFixed(6)}`, `📍 ${c.lat.toFixed(5)}, ${c.lng.toFixed(5)}`);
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
      if (await upload(blob, `voice.${ext}`, "voice", caption)) {
        addPending("voice", caption, `🎤 ${t("chat.kind.voice")}`);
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
          {data.map((m) => {
            const p = parse(m);
            const caption = p.tag === "location" ? p.body.split("\n").slice(1).join("\n") : p.body;
            const hidden = p.tag === "file" && !m.file; // "[file] name" with no file yet: the chip already says it
            return (
              <div key={m.id} className={`bubble ${p.who}${p.tag && (m.file || p.tag === "location") ? " media" : ""}`}>
                <div className="who">{p.who === "client" ? t("chat.client") : p.who === "staff" ? (m.author ? `${t("chat.staff")} · ${m.author}` : t("chat.staff")) : "Cora AI"}</div>
                {p.tag && <Attachment tag={p.tag} file={m.file} body={p.body} />}
                {caption && !hidden && <div className="text">{caption}</div>}
                <div className="at">{fmtDateTime(m.sent_at)}</div>
              </div>
            );
          })}
          {pending.map((p) => (
            <div key={p.key} className="bubble staff pending">
              <div className="who">{t("chat.staff")}</div>
              <div className="text">{p.label}{p.tag && p.body && p.tag !== "location" ? `\n${p.body}` : ""}</div>
              <div className="at">{t("chat.pending")}</div>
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
              <button className="btn sm primary" onClick={() => stopRec(true)} disabled={rec.secs < 1}>
                <Icon name="send" size={14} /> {t("chat.send")}
              </button>
            </div>
          ) : (
            <textarea className="input" rows={2} maxLength={3000} value={text}
              placeholder={file ? t("chat.captionPlaceholder") : t("chat.placeholder")}
              onChange={(e) => setText(e.target.value)} onPaste={onPaste}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } }} />
          )}
          {!rec && (
            <div className="row compose-bar">
              <div className="compose-tools">
                <button className="tool" title={t("chat.attachMedia")} aria-label={t("chat.attachMedia")} onClick={() => mediaInput.current?.click()} disabled={busy}>
                  <Icon name="image" size={17} />
                </button>
                <button className="tool" title={t("chat.attachFile")} aria-label={t("chat.attachFile")} onClick={() => fileInput.current?.click()} disabled={busy}>
                  <Icon name="clip" size={17} />
                </button>
                <button className="tool" title={t("chat.voice")} aria-label={t("chat.voice")} onClick={startRec} disabled={busy || !!file}>
                  <Icon name="mic" size={17} />
                </button>
                <button className="tool" title={t("chat.location")} aria-label={t("chat.location")} onClick={() => setLocOpen(true)} disabled={busy || !!file}>
                  <Icon name="pin" size={17} />
                </button>
                <input ref={mediaInput} type="file" hidden accept="image/*,video/*" onChange={(e) => { choose(e.target.files?.[0], "auto"); e.target.value = ""; }} />
                <input ref={fileInput} type="file" hidden onChange={(e) => { choose(e.target.files?.[0], "document"); e.target.value = ""; }} />
              </div>
              <span className="muted small grow compose-hint">{t("chat.hint")}</span>
              <button className="btn primary sm" disabled={busy || (!text.trim() && !file)} onClick={send}>
                <Icon name="send" size={14} /> {t("chat.send")}
              </button>
            </div>
          )}
        </div>
      )}
      {locOpen && <LocationModal busy={busy} onClose={() => setLocOpen(false)} onSend={sendLocation} />}
    </div>
  );
}
