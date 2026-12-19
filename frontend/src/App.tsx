import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  BarChart3,
  BookOpen,
  CheckCircle2,
  FolderUp,
  Lock,
  LogOut,
  MessageSquareText,
  Sparkles,
  UserCheck,
} from "lucide-react";
import { api, ApiError } from "./api/client";
import type {
  BatchUploadResponse,
  OverrideAction,
  QAMessage,
  ShareableStory,
  SourceType,
  StageId,
  StoryTone,
  TimelineEvent,
  UserPublic,
  WorkspaceState,
  WorkspaceSummary,
  WorkspaceType,
  YearAheadPlanData,
} from "./types";
import { LoginScreen } from "./components/LoginScreen";
import { IngestPanel } from "./components/IngestPanel";
import { InsightsView } from "./components/InsightCard";
import { EvidenceDrawer } from "./components/EvidenceDrawer";

const TimelineHeatmap = lazy(() =>
  import("./components/TimelineHeatmap").then((m) => ({ default: m.TimelineHeatmap })),
);
const QAChat = lazy(() =>
  import("./components/QAChat").then((m) => ({ default: m.QAChat })),
);
const PlanBuilder = lazy(() =>
  import("./components/PlanBuilder").then((m) => ({ default: m.PlanBuilder })),
);
const StoryStudio = lazy(() =>
  import("./components/StoryStudio").then((m) => ({ default: m.StoryStudio })),
);

const STAGE_FALLBACK = (
  <div role="status" aria-live="polite" className="py-12 text-center text-sm text-slate">
    Loading view...
  </div>
);

const STAGES: Array<{ id: StageId; label: string; shortLabel: string; icon: typeof FolderUp }> = [
  { id: "ingest", label: "Ingest & Privacy", shortLabel: "Ingest", icon: FolderUp },
  { id: "coverage", label: "Coverage & Rollups", shortLabel: "Coverage", icon: BarChart3 },
  { id: "insights", label: "Insights & Challenge", shortLabel: "Insights", icon: Sparkles },
  { id: "qa_plan", label: "Q&A & Plan", shortLabel: "Q&A & Plan", icon: MessageSquareText },
  { id: "story", label: "Story Studio", shortLabel: "Story", icon: BookOpen },
];

