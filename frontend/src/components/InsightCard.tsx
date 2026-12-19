import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Compass,
  EyeOff,
  GitBranch,
  MessageSquareWarning,
  RefreshCw,
  RotateCcw,
  Sparkles,
  TrendingUp,
  X,
} from "lucide-react";
import type { Insight, InsightCategory, OverrideAction, UserOverride } from "../types";
import { categoryLabel, CitationChip, ConfidenceBadge, StatusBadge } from "./Badges";

interface InsightCardProps {
  insight: Insight;
  overrides: UserOverride[];
  isGuest: boolean;
  busy: boolean;
  onInspectEvent: (shortId: string, trigger: HTMLButtonElement) => void;
  onChallengeSubmit: (
    insightId: string,
    action: OverrideAction,
    feedback: string,
  ) => Promise<void>;
}

export function InsightCard({
  insight,
  overrides,
  isGuest,
  busy,
  onInspectEvent,
  onChallengeSubmit,
}: InsightCardProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const [modalAction, setModalAction] = useState<OverrideAction>("reshape");
  const [feedback, setFeedback] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const insightOverrides = overrides.filter((o) => o.insight_id === insight.id);
  const isDismissed = insight.status === "dismissed";

  const openModal = (action: OverrideAction) => {
    setModalAction(action);
    setFeedback("");
    dialogRef.current?.showModal();
  };

  const closeModal = () => {
    dialogRef.current?.close();
  };

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const handleClose = () => {
      dialog.returnValue = "";
    };
    dialog.addEventListener("close", handleClose);
    return () => dialog.removeEventListener("close", handleClose);
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned =
      feedback.trim() ||
      (modalAction === "dismiss"
        ? "Dismissed by user as not accurate."
        : modalAction === "restore"
          ? "Restored to active review."
          : "");
    if (!cleaned) return;
    setSubmitting(true);
    try {
      await onChallengeSubmit(insight.id, modalAction, cleaned);
      closeModal();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <article
      className={`rounded-xl border p-5 space-y-4 transition-colors ${
        isDismissed
          ? "border-rule bg-sand/50 opacity-75"
          : "border-rule bg-surface"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1.5 min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <ConfidenceBadge level={insight.confidence} />
            <StatusBadge status={insight.status} />
          </div>
          <h3 className="font-display text-xl font-medium leading-snug text-ink">
            {insight.title}
          </h3>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 shrink-0">
          {!isDismissed ? (
            <>
              <button
                type="button"
                disabled={isGuest || busy}
                onClick={() => openModal("reshape")}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rule-strong bg-paper px-2.5 py-1.5 text-xs font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
              >
                <MessageSquareWarning className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Challenge</span>
              </button>
              <button
                type="button"
                disabled={isGuest || busy}
                onClick={() => openModal("dismiss")}
                className="inline-flex items-center gap-1 rounded-lg border border-rule bg-paper px-2.5 py-1.5 text-xs font-medium text-slate hover:border-crimson hover:text-crimson disabled:opacity-50"
                aria-label={`Dismiss insight: ${insight.title}`}
              >
                <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Dismiss</span>
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={isGuest || busy}
              onClick={() => openModal("restore")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-pine-border bg-pine-soft px-2.5 py-1.5 text-xs font-semibold text-pine hover:bg-pine hover:text-white disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Restore</span>
            </button>
          )}
        </div>
      </div>

      {/* Before -> After reshaped block */}
      {insight.status === "reshaped" && insight.original_claim ? (
        <div className="rounded-lg border border-pine-border bg-pine-soft/45 p-4 space-y-3">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="space-y-1">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted">
                Before (original AI claim)
              </p>
              <p className="text-xs leading-relaxed text-slate line-through decoration-slate/40">
                {insight.original_claim}
              </p>
            </div>
            <div className="space-y-1">
              <p className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-pine">
                <ArrowRight className="h-3 w-3" aria-hidden="true" />
                <span>After (reshaped with your context)</span>
              </p>
              <p className="text-sm leading-relaxed text-ink">{insight.claim}</p>
            </div>
          </div>
          {insightOverrides.length > 0 && (
            <p className="border-t border-pine-border/60 pt-2 text-xs text-slate">
              Latest note:{" "}
              <span className="italic text-ink">
                “{insightOverrides[insightOverrides.length - 1].user_feedback}”
              </span>
            </p>
          )}
        </div>
      ) : (
        <p className="text-sm leading-relaxed text-ink">{insight.claim}</p>
      )}

      {/* Thin-evidence caveat box */}
      {(insight.thin_evidence_note || insight.confidence === "thin_evidence") && (
        <div className="flex items-start gap-2.5 rounded-lg border border-amber-border bg-amber-soft/75 px-3.5 py-2.5 text-xs text-ink">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber mt-0.5" aria-hidden="true" />
          <div>
            <strong className="font-semibold text-amber">Evidence caveat: </strong>
            <span>
              {insight.thin_evidence_note ||
                "Limited source coverage backs this observation. Treat it as a hypothesis worth checking."}
            </span>
          </div>
        </div>
      )}

      {/* Clickable [EV-xxxx] citation chips */}
      <div className="flex flex-wrap items-center gap-2 border-t border-rule/80 pt-3">
        <span className="text-xs font-medium text-muted">Evidence:</span>
        {insight.citations.length === 0 ? (
          <span className="text-xs italic text-amber">No verified source citations</span>
        ) : (
          insight.citations.map((cit) => (
            <CitationChip
              key={`${insight.id}-${cit.event_id}`}
              shortId={cit.short_id}
              isPrivate={cit.is_private}
              onClick={onInspectEvent}
            />
          ))
        )}
      </div>

      {/* Native <dialog> Challenge / Dismiss / Restore Modal */}
      <dialog
        ref={dialogRef}
        aria-labelledby={`challenge-title-${insight.id}`}
      >
        <form onSubmit={handleSubmit} className="p-6 space-y-5">
          <div className="flex items-start justify-between gap-4">
            <div className="space-y-1">
              <h1
                id={`challenge-title-${insight.id}`}
                className="font-display text-2xl font-medium text-ink"
              >
                {modalAction === "reshape"
                  ? "Challenge & reshape insight"
                  : modalAction === "dismiss"
                    ? "Dismiss insight"
                    : "Restore insight"}
              </h1>
              <p className="text-xs text-slate">{insight.title}</p>
            </div>
            <button
              type="button"
              onClick={closeModal}
              className="rounded-lg border border-rule p-1.5 text-slate hover:border-ink hover:text-ink"
              aria-label="Close dialog"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <div className="flex gap-2" role="group" aria-label="Override action">
            {(["reshape", "dismiss", "restore"] as OverrideAction[]).map((act) => {
              const active = modalAction === act;
              return (
                <button
                  key={act}
                  type="button"
                  onClick={() => setModalAction(act)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium capitalize transition-colors ${
                    active
                      ? "border-pine bg-pine-soft text-pine"
                      : "border-rule bg-paper text-slate hover:text-ink"
                  }`}
                >
                  {act}
                </button>
              );
            })}
          </div>

          <div>
            <label
              htmlFor={`feedback-${insight.id}`}
              className="block text-sm font-medium text-ink mb-1.5"
            >
              {modalAction === "reshape"
                ? "What context did the analysis miss?"
                : "Reason (optional)"}
            </label>
            <textarea
              id={`feedback-${insight.id}`}
              rows={4}
              autoFocus
              required={modalAction === "reshape"}
              value={feedback}
              onChange={(e) => setFeedback(e.target.value)}
              placeholder={
                modalAction === "reshape"
                  ? "e.g., August looks quiet because I was on a 3-week sabbatical, not burned out."
                  : "Record why you are updating this insight..."
              }
              className="w-full rounded-lg border border-rule-strong bg-paper px-3.5 py-2.5 text-sm text-ink placeholder:text-muted/80"
            />
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-rule pt-4">
            <button
              type="button"
              onClick={closeModal}
              className="rounded-lg border border-rule-strong bg-surface px-4 py-2 text-xs font-medium text-ink hover:bg-sand"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || (modalAction === "reshape" && !feedback.trim())}
              className="inline-flex items-center gap-1.5 rounded-lg bg-pine px-4 py-2 text-xs font-semibold text-white hover:bg-pine-hover disabled:opacity-55"
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                {submitting
                  ? "Applying..."
                  : modalAction === "reshape"
                    ? "Reshape insight"
                    : modalAction === "dismiss"
                      ? "Confirm dismiss"
                      : "Restore insight"}
              </span>
            </button>
          </div>
        </form>
      </dialog>
    </article>
  );
}

