import { useState, type FormEvent } from "react";
import { AlertTriangle, Send, Square, Sparkles } from "lucide-react";
import type { QAMessage, TimelineEvent } from "../types";
import { useQAStream } from "../api/useQAStream";
import { CitationChip } from "./Badges";

interface QAChatProps {
  workspaceId: string;
  workspaceType: "personal" | "team";
  messages: QAMessage[];
  eventsByShortId: Map<string, TimelineEvent>;
  onMessageCommitted: (userMsg: QAMessage, assistantMsg: QAMessage) => void;
  onInspectEvent: (shortId: string, trigger: HTMLButtonElement) => void;
}

function renderWithCitations(
  text: string,
  eventsByShortId: Map<string, TimelineEvent>,
  onInspectEvent: (shortId: string, trigger: HTMLButtonElement) => void,
) {
  const parts = text.split(/(\[EV-\d{4,}\])/g);
  return parts.map((part, idx) => {
    const match = /^\[(EV-\d{4,})\]$/.exec(part);
    if (!match) {
      return <span key={idx}>{part}</span>;
    }
    const shortId = match[1];
    const event = eventsByShortId.get(shortId);
    return (
      <span key={idx} className="inline-block align-baseline mx-0.5">
        <CitationChip
          shortId={shortId}
          isPrivate={event?.is_private}
          onClick={onInspectEvent}
        />
      </span>
    );
  });
}

export function QAChat({
  workspaceId,
  workspaceType,
  messages,
  eventsByShortId,
  onMessageCommitted,
  onInspectEvent,
}: QAChatProps) {
  const [question, setQuestion] = useState("");
  const stream = useQAStream(workspaceId, onMessageCommitted);

  const starterPrompts =
    workspaceType === "team"
      ? [
          "What drove scope creep and release-week fatigue this year?",
          "How reliable is our Q3 retrospective evidence?",
          "Which calendar weeks had the heaviest meeting load?",
        ]
      : [
          "When did my biggest energy drains and spend spikes happen?",
          "What happened in August? Do we have enough evidence?",
          "How did dropping a client in June change the second half of the year?",
        ];

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!question.trim() || stream.isStreaming) return;
    const toAsk = question;
    setQuestion("");
    await stream.ask(toAsk);
  };

  return (
    <section
      aria-labelledby="qa-heading"
      className="flex flex-col rounded-xl border border-rule bg-surface overflow-hidden"
    >
      <div className="border-b border-rule px-5 py-4 flex items-center justify-between gap-3">
        <div>
          <h2 id="qa-heading" className="font-display text-2xl font-medium text-ink">
            Ask about your year
          </h2>
          <p className="text-xs text-slate">
            Streaming Q&amp;A retrieves relevant timeline records and flags sparse data honestly.
          </p>
        </div>
        <span className="hidden sm:inline-flex items-center gap-1 rounded-full border border-rule bg-paper px-2.5 py-1 text-[11px] font-mono text-muted">
          <Sparkles className="h-3 w-3 text-pine" aria-hidden="true" />
          <span>SSE + BM25</span>
        </span>
      </div>

      {/* Transcript */}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="flex-1 min-h-[280px] max-h-[480px] overflow-y-auto px-5 py-5 space-y-4 bg-paper/45"
      >
        {messages.length === 0 && !stream.isStreaming && (
          <div className="space-y-4 py-4">
            <p className="text-sm text-slate">
              Try asking about a specific month, spending spike, decision, or data gap:
            </p>
            <div className="flex flex-col gap-2">
              {starterPrompts.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => stream.ask(prompt)}
                  className="text-left rounded-lg border border-rule-strong bg-surface px-3.5 py-2.5 text-sm text-ink transition-colors hover:border-pine hover:bg-pine-soft/40"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[88%] rounded-xl px-4 py-3 text-sm leading-relaxed space-y-2 ${
                msg.role === "user"
                  ? "bg-pine text-white"
                  : "border border-rule bg-surface text-ink"
              }`}
            >
              {msg.role === "assistant" && msg.thin_evidence && (
                <div className="inline-flex items-center gap-1.5 rounded-full border border-amber-border bg-amber-soft px-2.5 py-0.5 text-[11px] font-medium text-amber">
                  <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
                  <span>Thin evidence for this question</span>
                </div>
              )}

              <div className="whitespace-pre-wrap">
                {msg.role === "assistant"
                  ? renderWithCitations(msg.content, eventsByShortId, onInspectEvent)
                  : msg.content}
              </div>

              {msg.role === "assistant" && msg.cited_event_ids.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 border-t border-rule/80 pt-2">
                  <span className="text-[11px] font-medium text-muted">Sources:</span>
                  {msg.cited_event_ids.map((id) => (
                    <CitationChip
                      key={`${msg.id}-${id}`}
                      shortId={id}
                      isPrivate={eventsByShortId.get(id)?.is_private}
                      onClick={onInspectEvent}
                    />
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}

        {stream.isStreaming && (
          <div className="flex justify-start">
            <div className="max-w-[88%] rounded-xl border border-pine-border bg-surface px-4 py-3 text-sm leading-relaxed text-ink space-y-2">
              {stream.thinEvidence && (
                <div className="inline-flex items-center gap-1.5 rounded-full border border-amber-border bg-amber-soft px-2.5 py-0.5 text-[11px] font-medium text-amber">
                  <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
                  <span>Thin evidence detected in retrieved context</span>
                </div>
              )}

              <div className="whitespace-pre-wrap">
                {stream.streamingText
                  ? renderWithCitations(stream.streamingText, eventsByShortId, onInspectEvent)
                  : "Retrieving grounded timeline entries..."}
              </div>

              {stream.retrievedEventIds.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 border-t border-rule/70 pt-2">
                  <span className="text-[11px] text-muted">Retrieved:</span>
                  {stream.retrievedEventIds.slice(0, 8).map((id) => (
                    <CitationChip
                      key={`stream-${id}`}
                      shortId={id}
                      isPrivate={eventsByShortId.get(id)?.is_private}
                      onClick={onInspectEvent}
                    />
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {stream.error && (
          <div
            role="alert"
            className="rounded-lg border border-crimson-border bg-crimson-soft px-3.5 py-2.5 text-xs text-crimson"
          >
            {stream.error}
          </div>
        )}
      </div>

      {/* Composer */}
      <form onSubmit={handleSubmit} className="border-t border-rule bg-surface p-3.5 flex gap-2">
        <label htmlFor="qa-question-input" className="sr-only">
          Ask a question about your year
        </label>
        <input
          id="qa-question-input"
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={stream.isStreaming}
          placeholder="Ask about a month, pattern, decision, or gap..."
          className="flex-1 rounded-lg border border-rule-strong bg-paper px-3.5 py-2 text-sm text-ink placeholder:text-muted/80 disabled:opacity-60"
        />
        {stream.isStreaming ? (
          <button
            type="button"
            onClick={stream.cancel}
            className="inline-flex items-center gap-1.5 rounded-lg border border-crimson-border bg-crimson-soft px-3.5 py-2 text-xs font-semibold text-crimson hover:bg-crimson hover:text-white"
          >
            <Square className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Stop</span>
          </button>
        ) : (
          <button
            type="submit"
            disabled={!question.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-pine px-4 py-2 text-xs font-semibold text-white hover:bg-pine-hover disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Ask</span>
          </button>
        )}
      </form>
    </section>
  );
}
