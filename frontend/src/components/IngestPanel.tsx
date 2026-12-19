import { useRef, useState, type DragEvent, type FormEvent } from "react";
import {
  AlertCircle,
  Lock,
  Plus,
  RotateCcw,
  Search,
  ShieldAlert,
  Unlock,
  Upload,
  X,
} from "lucide-react";
import type {
  DemoPreset,
  SourceFile,
  SourceType,
  TimelineEvent,
  WorkspaceSummary,
  WorkspaceType,
} from "../types";
import { formatBytes } from "../utils/export";
import { PrivacyBadge, SourceTypeIcon, sourceTypeLabel } from "./Badges";

const ALLOWED_EXTS = [".csv", ".ics", ".md", ".txt", ".json"];
const MAX_FILE_BYTES = 5 * 1024 * 1024;

interface IngestPanelProps {
  workspace: WorkspaceSummary;
  workspaces: WorkspaceSummary[];
  files: SourceFile[];
  events: TimelineEvent[];
  isGuest: boolean;
  busy: boolean;
  onSelectWorkspace: (workspaceId: string) => void;
  onCreateWorkspace: (name: string, type: WorkspaceType, year: number) => Promise<void>;
  onResetDemo: (preset: DemoPreset) => Promise<void>;
  onUploadFile: (file: File, sourceType?: SourceType) => Promise<void>;
  onToggleFilePrivacy: (fileId: string, isPrivate: boolean) => Promise<void>;
  onToggleEventPrivacy: (eventId: string, isPrivate: boolean) => Promise<void>;
  onSaveKeywords: (keywords: string[]) => Promise<void>;
  onInspectEvent: (shortId: string, trigger: HTMLButtonElement) => void;
  onContinueToCoverage: () => void;
}

