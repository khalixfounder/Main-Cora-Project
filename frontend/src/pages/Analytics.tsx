import { Link } from "react-router-dom";
import { useSearchParams } from "react-router-dom";
import { ColumnChart, compact, HBars, LineChart, SegmentBar, SERIES } from "../components/charts";
import { ErrorBox, Icon, Spinner } from "../components/ui";
import { fmtMoney, plural, sourceLabel, stageLabel } from "../format";
import { useApi } from "../hooks";
import { useI18n } from "../i18n";

type Money = Record<string, string>;
type LeadK = { created: number; won: number; conversion: number };
type TicketK = { opened: number; resolved: number; avg_hours: number | null };
type RatingK = { avg: number | null; count: number; dist: Record<string, number> };
type BotK = { chats: number; messages: number; client: number; bot: number; staff: number; media: number };
type Analytics = {
  period: string;
  unit: "day" | "month";
  labels: string[];
  kpis: {
    revenue: Money; revenue_prev: Money; mrr: Money;
    leads: LeadK; leads_prev: LeadK;
    installations: number; installations_prev: number;
    tickets: TicketK; tickets_prev: TicketK;
    rating: RatingK; rating_prev: RatingK;
    bot: BotK; bot_prev: BotK;
  };
  series: {
    revenue: Record<string, number[]>;
    leads_created: number[]; leads_won: number[];
    tickets_opened: number[]; tickets_resolved: number[];
    messages: { client: number[]; bot: number[]; staff: number[] };
  };
  funnel: { name: string; kind: string; count: number }[];
  sources: Record<string, number>;
  regions: Record<string, number>;
  installations_by_status: Record<string, number>;
  team: { user_id: number; name: string; leads: number; won: number; tickets: number; resolved: number; payments: number; rating: number | null }[];
};

const PERIODS = ["7d", "30d", "90d", "12m"] as const;
const LOCALE: Record<string, string> = { uz: "uz-Latn", tg: "tg", ru: "ru", en: "en" };
const STATUS_COLORS: Record<string, string> = { trial: "#0ea5e9", active: "#10b981", overdue: "#f43f5e", blocked: "#94a3b8" };

/** Percent change; `null` when there is nothing to compare with. */
function change(now: number, prev: number): number | null {
  if (!prev) return null;
  return Math.round(((now - prev) / prev) * 100);
}

function Delta({ now, prev, lowerIsBetter }: { now: number | null | undefined; prev: number | null | undefined; lowerIsBetter?: boolean }) {
  const { t } = useI18n();
  if (now == null || prev == null) return null;
  const c = change(now, prev);
  if (c === null) return null;
  const good = c === 0 ? null : (c > 0) !== !!lowerIsBetter;
  return (
    <span className={`delta ${good === null ? "flat" : good ? "up" : "down"}`} title={t("an.vsPrev")}>
      {c > 0 ? "▲" : c < 0 ? "▼" : "•"} {Math.abs(c)}%
    </span>
  );
}

function Kpi({ icon, label, value, hint, delta, tone }: {
  icon: string; label: string; value: React.ReactNode; hint?: React.ReactNode; delta?: React.ReactNode; tone: string;
}) {
  return (
    <div className={`card an-kpi t-${tone}`}>
      <div className="an-kpi-head">
        <span className="an-ico"><Icon name={icon} size={16} /></span>
        <span className="label">{label}</span>
        {delta}
      </div>
      <div className="an-value">{value}</div>
      {hint && <div className="an-hint">{hint}</div>}
    </div>
  );
}

function Panel({ title, sub, children, right }: { title: string; sub?: string; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className="card an-panel">
      <div className="an-panel-head">
        <div className="grow"><h3>{title}</h3>{sub && <div className="muted small">{sub}</div>}</div>
        {right}
      </div>
      {children}
    </div>
  );
}

function mainCurrency(m: Money | undefined, series?: Record<string, number[]>): string {
  const keys = new Set([...Object.keys(m ?? {}), ...Object.keys(series ?? {})]);
  if (!keys.size) return "TJS";
  return [...keys].sort((a, b) => Number(m?.[b] ?? 0) - Number(m?.[a] ?? 0))[0];
}

