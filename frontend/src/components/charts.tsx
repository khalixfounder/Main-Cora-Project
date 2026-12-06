import { useEffect, useRef, useState, type ReactNode } from "react";

/** Categorical slots, fixed order (validated palette: the first three pass every colour-vision pair). */
export const SERIES = ["#257de0", "#f47230", "#00b894"] as const;

export type Series = { name: string; values: number[]; color: string };

function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(200, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

/** Clean ticks from 0 to a round maximum. */
function ticks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
  const top = Math.ceil(max / step) * step;
  return Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
}

export const compact = (n: number) =>
  Math.abs(n) >= 1_000_000 ? `${+(n / 1_000_000).toFixed(1)}M` : Math.abs(n) >= 10_000 ? `${+(n / 1000).toFixed(1)}k` : n.toLocaleString("ru-RU");

type Common = {
  labels: string[];
  /** Short tick text for a label ("06.12", "Dek"). */
  tick: (label: string) => string;
  /** Full text in the tooltip header. */
  title: (label: string) => string;
  format?: (v: number) => string;
  height?: number;
};

function Tooltip({ x, width, children }: { x: number; width: number; children: ReactNode }) {
  const left = x > width / 2;
  return (
    <div className="viz-tip" style={left ? { right: width - x + 12 } : { left: x + 12 }}>
      {children}
    </div>
  );
}

function Legend({ series }: { series: Series[] }) {
  if (series.length < 2) return null;
  return (
    <div className="viz-legend">
      {series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}</span>)}
    </div>
  );
}

const PAD = { top: 10, right: 12, bottom: 26, left: 44 };

/** Change over time for one to three series; a crosshair shows every value at a point. */
export function LineChart({ labels, series, tick, title, format = compact, height = 220 }: Common & { series: Series[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const n = labels.length;
  const max = Math.max(0, ...series.flatMap((s) => s.values));
  const ys = ticks(max);
  const top = ys[ys.length - 1] || 1;
  const iw = width - PAD.left - PAD.right;
  const ih = height - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (n <= 1 ? iw / 2 : (i / (n - 1)) * iw);
  const y = (v: number) => PAD.top + ih - (v / top) * ih;
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));

  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - r.left) / r.width) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, i)));
  };

  return (
    <div className="viz" ref={ref}>
      <Legend series={series} />
      <div className="viz-plot">
        <svg width={width} height={height} role="img">
          {ys.map((v) => (
            <g key={v}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} className="viz-grid" />
              <text x={PAD.left - 8} y={y(v)} className="viz-axis" textAnchor="end" dominantBaseline="middle">{format(v)}</text>
            </g>
          ))}
          {labels.map((l, i) => (i % every === 0 || i === n - 1) && (i === n - 1 || n - 1 - i >= every / 2) ? (
            <text key={l} x={x(i)} y={height - 8} className="viz-axis" textAnchor="middle">{tick(l)}</text>
          ) : null)}
          {series.map((s, si) => {
            const d = s.values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
            return (
              <g key={s.name}>
                {si === 0 && series.length === 1 && (
                  <path d={`${d}L${x(n - 1)},${y(0)}L${x(0)},${y(0)}Z`} fill={s.color} opacity={0.08} />
                )}
                <path d={d} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              </g>
            );
          })}
          {hover !== null && (
            <g>
              <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + ih} className="viz-cross" />
              {series.map((s) => (
                <circle key={s.name} cx={x(hover)} cy={y(s.values[hover] ?? 0)} r={4.5} fill={s.color} stroke="#fff" strokeWidth={2} />
              ))}
            </g>
          )}
          <rect x={PAD.left} y={PAD.top} width={iw} height={ih} fill="transparent" onMouseMove={onMove} onMouseLeave={() => setHover(null)} />
        </svg>
        {hover !== null && (
          <Tooltip x={x(hover)} width={width}>
            <b>{title(labels[hover])}</b>
            {series.map((s) => (
              <div key={s.name} className="viz-tip-row"><i style={{ background: s.color }} />{s.name}<span>{format(s.values[hover] ?? 0)}</span></div>
            ))}
          </Tooltip>
        )}
      </div>
    </div>
  );
}

