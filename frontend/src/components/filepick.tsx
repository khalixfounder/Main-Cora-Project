import { useEffect, useRef, useState, type DragEvent } from "react";
import { useI18n } from "../i18n";
import { Icon } from "./ui";

function size(n: number): string {
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** A receipt / document picker: a drop zone with a tap target, then a card with a preview, name and size. */
export function FilePick({ file, onChange, accept = "image/*,application/pdf", maxMb = 10, existing, existingLabel }: {
  file: File | null; onChange: (f: File | null) => void; accept?: string; maxMb?: number;
  existing?: string | null; existingLabel?: string;
}) {
  const { t } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [error, setError] = useState("");
  const [thumb, setThumb] = useState<string | null>(null);

  useEffect(() => {
    if (!file || !file.type.startsWith("image/")) { setThumb(null); return; }
    const url = URL.createObjectURL(file);
    setThumb(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const take = (f: File | undefined | null) => {
    if (!f) return;
    if (f.size > maxMb * 1024 * 1024) { setError(t("fp.tooBig", { mb: maxMb })); return; }
    setError("");
    onChange(f);
  };
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files?.[0]); };
  const pick = () => input.current?.click();

  return (
    <div className="fp">
      <input ref={input} type="file" accept={accept} hidden onChange={(e) => { take(e.target.files?.[0]); e.target.value = ""; }} />
      {file ? (
        <div className="fp-file">
          <span className="fp-thumb">{thumb ? <img src={thumb} alt="" /> : <Icon name="file" size={22} />}</span>
          <span className="fp-meta">
            <b title={file.name}>{file.name}</b>
            <small>{file.type === "application/pdf" ? "PDF" : t("fp.image")} · {size(file.size)}</small>
          </span>
          <button type="button" className="btn sm" onClick={pick}>{t("fp.replace")}</button>
          <button type="button" className="icon-btn" onClick={() => onChange(null)} aria-label={t("common.delete")} title={t("common.delete")}>
            <Icon name="trash" size={15} />
          </button>
        </div>
      ) : (
        <button type="button" className={`fp-drop${over ? " over" : ""}`} onClick={pick}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
          <span className="fp-ico"><Icon name="image" size={20} /></span>
          <span className="fp-text">
            <b>{t("fp.pick")}</b>
            <small>{t("fp.hint", { mb: maxMb })}</small>
          </span>
          <span className="fp-btn"><Icon name="clip" size={14} /> {t("fp.choose")}</span>
        </button>
      )}
      {existing && !file && (
        <a className="fp-existing" href={existing} target="_blank" rel="noreferrer"><Icon name="external" size={13} /> {existingLabel}</a>
      )}
      {error && <span className="hint err">{error}</span>}
    </div>
  );
}