export function IngestPanel({
  workspace,
  workspaces,
  files,
  events,
  isGuest,
  busy,
  onSelectWorkspace,
  onCreateWorkspace,
  onResetDemo,
  onUploadFile,
  onToggleFilePrivacy,
  onToggleEventPrivacy,
  onSaveKeywords,
  onInspectEvent,
  onContinueToCoverage,
}: IngestPanelProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [selectedSourceType, setSelectedSourceType] = useState<SourceType | "">("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [keywordInput, setKeywordInput] = useState("");
  const [eventFilter, setEventFilter] = useState("");
  const [onlyPrivate, setOnlyPrivate] = useState(false);

  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newWsName, setNewWsName] = useState("");
  const [newWsType, setNewWsType] = useState<WorkspaceType>("personal");

  const validateAndUpload = async (file: File) => {
    setUploadError(null);
    const lowerName = file.name.toLowerCase();
    const extValid = ALLOWED_EXTS.some((ext) => lowerName.endsWith(ext));
    if (!extValid) {
      setUploadError(
        `Unsupported file type for "${file.name}". Please upload ${ALLOWED_EXTS.join(", ")}.`,
      );
      return;
    }
    if (file.size === 0) {
      setUploadError(`"${file.name}" is empty.`);
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setUploadError(
        `"${file.name}" (${formatBytes(file.size)}) exceeds the 5 MB per-file limit.`,
      );
      return;
    }
    await onUploadFile(file, selectedSourceType || undefined);
  };

  const handleDrop = async (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    if (isGuest || busy) return;
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) {
      await validateAndUpload(dropped);
    }
  };

  const handleAddKeyword = async (e: FormEvent) => {
    e.preventDefault();
    const normalized = keywordInput.trim().toLowerCase();
    if (!normalized) return;
    if (workspace.private_keywords.includes(normalized)) {
      setKeywordInput("");
      return;
    }
    setKeywordInput("");
    await onSaveKeywords([...workspace.private_keywords, normalized]);
  };

  const handleRemoveKeyword = async (kw: string) => {
    await onSaveKeywords(workspace.private_keywords.filter((item) => item !== kw));
  };

  const handleCreateSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = newWsName.trim();
    if (!trimmed) return;
    await onCreateWorkspace(trimmed, newWsType, workspace.year || 2026);
    setNewWsName("");
    setShowCreateForm(false);
  };

  const filteredEvents = events.filter((ev) => {
    if (onlyPrivate && !ev.is_private) return false;
    const q = eventFilter.trim().toLowerCase();
    if (!q) return true;
    return (
      ev.short_id.toLowerCase().includes(q) ||
      ev.title.toLowerCase().includes(q) ||
      ev.content.toLowerCase().includes(q) ||
      ev.event_date.includes(q) ||
      ev.tags.some((t) => t.toLowerCase().includes(q))
    );
  });

  const privateEventCount = events.filter((ev) => ev.is_private).length;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
        <div className="space-y-1.5">
          <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-tight text-ink">
            Ingest &amp; privacy triage
          </h1>
          <p className="text-sm text-slate max-w-prose">
            Upload yearly artifacts and mark private files, individual entries, or restricted
            keywords before running synthesis or exporting a shareable story.
          </p>
        </div>
        <button
          type="button"
          onClick={onContinueToCoverage}
          className="rounded-lg bg-pine px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-pine-hover"
        >
          Inspect Coverage
        </button>
      </div>

      {isGuest && (
        <div
          role="status"
          className="flex items-start gap-3 rounded-xl border border-amber-border bg-amber-soft px-4 py-3 text-sm text-ink"
        >
          <ShieldAlert className="h-4 w-4 shrink-0 text-amber mt-0.5" aria-hidden="true" />
          <p>
            <strong>Read-Only Guest mode:</strong> Uploads, workspace creation, demo resets, and
            privacy edits are disabled so seeded evaluator data stays intact. Sign in with an
            Evaluator account for full write access.
          </p>
        </div>
      )}

      {/* Workspace selector & Demo reset */}
      <section
        aria-labelledby="workspace-bar-heading"
        className="rounded-xl border border-rule bg-surface p-5 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="workspace-bar-heading" className="font-display text-xl font-medium text-ink">
            Active workspace
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={isGuest || busy}
              onClick={() => onResetDemo("personal_2026")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule-strong bg-paper px-3 py-1.5 text-xs font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Reset personal_2026</span>
            </button>
            <button
              type="button"
              disabled={isGuest || busy}
              onClick={() => onResetDemo("team_2026")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule-strong bg-paper px-3 py-1.5 text-xs font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Reset team_2026</span>
            </button>
            <button
              type="button"
              disabled={isGuest || busy}
              onClick={() => setShowCreateForm((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-pine-border bg-pine-soft px-3 py-1.5 text-xs font-semibold text-pine hover:bg-pine hover:text-white disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>New workspace</span>
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label htmlFor="workspace-select" className="text-xs font-medium text-slate">
            Switch workspace:
          </label>
          <select
            id="workspace-select"
            value={workspace.id}
            onChange={(e) => onSelectWorkspace(e.target.value)}
            className="rounded-lg border border-rule-strong bg-paper px-3 py-1.5 text-sm text-ink focus:border-pine"
          >
            {workspaces.map((ws) => (
              <option key={ws.id} value={ws.id}>
                {ws.name} ({ws.workspace_type}, {ws.year}) — {ws.event_count} events
              </option>
            ))}
          </select>
        </div>

        {showCreateForm && !isGuest && (
          <form
            onSubmit={handleCreateSubmit}
            className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border border-rule bg-paper p-4"
          >
            <div className="flex-1 min-w-[200px]">
              <label htmlFor="new-ws-name" className="block text-xs font-medium text-ink mb-1">
                Workspace name
              </label>
              <input
                id="new-ws-name"
                type="text"
                required
                value={newWsName}
                onChange={(e) => setNewWsName(e.target.value)}
                placeholder="e.g., 2026 Engineering Journal"
                className="w-full rounded-lg border border-rule-strong bg-surface px-3 py-1.5 text-sm text-ink"
              />
            </div>
            <div>
              <label htmlFor="new-ws-type" className="block text-xs font-medium text-ink mb-1">
                Type
              </label>
              <select
                id="new-ws-type"
                value={newWsType}
                onChange={(e) => setNewWsType(e.target.value as WorkspaceType)}
                className="rounded-lg border border-rule-strong bg-surface px-3 py-1.5 text-sm text-ink"
              >
                <option value="personal">Personal</option>
                <option value="team">Team</option>
              </select>
            </div>
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-pine px-4 py-1.5 text-sm font-semibold text-white hover:bg-pine-hover disabled:opacity-55"
            >
              Create
            </button>
          </form>
        )}
      </section>

      {/* Upload Dropzone + Private Keywords */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section
          aria-labelledby="upload-heading"
          className="lg:col-span-7 rounded-xl border border-rule bg-surface p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="upload-heading" className="font-display text-xl font-medium text-ink">
              Upload artifacts
            </h2>
            <div className="flex items-center gap-2">
              <label htmlFor="source-type-override" className="text-xs text-slate">
                Category:
              </label>
              <select
                id="source-type-override"
                value={selectedSourceType}
                onChange={(e) => setSelectedSourceType(e.target.value as SourceType | "")}
                className="rounded-md border border-rule-strong bg-paper px-2 py-1 text-xs text-ink"
              >
                <option value="">Auto-detect</option>
                <option value="journal">Journal</option>
                <option value="calendar">Calendar</option>
                <option value="expense">Expense</option>
                <option value="project_log">Project Log</option>
                <option value="retro">Retro</option>
              </select>
            </div>
          </div>

          <div
            onDragOver={(e) => {
              e.preventDefault();
              if (!isGuest) setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
            className={`rounded-xl border border-dashed p-8 text-center transition-colors ${
              dragActive
                ? "border-pine bg-pine-soft/70"
                : "border-rule-strong bg-paper/70"
            } ${isGuest ? "opacity-65" : ""}`}
          >
            <Upload className="mx-auto h-6 w-6 text-pine" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium text-ink">
              Drop a file here, or choose one from your computer
            </p>
            <p className="mt-1 text-xs text-muted">
              Supports <span className="font-mono">.csv, .ics, .md, .txt, .json</span> · Max 5 MB
              per file
            </p>

            <input
              ref={fileInputRef}
              id="artifact-file-input"
              type="file"
              accept=".csv,.ics,.md,.txt,.json"
              disabled={isGuest || busy}
              className="sr-only"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) await validateAndUpload(file);
              }}
            />

            <button
              type="button"
              disabled={isGuest || busy}
              onClick={() => fileInputRef.current?.click()}
              className="mt-4 inline-flex items-center gap-2 rounded-lg border border-pine bg-surface px-4 py-2 text-xs font-semibold text-pine transition-colors hover:bg-pine hover:text-white disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{busy ? "Uploading..." : "Choose file"}</span>
            </button>
          </div>

          {uploadError && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-crimson-border bg-crimson-soft px-3 py-2 text-xs text-crimson"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{uploadError}</span>
            </div>
          )}
        </section>

        {/* Private Keywords Chip Editor */}
        <section
          aria-labelledby="keywords-heading"
          className="lg:col-span-5 rounded-xl border border-rule bg-surface p-5 space-y-4"
        >
          <div>
            <h2 id="keywords-heading" className="font-display text-xl font-medium text-ink">
              Restricted keywords
            </h2>
            <p className="mt-1 text-xs text-slate">
              Events matching these words (whole-word, case-insensitive) are excluded by code
              before Story generation and scanned again after.
            </p>
          </div>

          <form onSubmit={handleAddKeyword} className="flex gap-2">
            <label htmlFor="keyword-input" className="sr-only">
              Add a restricted keyword
            </label>
            <input
              id="keyword-input"
              type="text"
              disabled={isGuest || busy}
              value={keywordInput}
              onChange={(e) => setKeywordInput(e.target.value)}
              placeholder="e.g., salary, medical, divorce"
              className="flex-1 rounded-lg border border-rule-strong bg-paper px-3 py-2 text-sm text-ink placeholder:text-muted/80 disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={isGuest || busy || !keywordInput.trim()}
              className="inline-flex items-center gap-1 rounded-lg bg-pine px-3 py-2 text-xs font-semibold text-white hover:bg-pine-hover disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Add</span>
            </button>
          </form>

          {workspace.private_keywords.length === 0 ? (
            <p className="text-xs text-muted italic">No restricted keywords configured yet.</p>
          ) : (
            <ul className="flex flex-wrap gap-2" aria-label="Configured restricted keywords">
              {workspace.private_keywords.map((kw) => (
                <li
                  key={kw}
                  className="inline-flex items-center gap-1.5 rounded-full border border-crimson-border bg-crimson-soft px-3 py-1 text-xs font-medium text-crimson"
                >
                  <Lock className="h-3 w-3 shrink-0" aria-hidden="true" />
                  <span>{kw}</span>
                  <button
                    type="button"
                    disabled={isGuest || busy}
                    onClick={() => handleRemoveKeyword(kw)}
                    aria-label={`Remove restricted keyword ${kw}`}
                    className="rounded-full p-0.5 hover:bg-crimson/15 disabled:opacity-50"
                  >
                    <X className="h-3 w-3" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}

          <p className="text-xs text-muted border-t border-rule pt-3 tabular">
            Currently marked private: <strong className="text-ink">{privateEventCount}</strong> of{" "}
            <strong className="text-ink">{events.length}</strong> timeline entries.
          </p>
        </section>
      </div>

      {/* Uploaded Source Files */}
      <section aria-labelledby="files-heading" className="rounded-xl border border-rule bg-surface">
        <div className="border-b border-rule px-5 py-4 flex items-center justify-between gap-3">
          <h2 id="files-heading" className="font-display text-xl font-medium text-ink">
            Source files ({files.length})
          </h2>
          <span className="text-xs text-muted">
            Marking a file private cascades to all of its child events.
          </span>
        </div>

        {files.length === 0 ? (
          <div className="p-6 text-sm text-muted">
            No files uploaded yet. Upload an artifact above or reset a demo workspace.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm border-collapse">
              <caption className="sr-only">Uploaded source files and privacy settings</caption>
              <thead>
                <tr className="border-b border-rule bg-paper/70 text-xs font-semibold text-muted">
                  <th scope="col" className="py-2.5 px-5">Filename</th>
                  <th scope="col" className="py-2.5 px-3">Category</th>
                  <th scope="col" className="py-2.5 px-3">Events</th>
                  <th scope="col" className="py-2.5 px-3">Size</th>
                  <th scope="col" className="py-2.5 px-3">Privacy</th>
                  <th scope="col" className="py-2.5 px-5 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {files.map((file) => (
                  <tr key={file.id} className="border-b border-rule/70 last:border-b-0">
                    <th scope="row" className="py-3 px-5 font-mono text-xs font-medium text-ink">
                      {file.filename}
                    </th>
                    <td className="py-3 px-3 text-xs text-slate">
                      <span className="inline-flex items-center gap-1.5">
                        <SourceTypeIcon sourceType={file.source_type} className="h-3.5 w-3.5 text-pine" />
                        <span>{sourceTypeLabel(file.source_type)}</span>
                      </span>
                    </td>
                    <td className="py-3 px-3 font-mono text-xs tabular text-ink">
                      {file.event_count}
                    </td>
                    <td className="py-3 px-3 font-mono text-xs tabular text-slate">
                      {formatBytes(file.size_bytes)}
                    </td>
                    <td className="py-3 px-3">
                      <PrivacyBadge isPrivate={file.is_private} />
                    </td>
                    <td className="py-3 px-5 text-right">
                      <button
                        type="button"
                        disabled={isGuest || busy}
                        onClick={() => onToggleFilePrivacy(file.id, !file.is_private)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-rule-strong bg-paper px-2.5 py-1 text-xs font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
                        aria-label={`${file.is_private ? "Mark shareable" : "Mark private"} for file ${file.filename}`}
                      >
                        {file.is_private ? (
                          <>
                            <Unlock className="h-3 w-3" aria-hidden="true" />
                            <span>Make shareable</span>
                          </>
                        ) : (
                          <>
                            <Lock className="h-3 w-3" aria-hidden="true" />
                            <span>Mark private</span>
                          </>
                        )}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Event-level Privacy Triage */}
      <section aria-labelledby="events-triage-heading" className="rounded-xl border border-rule bg-surface">
        <div className="border-b border-rule px-5 py-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 id="events-triage-heading" className="font-display text-xl font-medium text-ink">
              Timeline events ({filteredEvents.length} of {events.length})
            </h2>
            <p className="text-xs text-muted">
              Toggle privacy per event or click any event ID to inspect the exact source snippet.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted"
                aria-hidden="true"
              />
              <label htmlFor="event-filter" className="sr-only">
                Filter timeline events
              </label>
              <input
                id="event-filter"
                type="search"
                value={eventFilter}
                onChange={(e) => setEventFilter(e.target.value)}
                placeholder="Filter by ID, date, title, tag..."
                className="rounded-lg border border-rule-strong bg-paper pl-8 pr-3 py-1.5 text-xs text-ink placeholder:text-muted/80"
              />
            </div>
            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate cursor-pointer">
              <input
                type="checkbox"
                checked={onlyPrivate}
                onChange={(e) => setOnlyPrivate(e.target.checked)}
                className="rounded border-rule-strong accent-pine"
              />
              <span>Private only</span>
            </label>
          </div>
        </div>

        <div className="max-h-96 overflow-y-auto divide-y divide-rule/70">
          {filteredEvents.length === 0 ? (
            <p className="p-6 text-sm text-muted">No matching timeline entries found.</p>
          ) : (
            filteredEvents.map((ev) => (
              <div
                key={ev.id}
                className={`flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-sm ${
                  ev.is_private ? "bg-crimson-soft/30" : ""
                }`}
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={(e) => onInspectEvent(ev.short_id, e.currentTarget)}
                      className="rounded border border-rule-strong bg-sand px-1.5 py-0.5 font-mono text-[11px] font-medium text-ink tabular hover:border-pine hover:text-pine"
                    >
                      [{ev.short_id}]
                    </button>
                    <span className="font-mono text-xs text-muted tabular">{ev.event_date}</span>
                    <span className="text-xs text-slate">{sourceTypeLabel(ev.source_type)}</span>
                    <PrivacyBadge isPrivate={ev.is_private} />
                  </div>
                  <p className="truncate font-medium text-ink">{ev.title}</p>
                </div>

                <button
                  type="button"
                  disabled={isGuest || busy}
                  onClick={() => onToggleEventPrivacy(ev.id, !ev.is_private)}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-rule-strong bg-surface px-2.5 py-1.5 text-xs font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
                  aria-label={`${ev.is_private ? "Mark shareable" : "Mark private"} for event ${ev.short_id}`}
                >
                  {ev.is_private ? (
                    <>
                      <Unlock className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Shareable</span>
                    </>
                  ) : (
                    <>
                      <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Private</span>
                    </>
                  )}
                </button>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  );
}