/** Amount per period, one series: thin columns with rounded tops anchored to the baseline. */
export function ColumnChart({ labels, values, color = SERIES[0], tick, title, format = compact, height = 200, name }: Common & {
  values: number[]; color?: string; name: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const n = labels.length;
  const ys = ticks(Math.max(0, ...values));
  const top = ys[ys.length - 1] || 1;
  const iw = width - PAD.left - PAD.right;
  const ih = height - PAD.top - PAD.bottom;
  const slot = iw / Math.max(1, n);
  const bw = Math.max(2, Math.min(28, slot - 2));
  const y = (v: number) => PAD.top + ih - (v / top) * ih;
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));

  return (
    <div className="viz" ref={ref}>
      <div className="viz-plot">
        <svg width={width} height={height} role="img" aria-label={name}>
          {ys.map((v) => (
            <g key={v}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(v)} y2={y(v)} className="viz-grid" />
              <text x={PAD.left - 8} y={y(v)} className="viz-axis" textAnchor="end" dominantBaseline="middle">{format(v)}</text>
            </g>
          ))}
          {values.map((v, i) => {
            const cx = PAD.left + slot * i + slot / 2;
            const h = Math.max(v > 0 ? 2 : 0, (v / top) * ih);
            const r = Math.min(4, bw / 2, h);
            const x0 = cx - bw / 2;
            const y0 = PAD.top + ih - h;
            const d = h <= 0 ? "" : `M${x0},${PAD.top + ih}V${y0 + r}Q${x0},${y0} ${x0 + r},${y0}H${x0 + bw - r}Q${x0 + bw},${y0} ${x0 + bw},${y0 + r}V${PAD.top + ih}Z`;
            return (
              <g key={labels[i]} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={PAD.left + slot * i} y={PAD.top} width={slot} height={ih} fill="transparent" />
                {d && <path d={d} fill={color} opacity={hover === null || hover === i ? 1 : 0.45} />}
                {(i % every === 0) && <text x={cx} y={height - 8} className="viz-axis" textAnchor="middle">{tick(labels[i])}</text>}
              </g>
            );
          })}
        </svg>
        {hover !== null && (
          <Tooltip x={PAD.left + slot * hover + slot / 2} width={width}>
            <b>{title(labels[hover])}</b>
            <div className="viz-tip-row"><i style={{ background: color }} />{name}<span>{format(values[hover] ?? 0)}</span></div>
          </Tooltip>
        )}
      </div>
    </div>
  );
}

/** Ranked amounts by category: horizontal bars, the value at the tip. */
export function HBars({ items, color = SERIES[0], format = (v: number) => String(v), empty }: {
  items: { label: string; value: number; hint?: string }[]; color?: string; format?: (v: number) => string; empty: string;
}) {
  const max = Math.max(1, ...items.map((i) => i.value));
  if (!items.length) return <div className="muted small viz-empty">{empty}</div>;
  return (
    <div className="hbars">
      {items.map((it) => (
        <div key={it.label} className="hbar" title={`${it.label}: ${format(it.value)}`}>
          <div className="hbar-head"><span>{it.label}</span><b>{format(it.value)}{it.hint && <small> {it.hint}</small>}</b></div>
          <div className="hbar-track"><div style={{ width: `${(it.value / max) * 100}%`, background: color }} /></div>
        </div>
      ))}
    </div>
  );
}

/** One whole split into parts (statuses): a segmented bar with a legend that carries the numbers. */
export function SegmentBar({ parts, empty }: { parts: { label: string; value: number; color: string }[]; empty: string }) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  if (!total) return <div className="muted small viz-empty">{empty}</div>;
  return (
    <div>
      <div className="segbar">
        {parts.filter((p) => p.value > 0).map((p) => (
          <div key={p.label} style={{ flexGrow: p.value, background: p.color }} title={`${p.label}: ${p.value}`} />
        ))}
      </div>
      <div className="seg-legend">
        {parts.map((p) => (
          <div key={p.label}>
            <i style={{ background: p.color }} />
            <span>{p.label}</span>
            <b>{p.value}</b>
            <small>{Math.round((p.value / total) * 100)}%</small>
          </div>
        ))}
      </div>
    </div>
  );
}
