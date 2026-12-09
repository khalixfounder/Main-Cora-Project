import { useLayoutEffect, useRef, type InputHTMLAttributes } from "react";

/** "1234567.5" → "1 234 567.5": groups of three, separated by spaces. */
export function groupDigits(raw: string): string {
  if (!raw) return "";
  const neg = raw.startsWith("-");
  const [int, frac] = (neg ? raw.slice(1) : raw).split(".");
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return `${neg ? "-" : ""}${grouped}${frac !== undefined ? `.${frac}` : ""}`;
}

/** Whatever was typed or pasted → a plain number string ("1234.5"), or "" when empty. */
export function cleanAmount(typed: string, allowNegative = false): string {
  let s = typed.replace(/[\s  ']/g, "").replace(/,/g, ".");
  const neg = allowNegative && s.startsWith("-");
  s = s.replace(/[^\d.]/g, "");
  const dot = s.indexOf(".");
  if (dot >= 0) s = s.slice(0, dot + 1) + s.slice(dot + 1).replace(/\./g, "").slice(0, 2);
  s = s.replace(/^0+(?=\d)/, "");
  return (neg ? "-" : "") + s;
}

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "type"> & {
  value: string | number | null | undefined;
  onChange: (raw: string) => void;
  allowNegative?: boolean;
};

/** A money field that shows "100 000 000" while typing and hands back "100000000". */
export function MoneyInput({ value, onChange, allowNegative, className = "input", ...rest }: Props) {
  const ref = useRef<HTMLInputElement>(null);
  const caret = useRef<number | null>(null); // significant characters left of the caret
  const raw = value === null || value === undefined ? "" : cleanAmount(String(value), allowNegative);
  // "1500000.00" from the server reads as "1 500 000"; while typing, what was typed stays
  const typing = typeof document !== "undefined" && ref.current !== null && document.activeElement === ref.current;
  const shown = groupDigits(typing ? raw : raw.replace(/\.0+$/, ""));

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || caret.current === null || document.activeElement !== el) return;
    let left = caret.current, pos = 0;
    while (pos < shown.length && left > 0) { if (shown[pos] !== " ") left--; pos++; }
    el.setSelectionRange(pos, pos);
    caret.current = null;
  }, [shown]);

  return (
    <input {...rest} ref={ref} className={className} type="text" inputMode="decimal" autoComplete="off" value={shown}
      onChange={(e) => {
        const el = e.target;
        const before = el.value.slice(0, el.selectionStart ?? el.value.length);
        caret.current = cleanAmount(before, allowNegative).length;
        onChange(cleanAmount(el.value, allowNegative));
      }} />
  );
}
