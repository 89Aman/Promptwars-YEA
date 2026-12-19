import { useEffect, useRef } from "react";
import { Calendar, Lock, Tag, Unlock, X } from "lucide-react";
import type { TimelineEvent } from "../types";
import { PrivacyBadge, SourceTypeIcon, sourceTypeLabel } from "./Badges";

interface EvidenceDrawerProps {
  event: TimelineEvent | null;
  shortIdFallback: string | null;
  isGuest: boolean;
  updatingPrivacy: boolean;
  onClose: () => void;
  onTogglePrivacy: (eventId: string, nextPrivate: boolean) => Promise<void>;
}

export function EvidenceDrawer({
  event,
  shortIdFallback,
  isGuest,
  updatingPrivacy,
  onClose,
  onTogglePrivacy,
}: EvidenceDrawerProps) {
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const isOpen = Boolean(event || shortIdFallback);

  useEffect(() => {
    if (!isOpen) return;
    closeBtnRef.current?.focus();

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const metricEntries = event ? Object.entries(event.metrics ?? {}) : [];

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-ink/35 backdrop-blur-[1px]"
        aria-hidden="true"
        onClick={onClose}
      />

      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="evidence-drawer-title"
        className="relative z-10 flex h-full w-full max-w-lg flex-col border-l border-rule-strong bg-surface shadow-2xl"
      >
        <div className="flex items-start justify-between gap-4 border-b border-rule px-6 py-5">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md border border-rule-strong bg-sand px-2 py-0.5 font-mono text-xs font-medium text-ink tabular">
                {event ? event.short_id : shortIdFallback}
              </span>
              {event && <PrivacyBadge isPrivate={event.is_private} />}
            </div>
            <h2
              id="evidence-drawer-title"
              className="font-display text-2xl font-medium leading-snug text-ink"
            >
              {event ? event.title : "Source entry unavailable"}
            </h2>
          </div>

          <button
            ref={closeBtnRef}
            type="button"
            onClick={onClose}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-rule text-slate transition-colors hover:border-ink hover:text-ink"
            aria-label="Close evidence drawer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-6 space-y-6">
          {!event ? (
            <p className="text-sm text-slate">
              This citation reference (<code className="font-mono">{shortIdFallback}</code>) could
              not be located in the current workspace timeline. It may have been removed or reset.
            </p>
          ) : (
            <>
              <dl className="grid grid-cols-2 gap-4 rounded-lg border border-rule bg-paper p-4 text-sm">
                <div>
                  <dt className="text-xs font-medium text-muted">Date</dt>
                  <dd className="mt-1 inline-flex items-center gap-1.5 font-mono text-xs text-ink tabular">
                    <Calendar className="h-3.5 w-3.5 text-slate" aria-hidden="true" />
                    <span>{event.event_date}</span>
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-muted">Source type</dt>
                  <dd className="mt-1 inline-flex items-center gap-1.5 text-xs font-medium text-ink">
                    <SourceTypeIcon sourceType={event.source_type} className="h-3.5 w-3.5 text-pine" />
                    <span>{sourceTypeLabel(event.source_type)}</span>
                  </dd>
                </div>
              </dl>

              <section aria-labelledby="evidence-snippet-heading" className="space-y-2">
                <h3
                  id="evidence-snippet-heading"
                  className="text-xs font-semibold uppercase tracking-wider text-muted"
                >
                  Exact source snippet
                </h3>
                <div className="rounded-lg border border-rule bg-paper p-4 text-sm leading-relaxed text-ink whitespace-pre-wrap">
                  {event.content}
                </div>
              </section>

              {metricEntries.length > 0 && (
                <section aria-labelledby="evidence-metrics-heading" className="space-y-2">
                  <h3
                    id="evidence-metrics-heading"
                    className="text-xs font-semibold uppercase tracking-wider text-muted"
                  >
                    Parsed metrics
                  </h3>
                  <dl className="grid grid-cols-2 gap-2.5">
                    {metricEntries.map(([key, value]) => (
                      <div
                        key={key}
                        className="rounded-lg border border-rule bg-surface px-3 py-2"
                      >
                        <dt className="text-xs text-muted">{key.replaceAll("_", " ")}</dt>
                        <dd className="mt-0.5 font-mono text-sm font-medium text-ink tabular">
                          {String(value)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </section>
              )}

              {event.tags.length > 0 && (
                <section aria-labelledby="evidence-tags-heading" className="space-y-2">
                  <h3
                    id="evidence-tags-heading"
                    className="text-xs font-semibold uppercase tracking-wider text-muted"
                  >
                    Tags
                  </h3>
                  <ul className="flex flex-wrap gap-1.5">
                    {event.tags.map((tag) => (
                      <li
                        key={tag}
                        className="inline-flex items-center gap-1 rounded-full border border-rule bg-sand px-2.5 py-0.5 text-xs text-slate"
                      >
                        <Tag className="h-3 w-3 shrink-0" aria-hidden="true" />
                        <span>{tag}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          )}
        </div>

        {event && (
          <div className="border-t border-rule bg-paper px-6 py-4 flex items-center justify-between gap-4">
            <div className="text-xs text-slate">
              {event.is_private
                ? "Excluded deterministically from shareable stories."
                : "Eligible for inclusion in generated stories unless matched by a keyword."}
            </div>
            <button
              type="button"
              disabled={isGuest || updatingPrivacy}
              onClick={() => onTogglePrivacy(event.id, !event.is_private)}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold transition-colors disabled:opacity-55 disabled:cursor-not-allowed ${
                event.is_private
                  ? "border-pine-border bg-pine-soft text-pine hover:bg-pine hover:text-white"
                  : "border-crimson-border bg-crimson-soft text-crimson hover:bg-crimson hover:text-white"
              }`}
            >
              {event.is_private ? (
                <>
                  <Unlock className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{updatingPrivacy ? "Saving..." : "Mark shareable"}</span>
                </>
              ) : (
                <>
                  <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{updatingPrivacy ? "Saving..." : "Mark private"}</span>
                </>
              )}
            </button>
          </div>
        )}
      </aside>
    </div>
  );
}