interface InsightsViewProps {
  insights: Insight[];
  overrides: UserOverride[];
  coverageSummary: string | null;
  verificationWarnings: string[];
  lastCached: boolean | null;
  isGuest: boolean;
  busy: boolean;
  onSynthesize: (force: boolean) => Promise<void>;
  onInspectEvent: (shortId: string, trigger: HTMLButtonElement) => void;
  onChallengeSubmit: (
    insightId: string,
    action: OverrideAction,
    feedback: string,
  ) => Promise<void>;
  onContinueToQA: () => void;
}

const GROUPS: Array<{ category: InsightCategory; icon: typeof TrendingUp; description: string }> = [
  {
    category: "pattern",
    icon: TrendingUp,
    description: "Recurring rhythms, drains, and spending or energy correlations.",
  },
  {
    category: "turning_point",
    icon: GitBranch,
    description: "Inflection moments that shifted trajectory during the year.",
  },
  {
    category: "blind_spot",
    icon: Compass,
    description: "Gaps between stated intentions and logged calendar or activity evidence.",
  },
];

export function InsightsView({
  insights,
  overrides,
  coverageSummary,
  verificationWarnings,
  lastCached,
  isGuest,
  busy,
  onSynthesize,
  onInspectEvent,
  onChallengeSubmit,
  onContinueToQA,
}: InsightsViewProps) {
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
        <div className="space-y-1.5">
          <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-tight text-ink">
            Insights &amp; challenge loop
          </h1>
          <p className="text-sm text-slate max-w-prose">
            Every claim is post-verified against workspace timeline records. Click any{" "}
            <code className="font-mono text-xs text-ink">[EV-xxxx]</code> badge to inspect the raw
            entry, or challenge an insight to reshape it.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={isGuest || busy}
            onClick={() => onSynthesize(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rule-strong bg-surface px-3.5 py-2 text-xs font-semibold text-ink hover:border-pine hover:text-pine disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} aria-hidden="true" />
            <span>{busy ? "Synthesizing..." : "Re-synthesize"}</span>
          </button>
          <button
            type="button"
            onClick={onContinueToQA}
            className="rounded-lg bg-pine px-4 py-2 text-sm font-semibold text-white hover:bg-pine-hover"
          >
            Open Q&amp;A &amp; Plan
          </button>
        </div>
      </div>

      {(coverageSummary || lastCached !== null) && (
        <div
          aria-live="polite"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rule bg-sand/60 px-4 py-3 text-xs text-slate"
        >
          <span>{coverageSummary || "Synthesis loaded from active workspace state."}</span>
          {lastCached !== null && (
            <span className="rounded-full border border-rule-strong bg-surface px-2.5 py-0.5 font-mono text-[11px] text-ink">
              {lastCached ? "Cache hit (dataset_hash)" : "Fresh synthesis"}
            </span>
          )}
        </div>
      )}

      {verificationWarnings.length > 0 && (
        <div className="rounded-xl border border-amber-border bg-amber-soft px-4 py-3 space-y-1.5">
          <p className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Citation verifier notes</span>
          </p>
          <ul className="list-disc pl-5 text-xs text-ink space-y-0.5">
            {verificationWarnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {insights.length === 0 ? (
        <div className="rounded-xl border border-dashed border-rule-strong bg-surface p-10 text-center space-y-4">
          <h2 className="font-display text-2xl font-medium text-ink">
            No synthesized insights yet
          </h2>
          <p className="text-sm text-slate max-w-md mx-auto">
            Run grounded synthesis to extract verified Patterns, Turning Points, and Blind Spots
            from your workspace timeline.
          </p>
          <button
            type="button"
            disabled={isGuest || busy}
            onClick={() => onSynthesize(false)}
            className="inline-flex items-center gap-2 rounded-lg bg-pine px-5 py-2.5 text-sm font-semibold text-white hover:bg-pine-hover disabled:opacity-50"
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            <span>{busy ? "Synthesizing..." : "Run synthesis"}</span>
          </button>
        </div>
      ) : (
        <div className="space-y-10">
          {GROUPS.map(({ category, icon: Icon, description }) => {
            const items = insights.filter((i) => i.category === category);
            if (items.length === 0) return null;
            return (
              <section key={category} aria-labelledby={`group-${category}`} className="space-y-4">
                <div className="flex items-baseline justify-between gap-4 border-b border-rule pb-2">
                  <div className="flex items-center gap-2">
                    <Icon className="h-4 w-4 text-pine shrink-0" aria-hidden="true" />
                    <h2
                      id={`group-${category}`}
                      className="font-display text-2xl font-medium text-ink"
                    >
                      {categoryLabel(category)}s
                    </h2>
                    <span className="font-mono text-xs text-muted tabular">({items.length})</span>
                  </div>
                  <p className="hidden sm:block text-xs text-muted">{description}</p>
                </div>

                <div className="grid grid-cols-1 gap-4">
                  {items.map((insight) => (
                    <InsightCard
                      key={insight.id}
                      insight={insight}
                      overrides={overrides}
                      isGuest={isGuest}
                      busy={busy}
                      onInspectEvent={onInspectEvent}
                      onChallengeSubmit={onChallengeSubmit}
                    />
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