export default function AnalyticsPage() {
  const { t, lang } = useI18n();
  const [params, setParams] = useSearchParams();
  const period = (params.get("period") as (typeof PERIODS)[number]) ?? "30d";
  const { data, error, loading } = useApi<Analytics>("/reports/analytics", { period });

  const locale = LOCALE[lang] ?? "ru";
  const isMonth = data?.unit === "month";
  const tick = (l: string) => {
    if (isMonth) {
      const [y, m] = l.split("-").map(Number);
      return new Intl.DateTimeFormat(locale, { month: "short" }).format(new Date(y, m - 1, 1)).replace(".", "");
    }
    const [, m, d] = l.split("-");
    return `${d}.${m}`;
  };
  const title = (l: string) => {
    if (isMonth) {
      const [y, m] = l.split("-").map(Number);
      return new Intl.DateTimeFormat(locale, { month: "long", year: "numeric" }).format(new Date(y, m - 1, 1));
    }
    const [y, m, d] = l.split("-");
    return `${d}.${m}.${y}`;
  };

  if (error) return <ErrorBox error={error} />;
  const k = data?.kpis;
  const cur = mainCurrency(k?.revenue, data?.series.revenue);
  const revNow = Number(k?.revenue[cur] ?? 0);
  const revPrev = Number(k?.revenue_prev[cur] ?? 0);
  const others = Object.entries(k?.revenue ?? {}).filter(([c, v]) => c !== cur && Number(v));
  const money = (v: number) => compact(v);

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1>{t("nav.analytics")}</h1>
          <div className="sub">{t("an.sub")}</div>
        </div>
        <div className="seg">
          {PERIODS.map((p) => (
            <button key={p} className={period === p ? "on" : ""} onClick={() => setParams({ period: p }, { replace: true })}>{t(`an.period.${p}`)}</button>
          ))}
        </div>
        <Link className="btn" to="/reports"><Icon name="list" size={15} /> {t("an.monthly")}</Link>
      </div>

      {loading && !data ? <Spinner /> : data && k && (
        <>
          <div className="an-hero card">
            <div className="an-hero-text">
              <div className="an-hero-label"><Icon name="wallet" size={15} /> {t("an.revenue")} · {t(`an.period.${period}`)}</div>
              <div className="an-hero-value">{fmtMoney(revNow, cur)}</div>
              <div className="an-hero-meta">
                <Delta now={revNow} prev={revPrev} />
                <span>{t("an.prev")}: {fmtMoney(revPrev, cur)}</span>
              </div>
              {others.length > 0 && <div className="an-hero-more">{others.map(([c, v]) => fmtMoney(v, c)).join(" · ")}</div>}
              <div className="an-hero-mrr">
                <span>MRR</span>
                <b>{Object.keys(k.mrr).length ? Object.entries(k.mrr).map(([c, v]) => fmtMoney(v, c)).join(" · ") : "—"}</b>
              </div>
            </div>
            <div className="an-hero-chart">
              <ColumnChart labels={data.labels} values={data.series.revenue[cur] ?? data.labels.map(() => 0)} color="#2ec5f0"
                tick={tick} title={title} name={t("an.revenue")} format={money} height={190} />
            </div>
          </div>

          <div className="an-kpis">
            <Kpi tone="blue" icon="funnel" label={t("an.newLeads")} value={k.leads.created}
              delta={<Delta now={k.leads.created} prev={k.leads_prev.created} />}
              hint={`${t("an.prev")}: ${k.leads_prev.created}`} />
            <Kpi tone="green" icon="check" label={t("an.won")} value={k.leads.won}
              delta={<Delta now={k.leads.won} prev={k.leads_prev.won} />}
              hint={`${t("an.conversion")}: ${(k.leads.conversion * 100).toFixed(1)}%`} />
            <Kpi tone="aqua" icon="store" label={t("an.installs")} value={k.installations}
              delta={<Delta now={k.installations} prev={k.installations_prev} />}
              hint={`${t("an.prev")}: ${k.installations_prev}`} />
            <Kpi tone="orange" icon="lifebuoy" label={t("an.tickets")} value={k.tickets.opened}
              delta={<Delta now={k.tickets.opened} prev={k.tickets_prev.opened} lowerIsBetter />}
              hint={`${t("an.resolved")}: ${k.tickets.resolved}`} />
            <Kpi tone="violet" icon="clock" label={t("an.resolveTime")}
              value={k.tickets.avg_hours == null ? "—" : k.tickets.avg_hours < 1 ? plural(Math.max(1, Math.round(k.tickets.avg_hours * 60)), "an.min") : plural(Math.round(k.tickets.avg_hours), "an.hours")}
              delta={<Delta now={k.tickets.avg_hours} prev={k.tickets_prev.avg_hours} lowerIsBetter />}
              hint={t("an.resolveTime.hint")} />
            <Kpi tone="yellow" icon="spark" label={t("an.rating")}
              value={k.rating.avg == null ? "—" : <>{k.rating.avg.toFixed(1)} <span className="an-stars">★</span></>}
              delta={<Delta now={k.rating.avg} prev={k.rating_prev.avg} />}
              hint={plural(k.rating.count, "an.ratings")} />
            <Kpi tone="blue" icon="send" label={t("an.chats")} value={k.bot.chats}
              delta={<Delta now={k.bot.chats} prev={k.bot_prev.chats} />}
              hint={`${plural(k.bot.messages, "an.messages")} · ${k.bot.media} ${t("an.media")}`} />
            <Kpi tone="green" icon="users" label={t("an.staffAnswers")} value={k.bot.staff}
              delta={<Delta now={k.bot.staff} prev={k.bot_prev.staff} />}
              hint={k.bot.messages ? `${Math.round((k.bot.staff / k.bot.messages) * 100)}% ${t("an.ofMessages")}` : undefined} />
          </div>

          <div className="an-grid">
            <Panel title={t("an.leadsChart")} sub={t("an.leadsChart.sub")}>
              <LineChart labels={data.labels} tick={tick} title={title} series={[
                { name: t("an.newLeads"), values: data.series.leads_created, color: SERIES[0] },
                { name: t("an.won"), values: data.series.leads_won, color: SERIES[2] },
              ]} />
            </Panel>
            <Panel title={t("an.ticketsChart")} sub={t("an.ticketsChart.sub")}>
              <LineChart labels={data.labels} tick={tick} title={title} series={[
                { name: t("an.opened"), values: data.series.tickets_opened, color: SERIES[1] },
                { name: t("an.resolved"), values: data.series.tickets_resolved, color: SERIES[2] },
              ]} />
            </Panel>
            <Panel title={t("an.botChart")} sub={t("an.botChart.sub")}>
              <LineChart labels={data.labels} tick={tick} title={title} series={[
                { name: t("chat.client"), values: data.series.messages.client, color: SERIES[0] },
                { name: "Cora AI", values: data.series.messages.bot, color: SERIES[1] },
                { name: t("chat.staff"), values: data.series.messages.staff, color: SERIES[2] },
              ]} />
            </Panel>
            <Panel title={t("an.funnel")} sub={t("an.funnel.sub")}>
              <HBars empty={t("common.noData")} items={data.funnel.map((f) => ({ label: stageLabel(f.name), value: f.count }))} />
            </Panel>
          </div>

          <div className="an-grid three">
            <Panel title={t("an.sources")}>
              <HBars empty={t("common.noData")} color={SERIES[0]}
                items={Object.entries(data.sources).sort((a, b) => b[1] - a[1]).slice(0, 7).map(([s, v]) => ({ label: s ? sourceLabel(s) : t("common.notSet"), value: v }))} />
            </Panel>
            <Panel title={t("an.installStatus")} sub={t("an.installStatus.sub")}>
              <SegmentBar empty={t("common.noData")} parts={["active", "trial", "overdue", "blocked"].map((s) => ({
                label: t(`sub.${s}`), value: data.installations_by_status[s] ?? 0, color: STATUS_COLORS[s],
              }))} />
            </Panel>
            <Panel title={t("an.ratingDist")} sub={k.rating.avg == null ? undefined : `${k.rating.avg.toFixed(2)} ★ · ${plural(k.rating.count, "an.ratings")}`}>
              <HBars empty={t("an.noRatings")} color="#f2a600"
                items={k.rating.count ? ["5", "4", "3", "2", "1"].map((s) => ({ label: "★".repeat(Number(s)), value: k.rating.dist[s] ?? 0 })) : []} />
            </Panel>
          </div>

          <Panel title={t("an.team")} sub={t("an.team.sub")}>
            {data.team.length ? (
              <div className="table-wrap">
                <table className="table an-team">
                  <thead>
                    <tr>
                      <th>{t("an.person")}</th>
                      <th className="right">{t("an.leadsCol")}</th>
                      <th className="right">{t("an.won")}</th>
                      <th className="right">{t("an.conversion")}</th>
                      <th className="right">{t("an.tickets")}</th>
                      <th className="right">{t("an.resolved")}</th>
                      <th className="right">{t("an.rating")}</th>
                      <th className="right">{t("an.paymentsCol")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.team.map((r, i) => (
                      <tr key={r.user_id}>
                        <td><span className="an-rank">{i + 1}</span> <b>{r.name}</b></td>
                        <td className="right mono">{r.leads}</td>
                        <td className="right mono">{r.won}</td>
                        <td className="right mono">{r.leads ? `${Math.round((r.won / r.leads) * 100)}%` : "—"}</td>
                        <td className="right mono">{r.tickets}</td>
                        <td className="right mono">{r.resolved}</td>
                        <td className="right mono">{r.rating == null ? "—" : `${r.rating.toFixed(1)} ★`}</td>
                        <td className="right mono">{r.payments}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <div className="muted small viz-empty">{t("common.noData")}</div>}
          </Panel>
        </>
      )}
    </>
  );
}