export default function App() {
  const [authLoading, setAuthLoading] = useState(true);
  const [user, setUser] = useState<UserPublic | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [wsState, setWsState] = useState<WorkspaceState | null>(null);
  const [stage, setStage] = useState<StageId>("coverage");
  const [qaPlanTab, setQaPlanTab] = useState<"qa" | "plan">("qa");

  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState<string | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  // Synthesis metadata
  const [coverageSummary, setCoverageSummary] = useState<string | null>(null);
  const [verificationWarnings, setVerificationWarnings] = useState<string[]>([]);
  const [lastCached, setLastCached] = useState<boolean | null>(null);

  // Evidence Drawer state + focus restoration
  const [drawerShortId, setDrawerShortId] = useState<string | null>(null);
  const drawerTriggerRef = useRef<HTMLButtonElement | null>(null);

  const showToast = useCallback((kind: "ok" | "error", text: string) => {
    setBanner({ kind, text });
    if (kind === "ok") {
      window.setTimeout(() => {
        setBanner((prev) => (prev?.text === text ? null : prev));
      }, 5000);
    }
  }, []);

  const loadWorkspaceState = useCallback(
    async (workspaceId: string) => {
      const state = await api.getWorkspaceState(workspaceId);
      setWsState(state);
      setActiveWorkspaceId(workspaceId);
      setWorkspaces((prev) =>
        prev.some((w) => w.id === state.workspace.id)
          ? prev.map((w) => (w.id === state.workspace.id ? state.workspace : w))
          : [...prev, state.workspace],
      );
      setCoverageSummary(null);
      setVerificationWarnings([]);
      setLastCached(null);
    },
    [],
  );

  // Bootstrap auth session on load
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await api.me();
        if (!active) return;
        setUser(res.user);
        setWorkspaces(res.workspaces);
        if (res.workspaces.length > 0) {
          await loadWorkspaceState(res.workspaces[0].id);
        }
      } catch (err) {
        if (!active) return;
        // 401 simply means unauthenticated
        if (!(err instanceof ApiError && err.status === 401)) {
          // leave unauthenticated
        }
      } finally {
        if (active) setAuthLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [loadWorkspaceState]);

  // Keep page title reflective of active stage
  useEffect(() => {
    const activeStage = STAGES.find((s) => s.id === stage);
    if (!user) {
      document.title = "Sign In | Year-in-Review Analyst";
    } else if (wsState && activeStage) {
      document.title = `${activeStage.label} · ${wsState.workspace.name} | Year-in-Review Analyst`;
    }
  }, [user, wsState, stage]);

  const eventsByShortId = useMemo(() => {
    const map = new Map<string, TimelineEvent>();
    for (const ev of wsState?.events ?? []) {
      map.set(ev.short_id, ev);
    }
    return map;
  }, [wsState?.events]);

  const drawerEvent = drawerShortId ? eventsByShortId.get(drawerShortId) ?? null : null;

  const handleInspectEvent = useCallback((shortId: string, trigger: HTMLButtonElement) => {
    drawerTriggerRef.current = trigger;
    setDrawerShortId(shortId);
  }, []);

  const handleCloseDrawer = useCallback(() => {
    setDrawerShortId(null);
    const trigger = drawerTriggerRef.current;
    drawerTriggerRef.current = null;
    if (trigger && trigger.isConnected) {
      window.requestAnimationFrame(() => trigger.focus());
    }
  }, []);

  const handleLogin = async (email: string, password: string) => {
    setBusy(true);
    setAuthError(null);
    try {
      const res = await api.login(email, password);
      setUser(res.user);
      setWorkspaces(res.workspaces);
      if (res.workspaces.length > 0) {
        await loadWorkspaceState(res.workspaces[0].id);
      }
      setStage("ingest");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (email: string, password: string, displayName: string) => {
    setBusy(true);
    setAuthError(null);
    try {
      const res = await api.register(email, password, displayName);
      setUser(res.user);
      setWorkspaces(res.workspaces);
      if (res.workspaces.length > 0) {
        await loadWorkspaceState(res.workspaces[0].id);
      }
      setStage("ingest");
      showToast("ok", "Account created. Upload your files to begin your review.");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Unable to create account.");
    } finally {
      setBusy(false);
    }
  };

  const handleLogout = async () => {
    setBusy(true);
    try {
      await api.logout();
    } catch {
      // clear local state regardless
    } finally {
      setUser(null);
      setWorkspaces([]);
      setActiveWorkspaceId(null);
      setWsState(null);
      setDrawerShortId(null);
      setBanner(null);
      setBusy(false);
    }
  };

  const handleSelectWorkspace = async (workspaceId: string) => {
    if (workspaceId === activeWorkspaceId) return;
    setBusy(true);
    setBanner(null);
    try {
      await loadWorkspaceState(workspaceId);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to switch workspace.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateWorkspace = async (name: string, type: WorkspaceType, year: number) => {
    setBusy(true);
    try {
      const created = await api.createWorkspace({ name, workspace_type: type, year });
      setWorkspaces((prev) => [created, ...prev]);
      await loadWorkspaceState(created.id);
      showToast("ok", `Created workspace "${created.name}".`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to create workspace.");
    } finally {
      setBusy(false);
    }
  };

  const handleUploadBatch = async (
    files: File[],
    sourceType?: SourceType,
  ): Promise<BatchUploadResponse> => {
    if (!wsState) {
      throw new Error("No active workspace selected.");
    }
    const res = await api.uploadFilesBatch(wsState.workspace.id, files, sourceType);

    setWsState((prev) => {
      if (!prev) return prev;
      const existingFileIds = new Set(prev.files.map((f) => f.id));
      const newFiles = res.files.filter((f) => !existingFileIds.has(f.id));
      const existingEventIds = new Set(prev.events.map((ev) => ev.id));
      const newEvents = res.events.filter((ev) => !existingEventIds.has(ev.id));
      return {
        ...prev,
        workspace: res.workspace ?? prev.workspace,
        files: [...prev.files, ...newFiles],
        events: [...prev.events, ...newEvents],
        coverage: res.coverage,
      };
    });

    if (res.workspace) {
      const updatedWs = res.workspace;
      setWorkspaces((prev) =>
        prev.map((w) => (w.id === updatedWs.id ? updatedWs : w)),
      );
    }

    const okCount = res.results.filter((r) => r.status === "ok").length;
    const dupCount = res.results.filter((r) => r.status === "duplicate").length;
    const errCount = res.results.filter((r) => r.status === "error").length;

    const summaryParts: string[] = [];
    if (okCount > 0) summaryParts.push(`${okCount} uploaded`);
    if (dupCount > 0) summaryParts.push(`${dupCount} duplicate`);
    if (errCount > 0) summaryParts.push(`${errCount} failed`);
    if (summaryParts.length > 0) {
      showToast(errCount > 0 && okCount === 0 ? "error" : "ok", `Batch complete: ${summaryParts.join(", ")}.`);
    }

    return res;
  };

  const handleToggleFilePrivacy = async (fileId: string, isPrivate: boolean) => {
    if (!wsState) return;
    setBusy(true);
    try {
      await api.updatePrivacy(wsState.workspace.id, {
        file_updates: [{ file_id: fileId, is_private: isPrivate }],
      });
      await loadWorkspaceState(wsState.workspace.id);
      showToast("ok", `File marked ${isPrivate ? "private" : "shareable"}.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to update file privacy.");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleEventPrivacy = async (eventId: string, isPrivate: boolean) => {
    if (!wsState) return;
    setBusy(true);
    try {
      await api.updatePrivacy(wsState.workspace.id, {
        event_updates: [{ event_id: eventId, is_private: isPrivate }],
      });
      await loadWorkspaceState(wsState.workspace.id);
      showToast("ok", `Event marked ${isPrivate ? "private" : "shareable"}.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to update event privacy.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveKeywords = async (keywords: string[]) => {
    if (!wsState) return;
    setBusy(true);
    try {
      const res = await api.updatePrivacy(wsState.workspace.id, {
        private_keywords: keywords,
      });
      setWsState((prev) => (prev ? { ...prev, workspace: res.workspace } : prev));
      setWorkspaces((prev) =>
        prev.map((w) => (w.id === res.workspace.id ? res.workspace : w)),
      );
      showToast("ok", "Updated restricted keywords.");
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to update keywords.");
    } finally {
      setBusy(false);
    }
  };

  const handleSynthesize = async (force: boolean) => {
    if (!wsState) return;
    setBusy(true);
    setBusyLabel("Synthesizing insights with live Gemini 3.5 — usually 25–40s.");
    try {
      const res = await api.synthesize(wsState.workspace.id, force);
      setWsState((prev) => (prev ? { ...prev, insights: res.insights } : prev));
      setCoverageSummary(res.coverage_summary);
      setVerificationWarnings(res.verification_warnings);
      setLastCached(res.cached);
      showToast(
        "ok",
        res.cached
          ? "Loaded verified synthesis from cache."
          : `Synthesized ${res.insights.length} grounded insights.`,
      );
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Synthesis failed.");
    } finally {
      setBusy(false);
      setBusyLabel(null);
    }
  };

  const handleChallengeSubmit = async (
    insightId: string,
    action: OverrideAction,
    userFeedback: string,
  ) => {
    if (!wsState) return;
    setBusy(true);
    setBusyLabel(
      action === "reshape"
        ? "Reshaping insight with live Gemini 3.5 — usually 20–35s."
        : "Updating insight...",
    );
    try {
      const res = await api.challengeInsight(wsState.workspace.id, insightId, action, userFeedback);
      setWsState((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          insights: prev.insights.map((item) =>
            item.id === res.insight.id ? res.insight : item,
          ),
          overrides: [...prev.overrides, res.override],
        };
      });
      showToast(
        "ok",
        action === "reshape"
          ? "Insight reshaped with your context."
          : action === "dismiss"
            ? "Insight dismissed."
            : "Insight restored.",
      );
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Unable to update insight.");
    } finally {
      setBusy(false);
      setBusyLabel(null);
    }
  };

  const handleMessageCommitted = useCallback((userMsg: QAMessage, assistantMsg: QAMessage) => {
    setWsState((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        qa_messages: [...prev.qa_messages, userMsg, assistantMsg],
      };
    });
  }, []);

  const handleGeneratePlan = async (targetYear: number) => {
    if (!wsState) return;
    setBusy(true);
    setBusyLabel("Drafting year-ahead plan with live Gemini 3.5 — usually 25–40s.");
    try {
      const created = await api.saveOrGeneratePlan(wsState.workspace.id, {
        target_year: targetYear,
      });
      setWsState((prev) => (prev ? { ...prev, plan: created } : prev));
      showToast("ok", `Generated ${created.target_year} roadmap linked to active insights.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to generate plan.");
    } finally {
      setBusy(false);
      setBusyLabel(null);
    }
  };

  const handleSavePlan = async (targetYear: number, data: YearAheadPlanData) => {
    if (!wsState) return;
    setBusy(true);
    try {
      const saved = await api.saveOrGeneratePlan(wsState.workspace.id, {
        target_year: targetYear,
        plan: data,
      });
      setWsState((prev) => (prev ? { ...prev, plan: saved } : prev));
      showToast("ok", `Saved ${saved.target_year} plan updates.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to save plan.");
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateStory = async (tone: StoryTone): Promise<ShareableStory | null> => {
    if (!wsState) return null;
    setBusy(true);
    setBusyLabel("Applying privacy gate & writing story with live Gemini 3.5 — usually 25–40s.");
    try {
      const created = await api.generateStory(wsState.workspace.id, tone);
      setWsState((prev) =>
        prev ? { ...prev, stories: [created, ...prev.stories] } : prev,
      );
      showToast("ok", created.privacy_audit.summary_banner);
      return created;
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Story generation failed.");
      return null;
    } finally {
      setBusy(false);
      setBusyLabel(null);
    }
  };

  if (authLoading) {
    return (
      <div className="min-h-screen bg-paper flex items-center justify-center text-sm text-slate">
        Loading workspace session...
      </div>
    );
  }

  if (!user) {
    return (
      <LoginScreen
        busy={busy}
        error={authError}
        onLogin={handleLogin}
        onRegister={handleRegister}
      />
    );
  }

  const privateCount = wsState?.coverage.rollups.private_events ?? 0;
  const keywordCount = wsState?.workspace.private_keywords.length ?? 0;

  return (
    <div className="min-h-screen bg-paper text-ink flex flex-col">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      {/* Workspace Header */}
      <header className="sticky top-0 z-30 border-b border-rule bg-paper/85 backdrop-blur-md">
        <div className="mx-auto max-w-5xl px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <span
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-pine text-white font-display text-lg font-semibold"
              aria-hidden="true"
            >
              Y
            </span>
            <div className="min-w-0">
              <p className="truncate font-display text-lg font-semibold leading-tight text-ink">
                {wsState?.workspace.name ?? "Year-in-Review Analyst"}
              </p>
              <p className="text-[11px] text-muted capitalize">
                {wsState
                  ? `${wsState.workspace.workspace_type} workspace · ${wsState.workspace.year}`
                  : "Select or create a workspace"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {wsState && (
              <button
                type="button"
                onClick={() => setStage("ingest")}
                className="inline-flex items-center gap-1.5 rounded-full border border-crimson-border bg-crimson-soft px-3 py-1 text-xs font-medium text-crimson tabular hover:bg-[#f7dada]"
                aria-label={`${privateCount} private events and ${keywordCount} restricted keywords. Open privacy triage.`}
              >
                <Lock className="h-3 w-3 shrink-0" aria-hidden="true" />
                <span>
                  {privateCount} private · {keywordCount} kw
                </span>
              </button>
            )}

            <span className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-sand px-2.5 py-1 text-xs font-medium text-slate">
              <UserCheck className="h-3.5 w-3.5 text-pine" aria-hidden="true" />
              <span>{user.display_name}</span>
            </span>

            <button
              type="button"
              onClick={handleLogout}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rule-strong bg-surface px-2.5 py-1.5 text-xs font-medium text-slate hover:border-ink hover:text-ink disabled:opacity-50"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </div>

        {/* 5-Stage Navigation */}
        <nav
          aria-label="Workflow stages"
          className="border-t border-rule/60"
        >
          <div className="mx-auto max-w-5xl px-4 sm:px-6 overflow-x-auto">
            <ul className="flex items-center gap-1 py-1.5">
              {STAGES.map((item, idx) => {
                const Icon = item.icon;
                const active = stage === item.id;
                return (
                  <li key={item.id} className="shrink-0">
                    <button
                      type="button"
                      onClick={() => setStage(item.id)}
                      aria-current={active ? "page" : undefined}
                      className={`inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs sm:text-sm font-medium transition-[background-color,color] duration-150 ${
                        active
                          ? "bg-pine-soft text-pine"
                          : "text-slate hover:bg-sand/80 hover:text-ink"
                      }`}
                    >
                      <span
                        className={`font-mono text-[11px] tabular ${
                          active ? "text-pine/80" : "text-muted"
                        }`}
                        aria-hidden="true"
                      >
                        {idx + 1}
                      </span>
                      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span className="hidden md:inline">{item.label}</span>
                      <span className="md:hidden">{item.shortLabel}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </nav>
      </header>

      {/* Main Content */}
      <main id="main-content" className="flex-1 mx-auto w-full max-w-5xl px-4 sm:px-6 py-10">
        {/* Non-blocking live Gemini 3.5 progress notice */}
        {busyLabel && (
          <div
            role="status"
            aria-live="polite"
            className="mb-6 flex items-center gap-2.5 border-b border-pine-border pb-3 text-xs font-medium text-pine"
          >
            <span className="h-2 w-2 rounded-full bg-pine pulse-calm shrink-0" aria-hidden="true" />
            <span>{busyLabel}</span>
          </div>
        )}
        {/* Global Status Banner */}
        {banner && (
          <div
            role={banner.kind === "error" ? "alert" : "status"}
            aria-live="polite"
            className={`mb-6 flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${
              banner.kind === "error"
                ? "border-crimson-border bg-crimson-soft text-crimson"
                : "border-pine-border bg-pine-soft text-pine"
            }`}
          >
            <div className="flex items-center gap-2.5">
              {banner.kind === "error" ? (
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              ) : (
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
              )}
              <span>{banner.text}</span>
            </div>
            <button
              type="button"
              onClick={() => setBanner(null)}
              className="text-xs font-semibold underline underline-offset-2"
            >
              Dismiss
            </button>
          </div>
        )}

        {!wsState ? (
          <div className="rounded-xl border border-rule bg-surface p-10 text-center space-y-4">
            <h1 className="font-display text-3xl font-medium text-ink">
              No active workspace found
            </h1>
            <p className="text-sm text-slate max-w-md mx-auto">
              Create a personal or team workspace to upload your yearly files and run grounded
              synthesis.
            </p>
            <div className="flex flex-wrap justify-center gap-3">
              <button
                type="button"
                disabled={busy}
                onClick={() => handleCreateWorkspace("My 2026 Review", "personal", 2026)}
                className="rounded-lg bg-pine px-4 py-2 text-sm font-semibold text-white hover:bg-pine-hover disabled:opacity-50"
              >
                Create personal workspace
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => handleCreateWorkspace("Team 2026 Retro", "team", 2026)}
                className="rounded-lg border border-rule-strong bg-paper px-4 py-2 text-sm font-semibold text-ink hover:border-pine disabled:opacity-50"
              >
                Create team workspace
              </button>
            </div>
          </div>
        ) : (
          <div key={stage} className="stage-enter">
            {stage === "ingest" && (
              <IngestPanel
                workspace={wsState.workspace}
                workspaces={workspaces}
                files={wsState.files}
                events={wsState.events}
                busy={busy}
                onSelectWorkspace={handleSelectWorkspace}
                onCreateWorkspace={handleCreateWorkspace}
                onUploadBatch={handleUploadBatch}
                onToggleFilePrivacy={handleToggleFilePrivacy}
                onToggleEventPrivacy={handleToggleEventPrivacy}
                onSaveKeywords={handleSaveKeywords}
                onInspectEvent={handleInspectEvent}
                onContinueToCoverage={() => setStage("coverage")}
              />
            )}

            {stage === "coverage" && (
              <Suspense fallback={STAGE_FALLBACK}>
                <TimelineHeatmap
                  coverage={wsState.coverage}
                  onContinueToInsights={() => setStage("insights")}
                />
              </Suspense>
            )}

            {stage === "insights" && (
              <InsightsView
                insights={wsState.insights}
                overrides={wsState.overrides}
                coverageSummary={coverageSummary}
                verificationWarnings={verificationWarnings}
                lastCached={lastCached}
                busy={busy}
                onSynthesize={handleSynthesize}
                onInspectEvent={handleInspectEvent}
                onChallengeSubmit={handleChallengeSubmit}
                onContinueToQA={() => setStage("qa_plan")}
              />
            )}

            {stage === "qa_plan" && (
              <div className="space-y-6">
                <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
                  <div className="space-y-1">
                    <h1 className="font-display text-3xl font-medium tracking-tight text-ink">
                      Q&amp;A &amp; {wsState.workspace.year + 1} plan
                    </h1>
                    <p className="text-sm text-slate">
                      Ask grounded questions or edit next year&apos;s roadmap.
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <div
                      role="tablist"
                      aria-label="Q&A and Plan view"
                      className="inline-flex rounded-lg bg-sand p-1"
                    >
                      <button
                        type="button"
                        role="tab"
                        aria-selected={qaPlanTab === "qa"}
                        onClick={() => setQaPlanTab("qa")}
                        className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-[background-color,color] duration-150 ${
                          qaPlanTab === "qa"
                            ? "bg-surface text-ink shadow-xs"
                            : "text-slate hover:text-ink"
                        }`}
                      >
                        Ask Q&amp;A
                      </button>
                      <button
                        type="button"
                        role="tab"
                        aria-selected={qaPlanTab === "plan"}
                        onClick={() => setQaPlanTab("plan")}
                        className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-[background-color,color] duration-150 ${
                          qaPlanTab === "plan"
                            ? "bg-surface text-ink shadow-xs"
                            : "text-slate hover:text-ink"
                        }`}
                      >
                        {wsState.workspace.year + 1} Plan
                      </button>
                    </div>
                    <button
                      type="button"
                      onClick={() => setStage("story")}
                      className="rounded-lg bg-pine px-4 py-2 text-xs font-semibold text-white hover:bg-pine-hover"
                    >
                      Story Studio
                    </button>
                  </div>
                </div>

                <div className="mx-auto max-w-3xl">
                  <Suspense fallback={STAGE_FALLBACK}>
                    {qaPlanTab === "qa" ? (
                      <QAChat
                        workspaceId={wsState.workspace.id}
                        messages={wsState.qa_messages}
                        eventsByShortId={eventsByShortId}
                        onMessageCommitted={handleMessageCommitted}
                        onInspectEvent={handleInspectEvent}
                      />
                    ) : (
                      <PlanBuilder
                        plan={wsState.plan}
                        targetYearDefault={wsState.workspace.year + 1}
                        insights={wsState.insights}
                        busy={busy}
                        onGeneratePlan={handleGeneratePlan}
                        onSavePlan={handleSavePlan}
                      />
                    )}
                  </Suspense>
                </div>
              </div>
            )}

            {stage === "story" && (
              <Suspense fallback={STAGE_FALLBACK}>
                <StoryStudio
                  stories={wsState.stories}
                  privateEventCount={privateCount}
                  privateKeywordCount={keywordCount}
                  busy={busy}
                  onGenerateStory={handleGenerateStory}
                />
              </Suspense>
            )}
          </div>
        )}
      </main>

      {/* Evidence Slide-Over Drawer */}
      <EvidenceDrawer
        event={drawerEvent}
        shortIdFallback={drawerShortId}
        updatingPrivacy={busy}
        onClose={handleCloseDrawer}
        onTogglePrivacy={handleToggleEventPrivacy}
      />
    </div>
  );
}
