import { useEffect, useState } from "react";
import { Plus, Save, ShieldAlert, Sparkles, Trash2 } from "lucide-react";
import type {
  Guardrail,
  HabitRule,
  Insight,
  QuarterlyFocus,
  YearAheadPlan,
  YearAheadPlanData,
} from "../types";

interface PlanBuilderProps {
  plan: YearAheadPlan | null;
  targetYearDefault: number;
  insights: Insight[];
  isGuest: boolean;
  busy: boolean;
  onGeneratePlan: (targetYear: number) => Promise<void>;
  onSavePlan: (targetYear: number, data: YearAheadPlanData) => Promise<void>;
}

const ACTION_BADGE: Record<HabitRule["action"], string> = {
  stop: "border-crimson-border bg-crimson-soft text-crimson",
  start: "border-pine-border bg-pine-soft text-pine",
  continue: "border-rule-strong bg-sand text-ink",
};

export function PlanBuilder({
  plan,
  targetYearDefault,
  insights,
  isGuest,
  busy,
  onGeneratePlan,
  onSavePlan,
}: PlanBuilderProps) {
  const [draft, setDraft] = useState<YearAheadPlanData | null>(plan?.plan ?? null);
  const [targetYear, setTargetYear] = useState<number>(plan?.target_year ?? targetYearDefault);
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    setDraft(plan?.plan ?? null);
    setTargetYear(plan?.target_year ?? targetYearDefault);
    setDirty(false);
  }, [plan, targetYearDefault]);

  const insightTitleMap = new Map(insights.map((i) => [i.id, i.title]));

  const updateQuarter = (index: number, patch: Partial<QuarterlyFocus>) => {
    if (!draft) return;
    const next = [...draft.quarterly_focus];
    next[index] = { ...next[index], ...patch };
    setDraft({ ...draft, quarterly_focus: next });
    setDirty(true);
  };

  const updateHabit = (index: number, patch: Partial<HabitRule>) => {
    if (!draft) return;
    const next = [...draft.habit_rules];
    next[index] = { ...next[index], ...patch };
    setDraft({ ...draft, habit_rules: next });
    setDirty(true);
  };

  const removeHabit = (index: number) => {
    if (!draft) return;
    setDraft({
      ...draft,
      habit_rules: draft.habit_rules.filter((_, i) => i !== index),
    });
    setDirty(true);
  };

  const addHabit = () => {
    if (!draft) return;
    setDraft({
      ...draft,
      habit_rules: [
        ...draft.habit_rules,
        { action: "start", rule: "", rationale: "", linked_insight_ids: [] },
      ],
    });
    setDirty(true);
  };

  const updateGuardrail = (index: number, patch: Partial<Guardrail>) => {
    if (!draft) return;
    const next = [...draft.guardrails];
    next[index] = { ...next[index], ...patch };
    setDraft({ ...draft, guardrails: next });
    setDirty(true);
  };

  const removeGuardrail = (index: number) => {
    if (!draft) return;
    setDraft({
      ...draft,
      guardrails: draft.guardrails.filter((_, i) => i !== index),
    });
    setDirty(true);
  };

  const addGuardrail = () => {
    if (!draft) return;
    setDraft({
      ...draft,
      guardrails: [
        ...draft.guardrails,
        { trigger: "", response_action: "", linked_insight_ids: [] },
      ],
    });
    setDirty(true);
  };

  const handleSave = async () => {
    if (!draft) return;
    await onSavePlan(targetYear, draft);
    setDirty(false);
  };

  return (
    <section
      aria-labelledby="plan-heading"
      className="rounded-xl border border-rule bg-surface p-5 space-y-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-rule pb-4">
        <div>
          <h2 id="plan-heading" className="font-display text-2xl font-medium text-ink">
            {targetYear} Year-Ahead plan
          </h2>
          <p className="text-xs text-slate">
            Editable quarterly themes, habit rules, and early-warning guardrails linked to your
            confirmed insights.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isGuest || busy}
            onClick={() => onGeneratePlan(targetYear)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-pine-border bg-pine-soft px-3 py-1.5 text-xs font-semibold text-pine hover:bg-pine hover:text-white disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{busy ? "Working..." : draft ? "Regenerate" : "Generate plan"}</span>
          </button>

          {draft && (
            <button
              type="button"
              disabled={isGuest || busy || !dirty}
              onClick={handleSave}
              className="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-pine-hover disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{dirty ? "Save changes" : "Saved"}</span>
            </button>
          )}
        </div>
      </div>

      {!draft ? (
        <div className="rounded-lg border border-dashed border-rule-strong bg-paper/70 p-8 text-center space-y-3">
          <p className="text-sm text-slate">
            Generate a concrete {targetYear} roadmap derived directly from active and reshaped
            insights.
          </p>
          <button
            type="button"
            disabled={isGuest || busy}
            onClick={() => onGeneratePlan(targetYear)}
            className="inline-flex items-center gap-2 rounded-lg bg-pine px-4 py-2 text-xs font-semibold text-white hover:bg-pine-hover disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{busy ? "Generating..." : `Generate ${targetYear} plan`}</span>
          </button>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Quarterly Focus */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Quarterly focus (Q1–Q4)
            </h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {draft.quarterly_focus.map((qf, idx) => (
                <div
                  key={qf.quarter}
                  className="rounded-lg border border-rule bg-paper/70 p-3.5 space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded-md bg-pine px-2 py-0.5 font-mono text-xs font-semibold text-white">
                      {qf.quarter}
                    </span>
                    {qf.linked_insight_ids.length > 0 && (
                      <span className="text-[11px] text-muted tabular">
                        {qf.linked_insight_ids.length} linked
                      </span>
                    )}
                  </div>
                  <label className="sr-only" htmlFor={`q-theme-${qf.quarter}`}>
                    {qf.quarter} theme
                  </label>
                  <input
                    id={`q-theme-${qf.quarter}`}
                    type="text"
                    disabled={isGuest}
                    value={qf.theme}
                    onChange={(e) => updateQuarter(idx, { theme: e.target.value })}
                    className="w-full rounded-md border border-rule-strong bg-surface px-2.5 py-1.5 text-sm font-medium text-ink disabled:opacity-75"
                  />
                  <label className="sr-only" htmlFor={`q-obj-${qf.quarter}`}>
                    {qf.quarter} objectives (one per line)
                  </label>
                  <textarea
                    id={`q-obj-${qf.quarter}`}
                    rows={3}
                    disabled={isGuest}
                    value={qf.objectives.join("\n")}
                    onChange={(e) =>
                      updateQuarter(idx, {
                        objectives: e.target.value.split("\n"),
                      })
                    }
                    className="w-full rounded-md border border-rule bg-surface px-2.5 py-1.5 text-xs text-slate leading-relaxed disabled:opacity-75"
                  />
                  {qf.linked_insight_ids.length > 0 && (
                    <div className="flex flex-wrap gap-1 pt-1">
                      {qf.linked_insight_ids.map((id) => (
                        <span
                          key={id}
                          className="rounded-full border border-rule-strong bg-surface px-2 py-0.5 text-[10px] text-slate truncate max-w-full"
                        >
                          {insightTitleMap.get(id) ?? id}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Stop / Start / Continue */}
          <div className="space-y-3 border-t border-rule pt-5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
                Stop / Start / Continue habits
              </h3>
              <button
                type="button"
                disabled={isGuest}
                onClick={addHabit}
                className="inline-flex items-center gap-1 rounded-md border border-rule-strong bg-paper px-2 py-1 text-[11px] font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
              >
                <Plus className="h-3 w-3" aria-hidden="true" />
                <span>Add rule</span>
              </button>
            </div>
            <div className="space-y-2.5">
              {draft.habit_rules.map((hr, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-rule bg-paper/60 p-3 space-y-2"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="sr-only" htmlFor={`habit-action-${idx}`}>
                      Habit action
                    </label>
                    <select
                      id={`habit-action-${idx}`}
                      disabled={isGuest}
                      value={hr.action}
                      onChange={(e) =>
                        updateHabit(idx, { action: e.target.value as HabitRule["action"] })
                      }
                      className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold uppercase ${ACTION_BADGE[hr.action]}`}
                    >
                      <option value="stop">Stop</option>
                      <option value="start">Start</option>
                      <option value="continue">Continue</option>
                    </select>
                    <label className="sr-only" htmlFor={`habit-rule-${idx}`}>
                      Habit rule
                    </label>
                    <input
                      id={`habit-rule-${idx}`}
                      type="text"
                      disabled={isGuest}
                      value={hr.rule}
                      onChange={(e) => updateHabit(idx, { rule: e.target.value })}
                      placeholder="Concrete habit rule..."
                      className="flex-1 min-w-[180px] rounded-md border border-rule-strong bg-surface px-2.5 py-1 text-sm text-ink"
                    />
                    <button
                      type="button"
                      disabled={isGuest}
                      onClick={() => removeHabit(idx)}
                      aria-label={`Remove habit rule ${idx + 1}`}
                      className="rounded-md p-1 text-muted hover:text-crimson disabled:opacity-40"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  <label className="sr-only" htmlFor={`habit-rationale-${idx}`}>
                    Habit rationale
                  </label>
                  <input
                    id={`habit-rationale-${idx}`}
                    type="text"
                    disabled={isGuest}
                    value={hr.rationale}
                    onChange={(e) => updateHabit(idx, { rationale: e.target.value })}
                    placeholder="Why this matters based on last year..."
                    className="w-full rounded-md border border-rule bg-surface px-2.5 py-1 text-xs text-slate"
                  />
                </div>
              ))}
            </div>
          </div>

          {/* Early-Warning Guardrails */}
          <div className="space-y-3 border-t border-rule pt-5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
                <ShieldAlert className="h-3.5 w-3.5 text-amber" aria-hidden="true" />
                <span>Early-warning guardrails</span>
              </h3>
              <button
                type="button"
                disabled={isGuest}
                onClick={addGuardrail}
                className="inline-flex items-center gap-1 rounded-md border border-rule-strong bg-paper px-2 py-1 text-[11px] font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
              >
                <Plus className="h-3 w-3" aria-hidden="true" />
                <span>Add guardrail</span>
              </button>
            </div>

            <div className="space-y-2.5">
              {draft.guardrails.map((gr, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-amber-border/80 bg-amber-soft/50 p-3 space-y-2"
                >
                  <div className="flex items-center gap-2">
                    <label className="text-[11px] font-semibold text-amber shrink-0" htmlFor={`gr-trigger-${idx}`}>
                      If:
                    </label>
                    <input
                      id={`gr-trigger-${idx}`}
                      type="text"
                      disabled={isGuest}
                      value={gr.trigger}
                      onChange={(e) => updateGuardrail(idx, { trigger: e.target.value })}
                      placeholder="Weekly meetings exceed 18 hours..."
                      className="flex-1 rounded-md border border-amber-border bg-surface px-2.5 py-1 text-xs text-ink"
                    />
                    <button
                      type="button"
                      disabled={isGuest}
                      onClick={() => removeGuardrail(idx)}
                      aria-label={`Remove guardrail ${idx + 1}`}
                      className="rounded-md p-1 text-muted hover:text-crimson disabled:opacity-40"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  <div className="flex items-center gap-2">
                    <label className="text-[11px] font-semibold text-pine shrink-0" htmlFor={`gr-resp-${idx}`}>
                      Then:
                    </label>
                    <input
                      id={`gr-resp-${idx}`}
                      type="text"
                      disabled={isGuest}
                      value={gr.response_action}
                      onChange={(e) => updateGuardrail(idx, { response_action: e.target.value })}
                      placeholder="Cancel low-priority recurring syncs for two weeks."
                      className="flex-1 rounded-md border border-rule-strong bg-surface px-2.5 py-1 text-xs text-ink"
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
