import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertTriangle,
  Download,
  FileText,
  Globe,
  Lock,
  ShieldCheck,
  Sparkles,
  Users,
} from "lucide-react";
import type { ShareableStory, StoryTone } from "../types";
import { downloadStoryHtml, downloadStoryMarkdown } from "../utils/export";

interface StoryStudioProps {
  stories: ShareableStory[];
  privateEventCount: number;
  privateKeywordCount: number;
  isGuest: boolean;
  busy: boolean;
  onGenerateStory: (tone: StoryTone) => Promise<ShareableStory | null>;
}

const TONES: Array<{
  id: StoryTone;
  label: string;
  description: string;
  icon: typeof Lock;
}> = [
  {
    id: "personal",
    label: "Personal Reflection",
    description: "Honest, grounded essay written for your own archive.",
    icon: Lock,
  },
  {
    id: "team_retro",
    label: "Team Retrospective",
    description: "Structured summary of wins, friction, and next-year guardrails.",
    icon: Users,
  },
  {
    id: "public_post",
    label: "Public / LinkedIn Post",
    description: "Concise, share-ready narrative with sensitive details stripped.",
    icon: Globe,
  },
];

export function StoryStudio({
  stories,
  privateEventCount,
  privateKeywordCount,
  isGuest,
  busy,
  onGenerateStory,
}: StoryStudioProps) {
  const [tone, setTone] = useState<StoryTone>("public_post");
  const [activeStoryId, setActiveStoryId] = useState<string | null>(stories[0]?.id ?? null);

  useEffect(() => {
    if (stories.length > 0 && !stories.some((s) => s.id === activeStoryId)) {
      setActiveStoryId(stories[0].id);
    }
  }, [stories, activeStoryId]);

  const activeStory = stories.find((s) => s.id === activeStoryId) ?? stories[0] ?? null;

  const handleGenerate = async () => {
    const created = await onGenerateStory(tone);
    if (created) setActiveStoryId(created.id);
  };

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
        <div className="space-y-1.5">
          <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-tight text-ink">
            Story Studio &amp; privacy gate
          </h1>
          <p className="text-sm text-slate max-w-prose">
            Private events, private files, and restricted keywords are stripped by deterministic
            code <em>before</em> the model generates your narrative, then scanned again afterward.
          </p>
        </div>

        <button
          type="button"
          disabled={isGuest || busy}
          onClick={handleGenerate}
          className="inline-flex items-center gap-2 rounded-lg bg-pine px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-pine-hover disabled:opacity-50"
        >
          <Sparkles className="h-4 w-4" aria-hidden="true" />
          <span>{busy ? "Filtering & generating..." : "Generate redacted story"}</span>
        </button>
      </div>

      {/* Tone Picker */}
      <fieldset className="space-y-3">
        <legend className="text-xs font-semibold uppercase tracking-wider text-muted">
          Choose narrative tone
        </legend>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {TONES.map((item) => {
            const Icon = item.icon;
            const selected = tone === item.id;
            return (
              <label
                key={item.id}
                className={`cursor-pointer rounded-xl border p-4 transition-colors ${
                  selected
                    ? "border-pine bg-pine-soft/65"
                    : "border-rule bg-surface hover:border-rule-strong"
                }`}
              >
                <input
                  type="radio"
                  name="story-tone"
                  value={item.id}
                  checked={selected}
                  onChange={() => setTone(item.id)}
                  className="sr-only"
                />
                <div className="flex items-center gap-2 text-sm font-semibold text-ink">
                  <Icon
                    className={`h-4 w-4 shrink-0 ${selected ? "text-pine" : "text-slate"}`}
                    aria-hidden="true"
                  />
                  <span>{item.label}</span>
                </div>
                <p className="mt-1.5 text-xs text-slate leading-relaxed">{item.description}</p>
              </label>
            );
          })}
        </div>
        <p className="text-xs text-muted tabular">
          Pre-flight privacy rule set: <strong className="text-ink">{privateEventCount}</strong>{" "}
          private event{privateEventCount === 1 ? "" : "s"} and{" "}
          <strong className="text-ink">{privateKeywordCount}</strong> restricted keyword
          {privateKeywordCount === 1 ? "" : "s"} armed for stripping.
        </p>
      </fieldset>

      {!activeStory ? (
        <div className="rounded-xl border border-dashed border-rule-strong bg-surface p-10 text-center space-y-3">
          <FileText className="mx-auto h-6 w-6 text-slate" aria-hidden="true" />
          <h2 className="font-display text-2xl font-medium text-ink">
            Ready to generate your shareable story
          </h2>
          <p className="text-sm text-slate max-w-md mx-auto">
            Pick a tone above and run the privacy-gated generator. You will receive a verifiable
            Privacy Audit Banner and XSS-safe Markdown &amp; HTML exports.
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Privacy Audit Banner */}
          <section
            aria-label="Privacy Audit Report"
            className={`rounded-xl border p-5 space-y-4 ${
              activeStory.privacy_audit.leaks_detected === 0
                ? "border-pine-border bg-pine-soft/75"
                : "border-amber-border bg-amber-soft"
            }`}
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                {activeStory.privacy_audit.leaks_detected === 0 ? (
                  <ShieldCheck className="h-5 w-5 shrink-0 text-pine mt-0.5" aria-hidden="true" />
                ) : (
                  <AlertTriangle className="h-5 w-5 shrink-0 text-amber mt-0.5" aria-hidden="true" />
                )}
                <div className="space-y-1">
                  <h2 className="font-display text-lg font-medium text-ink">
                    Privacy Gate Audit
                  </h2>
                  <p className="text-sm text-ink">{activeStory.privacy_audit.summary_banner}</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => downloadStoryMarkdown(activeStory)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rule-strong bg-surface px-3 py-1.5 text-xs font-semibold text-ink hover:border-pine hover:text-pine"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Export .md</span>
                </button>
                <button
                  type="button"
                  onClick={() => downloadStoryHtml(activeStory)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-pine px-3 py-1.5 text-xs font-semibold text-white hover:bg-pine-hover"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Export printable HTML</span>
                </button>
              </div>
            </div>

            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4 border-t border-pine-border/60 pt-4 text-xs">
              <div>
                <dt className="text-muted">Excluded events</dt>
                <dd className="mt-0.5 font-mono text-lg font-medium text-ink tabular">
                  {activeStory.privacy_audit.excluded_events}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Excluded insights</dt>
                <dd className="mt-0.5 font-mono text-lg font-medium text-ink tabular">
                  {activeStory.privacy_audit.excluded_insights}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Redacted keywords</dt>
                <dd className="mt-0.5 font-mono text-lg font-medium text-ink tabular">
                  {activeStory.privacy_audit.redacted_keywords}
                </dd>
              </div>
              <div>
                <dt className="text-muted">Leaks detected</dt>
                <dd
                  className={`mt-0.5 font-mono text-lg font-medium tabular ${
                    activeStory.privacy_audit.leaks_detected === 0 ? "text-pine" : "text-crimson"
                  }`}
                >
                  {activeStory.privacy_audit.leaks_detected}
                </dd>
              </div>
            </dl>
          </section>

          {/* Story version selector if multiple */}
          {stories.length > 1 && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-muted">Generated drafts:</span>
              {stories.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setActiveStoryId(s.id)}
                  className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                    s.id === activeStory.id
                      ? "border-pine bg-pine-soft text-pine"
                      : "border-rule bg-surface text-slate hover:text-ink"
                  }`}
                >
                  {s.tone.replace("_", " ")} · {s.title.slice(0, 28)}
                </button>
              ))}
            </div>
          )}

          {/* XSS-safe Markdown preview (NO rehype-raw) */}
          <article className="rounded-xl border border-rule bg-surface px-6 py-8 sm:px-10 sm:py-10">
            <div className="mb-4 flex items-center justify-between gap-2 border-b border-rule pb-3 text-xs text-muted">
              <span className="capitalize font-medium">{activeStory.tone.replace("_", " ")}</span>
              <span>XSS-safe Markdown preview</span>
            </div>
            <div className="story-prose">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{activeStory.markdown_body}</ReactMarkdown>
            </div>
          </article>
        </div>
      )}
    </div>
  );
}
