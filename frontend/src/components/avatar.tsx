import { useRef, useState } from "react";
import { api } from "../api";
import { useI18n } from "../i18n";
import { Avatar } from "./installations";
import { Icon, useToast } from "./ui";

/** The picture as a centred square JPEG, at most 512 px: small to send, sharp on any screen. */
async function squareJpeg(file: File, size = 512): Promise<Blob> {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((ok, fail) => {
      const i = new Image();
      i.onload = () => ok(i);
      i.onerror = () => fail(new Error("bad image"));
      i.src = url;
    });
    const side = Math.min(img.naturalWidth, img.naturalHeight);
    const out = Math.min(size, side);
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = out;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, out, out);
    ctx.drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, out, out);
    return await new Promise<Blob>((ok, fail) => canvas.toBlob((b) => (b ? ok(b) : fail(new Error("encode"))), "image/jpeg", 0.88));
  } finally {
    URL.revokeObjectURL(url);
  }
}

/**
 * A profile picture you can tap to put a photo on (or take it away).
 * `subject` says whose: "chat:<id>", "lead:<id>", "customer:<id>" or "user:<id>".
 */
export function AvatarEdit({ subject, name, src, size = 76, canEdit = true, onChange }: {
  subject: string; name: string; src?: string | null; size?: number; canEdit?: boolean; onChange?: (url: string | null) => void;
}) {
  const { t } = useI18n();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [url, setUrl] = useState<string | null | undefined>(src);
  const shown = url === undefined ? src : url;

  if (!canEdit) return <Avatar name={name} size={size} src={shown} />;

  const pick = async (file: File | undefined) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) { toast(t("avatar.notImage")); return; }
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", await squareJpeg(file), "avatar.jpg");
      const r = await api.putForm<{ url: string }>(`/avatars/${encodeURIComponent(subject)}`, form);
      setUrl(r.url);
      onChange?.(r.url);
      toast(t("avatar.saved"));
    } catch {
      toast(t("avatar.failed"));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };
  const remove = async () => {
    setBusy(true);
    try {
      await api.del(`/avatars/${encodeURIComponent(subject)}`);
      setUrl(null);
      onChange?.(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <span className={`avatar-edit${busy ? " busy" : ""}`} style={{ width: size, height: size }}>
      <button type="button" className="avatar-edit-btn" onClick={() => input.current?.click()} disabled={busy}
        title={t("avatar.change")} aria-label={t("avatar.change")}>
        <Avatar name={name} size={size} src={shown} />
        <span className="avatar-edit-cam"><Icon name={busy ? "clock" : "image"} size={Math.max(14, Math.round(size / 5))} /></span>
      </button>
      {shown && !busy && (
        <button type="button" className="avatar-edit-del" onClick={remove} title={t("avatar.remove")} aria-label={t("avatar.remove")}>
          <Icon name="x" size={12} />
        </button>
      )}
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/*" hidden onChange={(e) => pick(e.target.files?.[0])} />
    </span>
  );
}
