import { AlertTriangle, Calendar, Clock, DollarSign, Lock, Tag } from "lucide-react";
import type { CoverageReport } from "../types";
import { formatCurrency, formatMonthShort } from "../utils/export";
import { sourceTypeLabel } from "./Badges";

interface TimelineHeatmapProps {
  coverage: CoverageReport;
  onContinueToInsights: () => void;
}

export function TimelineHeatmap({ coverage, onContinueToInsights }: TimelineHeatmapProps) {
  const { months, low_coverage_months, missing_source_types, rollups, thin_data_warnings } =
    coverage;
  const maxEvents = Math.max(1, ...months.map((m) => m.total_events));
  const peakSpendValue =
    rollups.peak_spend_month && rollups.monthly_spend[rollups.peak_spend_month]
      ? rollups.monthly_spend[rollups.peak_spend_month]
      : 0;
  const peakWeekHours =
    rollups.peak_meeting_week && rollups.weekly_meeting_hours[rollups.peak_meeting_week]
      ? rollups.weekly_meeting_hours[rollups.peak_meeting_week]
      : 0;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
        <div className="space-y-1.5">
          <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-tight text-ink">
            Coverage &amp; deterministic rollups
          </h1>
          <p className="text-sm text-slate max-w-prose">
            Computed directly from parsed timeline records for {coverage.year} before AI synthesis
            runs, so sparse months and missing categories are surfaced honestly.
          </p>
        </div>
        <button
          type="button"
          onClick={onContinueToInsights}
          className="rounded-lg bg-pine px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-pine-hover"
        >
          View Insights &amp; Challenge
        </button>
      </div>

      {/* Quantitative rollups row */}
      <dl className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-xl border border-rule bg-surface p-4">
          <dt className="flex items-center gap-1.5 text-xs font-medium text-slate">
            <Calendar className="h-3.5 w-3.5 text-pine" aria-hidden="true" />
            <span>Total events</span>
          </dt>
          <dd className="mt-2 font-display text-3xl font-medium text-ink tabular">
            {rollups.total_events}
          </dd>
          <p className="mt-1 text-xs text-muted">
            {months.filter((m) => m.total_events > 0).length} of 12 months populated
          </p>
        </div>

        <div className="rounded-xl border border-rule bg-surface p-4">
          <dt className="flex items-center gap-1.5 text-xs font-medium text-slate">
            <Lock className="h-3.5 w-3.5 text-crimson" aria-hidden="true" />
            <span>Private events</span>
          </dt>
          <dd className="mt-2 font-display text-3xl font-medium text-ink tabular">
            {rollups.private_events}
          </dd>
          <p className="mt-1 text-xs text-muted">
            Stripped automatically before Story export
          </p>
        </div>

        <div className="rounded-xl border border-rule bg-surface p-4">
          <dt className="flex items-center gap-1.5 text-xs font-medium text-slate">
            <DollarSign className="h-3.5 w-3.5 text-pine" aria-hidden="true" />
            <span>Tracked spend</span>
          </dt>
          <dd className="mt-2 font-display text-3xl font-medium text-ink tabular">
            {formatCurrency(rollups.total_spend)}
          </dd>
          <p className="mt-1 text-xs text-muted tabular">
            {rollups.peak_spend_month
              ? `Peak: ${formatMonthShort(rollups.peak_spend_month)} (${formatCurrency(peakSpendValue)})`
              : "No spend records"}
          </p>
        </div>

        <div className="rounded-xl border border-rule bg-surface p-4">
          <dt className="flex items-center gap-1.5 text-xs font-medium text-slate">
            <Clock className="h-3.5 w-3.5 text-pine" aria-hidden="true" />
            <span>Meeting hours</span>
          </dt>
          <dd className="mt-2 font-display text-3xl font-medium text-ink tabular">
            {rollups.total_meeting_hours.toFixed(1)}
            <span className="ml-1 font-sans text-sm font-normal text-muted">hrs</span>
          </dd>
          <p className="mt-1 text-xs text-muted tabular">
            {rollups.peak_meeting_week
              ? `Peak week: ${rollups.peak_meeting_week} (${peakWeekHours.toFixed(1)}h)`
              : "No calendar durations"}
          </p>
        </div>
      </dl>

      {/* 12-month coverage chart */}
      <figure className="rounded-xl border border-rule bg-surface p-6">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
          <div>
            <figcaption className="font-display text-xl font-medium text-ink">
              12-month artifact density ({coverage.year})
            </figcaption>
            <p className="text-xs text-slate mt-0.5">
              Months with fewer than 3 entries or missing source categories are flagged as thin
              coverage.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-4 text-xs text-slate">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-pine" aria-hidden="true" />
              <span>Adequate coverage</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-sm bg-amber" aria-hidden="true" />
              <span>Low coverage</span>
            </span>
          </div>
        </div>

        <div
          role="list"
          aria-label={`Monthly event counts for ${coverage.year}`}
          className="grid grid-cols-6 gap-2.5 sm:grid-cols-12 items-end pt-4"
        >
          {months.map((m) => {
            const heightPct = m.total_events === 0 ? 4 : Math.max(12, (m.total_events / maxEvents) * 100);
            const label = formatMonthShort(m.month);
            const desc = `${label} ${coverage.year}: ${m.total_events} ${m.total_events === 1 ? "event" : "events"}${m.low_coverage ? ", low coverage warning" : ""}${m.note ? `. ${m.note}` : ""}`;

            return (
              <div
                key={m.month}
                role="listitem"
                aria-label={desc}
                className="flex flex-col items-center gap-2 group"
              >
                <div className="relative flex h-40 w-full items-end justify-center rounded-md bg-paper/80 px-1 pt-6 pb-0 border border-rule/60">
                  <span
                    className={`absolute top-1.5 font-mono text-[11px] font-medium tabular ${
                      m.low_coverage ? "text-amber" : "text-slate"
                    }`}
                    aria-hidden="true"
                  >
                    {m.total_events}
                  </span>
                  <div
                    className={`w-full max-w-9 rounded-t-md transition-all ${
                      m.low_coverage
                        ? "bg-amber/85 group-hover:bg-amber"
                        : "bg-pine/85 group-hover:bg-pine"
                    }`}
                    style={{ height: `${heightPct}%` }}
                  />
                </div>
                <div className="flex flex-col items-center gap-0.5 text-center">
                  <span className="font-mono text-xs font-medium text-ink">{label}</span>
                  {m.low_coverage ? (
                    <span className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-amber">
                      <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
                      <span>Low</span>
                    </span>
                  ) : (
                    <span className="text-[10px] text-muted" aria-hidden="true">
                      OK
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Accessible tabular breakdown */}
        <details className="mt-6 border-t border-rule pt-4">
          <summary className="cursor-pointer text-xs font-medium text-slate hover:text-ink">
            View accessible monthly data table
          </summary>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <caption className="sr-only">Monthly coverage breakdown for {coverage.year}</caption>
              <thead>
                <tr className="border-b border-rule text-muted">
                  <th scope="col" className="py-2 pr-4 font-semibold">Month</th>
                  <th scope="col" className="py-2 px-3 font-semibold">Events</th>
                  <th scope="col" className="py-2 px-3 font-semibold">Status</th>
                  <th scope="col" className="py-2 px-3 font-semibold">Spend</th>
                  <th scope="col" className="py-2 pl-3 font-semibold">Missing categories</th>
                </tr>
              </thead>
              <tbody>
                {months.map((m) => (
                  <tr key={m.month} className="border-b border-rule/60">
                    <th scope="row" className="py-2 pr-4 font-mono font-medium text-ink tabular">
                      {m.month}
                    </th>
                    <td className="py-2 px-3 font-mono tabular text-ink">{m.total_events}</td>
                    <td className="py-2 px-3">
                      {m.low_coverage ? (
                        <span className="inline-flex items-center gap-1 font-medium text-amber">
                          <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                          <span>Low coverage</span>
                        </span>
                      ) : (
                        <span className="text-pine font-medium">Adequate</span>
                      )}
                    </td>
                    <td className="py-2 px-3 font-mono tabular text-slate">
                      {rollups.monthly_spend[m.month]
                        ? formatCurrency(rollups.monthly_spend[m.month])
                        : "—"}
                    </td>
                    <td className="py-2 pl-3 text-slate">
                      {m.missing_categories.length > 0
                        ? m.missing_categories.map(sourceTypeLabel).join(", ")
                        : "None"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </figure>

      {/* Thin-data caveats + Top tags */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section
          aria-labelledby="thin-data-heading"
          className="lg:col-span-7 rounded-xl border border-amber-border bg-amber-soft/70 p-5 space-y-3"
        >
          <div className="flex items-center gap-2 text-amber">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <h2 id="thin-data-heading" className="font-display text-lg font-medium text-ink">
              Plain-English data gap caveats
            </h2>
          </div>

          {thin_data_warnings.length === 0 && low_coverage_months.length === 0 ? (
            <p className="text-sm text-slate">
              Every month has adequate event coverage across your active source categories.
            </p>
          ) : (
            <ul className="space-y-2 text-sm text-ink">
              {thin_data_warnings.map((warning, idx) => (
                <li key={idx} className="flex items-start gap-2.5">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber" aria-hidden="true" />
                  <span>{warning}</span>
                </li>
              ))}
              {missing_source_types.length > 0 && (
                <li className="flex items-start gap-2.5 text-slate">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber" aria-hidden="true" />
                  <span>
                    No files uploaded for:{" "}
                    <strong className="text-ink">
                      {missing_source_types.map(sourceTypeLabel).join(", ")}
                    </strong>
                    .
                  </span>
                </li>
              )}
            </ul>
          )}
        </section>

        <section
          aria-labelledby="top-tags-heading"
          className="lg:col-span-5 rounded-xl border border-rule bg-surface p-5 space-y-3"
        >
          <div className="flex items-center gap-2">
            <Tag className="h-4 w-4 text-pine shrink-0" aria-hidden="true" />
            <h2 id="top-tags-heading" className="font-display text-lg font-medium text-ink">
              Top recurring tags
            </h2>
          </div>

          {rollups.top_tags.length === 0 ? (
            <p className="text-sm text-muted">No tags detected yet across parsed records.</p>
          ) : (
            <ul className="space-y-2">
              {rollups.top_tags.slice(0, 8).map(([tag, count]) => {
                const maxTag = rollups.top_tags[0]?.[1] || 1;
                const widthPct = Math.max(10, Math.round((count / maxTag) * 100));
                return (
                  <li key={tag} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-ink">{tag}</span>
                      <span className="font-mono text-muted tabular">{count}</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-sand">
                      <div
                        className="h-full rounded-full bg-pine/75"
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
