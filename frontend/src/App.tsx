import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  BarChart3,
  BookOpen,
  CheckCircle2,
  FolderUp,
  Lock,
  LogOut,
  MessageSquareText,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from "lucide-react";
import { api, ApiError } from "./api/client";
import type {
  DemoPreset,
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
import { TimelineHeatmap } from "./components/TimelineHeatmap";
import { InsightsView } from "./components/InsightCard";
import { QAChat } from "./components/QAChat";
import { PlanBuilder } from "./components/PlanBuilder";
import { StoryStudio } from "./components/StoryStudio";
import { EvidenceDrawer } from "./components/EvidenceDrawer";

const STAGES: Array<{ id: StageId; label: string; shortLabel: string; icon: typeof FolderUp }> = [
  { id: "ingest", label: "Ingest & Privacy", shortLabel: "Ingest", icon: FolderUp },
  { id: "coverage", label: "Coverage & Rollups", shortLabel: "Coverage", icon: BarChart3 },
  { id: "insights", label: "Insights & Challenge", shortLabel: "Insights", icon: Sparkles },
  { id: "qa_plan", label: "Q&A & Plan", shortLabel: "Q&A & Plan", icon: MessageSquareText },
  { id: "story", label: "Story Studio", shortLabel: "Story", icon: BookOpen },
];

export default function App() {
  const [authLoading, setAuthLoading] = useState(true);
  const [demoMode, setDemoMode] = useState(true);
  const [user, setUser] = useState<UserPublic | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [wsState, setWsState] = useState<WorkspaceState | null>(null);
  const [stage, setStage] = useState<StageId>("coverage");

  const [busy, setBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  // Synthesis metadata
  const [coverageSummary, setCoverageSummary] = useState<string | null>(null);
  const [verificationWarnings, setVerificationWarnings] = useState<string[]>([]);
  const [lastCached, setLastCached] = useState<boolean | null>(null);

  // Evidence Drawer state + focus restoration
  const [drawerShortId, setDrawerShortId] = useState<string | null>(null);
  const drawerTriggerRef = useRef<HTMLButtonElement | null>(null);

  const isGuest = user?.role === "guest";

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
        setDemoMode(res.demo_mode);
        setWorkspaces(res.workspaces);
        if (res.workspaces.length > 0) {
          await loadWorkspaceState(res.workspaces[0].id);
        }
      } catch (err) {
        if (!active) return;
        // 401 simply means unauthenticated
        if (!(err instanceof ApiError && err.status === 401)) {
          setDemoMode(true);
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
      if (typeof res.demo_mode === "boolean") setDemoMode(res.demo_mode);
      setWorkspaces(res.workspaces);
      if (res.workspaces.length > 0) {
        await loadWorkspaceState(res.workspaces[0].id);
      }
      setStage("coverage");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  };

  const handleDemoGuest = async () => {
    setBusy(true);
    setAuthError(null);
    try {
      const res = await api.demoGuest();
      setUser(res.user);
      setWorkspaces(res.workspaces);
      if (res.workspaces.length > 0) {
        await loadWorkspaceState(res.workspaces[0].id);
      }
      setStage("coverage");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Unable to start guest session.");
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

  const handleResetDemo = async (preset: DemoPreset) => {
    setBusy(true);
    try {
      const res = await api.resetDemo(preset);
      await loadWorkspaceState(res.workspace.id);
      showToast("ok", `Reset demo workspace "${res.workspace.name}" to seeded state.`);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Demo reset failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleUploadFile = async (file: File, sourceType?: SourceType) => {
    if (!wsState) return;
    setBusy(true);
    try {
      const res = await api.uploadFile(wsState.workspace.id, file, sourceType);
      await loadWorkspaceState(wsState.workspace.id);
      showToast(
        "ok",
        `Uploaded ${res.file.filename} (${res.events.length} parsed event${res.events.length === 1 ? "" : "s"}).`,
      );
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "File upload failed.");
    } finally {
      setBusy(false);
    }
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
    }
  };

  const handleChallengeSubmit = async (
    insightId: string,
    action: OverrideAction,
    userFeedback: string,
  ) => {
    if (!wsState) return;
    setBusy(true);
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
        demoMode={demoMode}
        busy={busy}
        error={authError}
        onLogin={handleLogin}
        onDemoGuest={handleDemoGuest}
      />
    );
  }

  const privateCount = wsState?.coverage.rollups.private_events ?? 0;
  const keywordCount = wsState?.workspace.private_keywords.length ?? 0;
  const defaultResetPreset: DemoPreset =
    wsState?.workspace.workspace_type === "team" ? "team_2026" : "personal_2026";

  return (
    <div className="min-h-screen bg-paper text-ink flex flex-col">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      {/* Workspace Header */}
      <header className="sticky top-0 z-30 border-b border-rule bg-surface/95 backdrop-blur-sm">
        <div className="mx-auto max-w-6xl px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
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

            {!isGuest && wsState && (
              <button
                type="button"
                disabled={busy}
                onClick={() => handleResetDemo(defaultResetPreset)}
                className="inline-flex items-center gap-1 rounded-lg border border-rule-strong bg-paper px-2.5 py-1.5 text-xs font-medium text-ink hover:border-pine hover:text-pine disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Reset demo</span>
              </button>
            )}

            <span className="inline-flex items-center gap-1.5 rounded-full border border-rule bg-sand px-2.5 py-1 text-xs font-medium text-slate capitalize">
              <UserCheck className="h-3.5 w-3.5 text-pine" aria-hidden="true" />
              <span>{user.role}</span>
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
          className="border-t border-rule/80 bg-paper/70"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6 overflow-x-auto">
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
                      className={`inline-flex items-center gap-2 rounded-lg px-3 py-2 text-xs sm:text-sm font-medium transition-colors ${
                        active
                          ? "bg-pine text-white"
                          : "text-slate hover:bg-sand hover:text-ink"
                      }`}
                    >
                      <span
                        className={`font-mono text-[11px] tabular ${
                          active ? "text-white/80" : "text-muted"
                        }`}
                        aria-hidden="true"
                      >
                        {idx + 1}.
                      </span>
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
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
      <main id="main-content" className="flex-1 mx-auto w-full max-w-6xl px-4 sm:px-6 py-8">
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
              Initialize a seeded demo workspace to inspect multi-format parsing, thin-evidence
              detection, and the privacy gate.
            </p>
            {!isGuest && (
              <div className="flex flex-wrap justify-center gap-3">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleResetDemo("personal_2026")}
                  className="rounded-lg bg-pine px-4 py-2 text-sm font-semibold text-white hover:bg-pine-hover"
                >
                  Load personal_2026 demo
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => handleResetDemo("team_2026")}
                  className="rounded-lg border border-rule-strong bg-paper px-4 py-2 text-sm font-semibold text-ink hover:border-pine"
                >
                  Load team_2026 demo
                </button>
              </div>
            )}
          </div>
        ) : (
          <>
            {stage === "ingest" && (
              <IngestPanel
                workspace={wsState.workspace}
                workspaces={workspaces}
                files={wsState.files}
                events={wsState.events}
                isGuest={isGuest}
                busy={busy}
                onSelectWorkspace={handleSelectWorkspace}
                onCreateWorkspace={handleCreateWorkspace}
                onResetDemo={handleResetDemo}
                onUploadFile={handleUploadFile}
                onToggleFilePrivacy={handleToggleFilePrivacy}
                onToggleEventPrivacy={handleToggleEventPrivacy}
                onSaveKeywords={handleSaveKeywords}
                onInspectEvent={handleInspectEvent}
                onContinueToCoverage={() => setStage("coverage")}
              />
            )}

            {stage === "coverage" && (
              <TimelineHeatmap
                coverage={wsState.coverage}
                onContinueToInsights={() => setStage("insights")}
              />
            )}

            {stage === "insights" && (
              <InsightsView
                insights={wsState.insights}
                overrides={wsState.overrides}
                coverageSummary={coverageSummary}
                verificationWarnings={verificationWarnings}
                lastCached={lastCached}
                isGuest={isGuest}
                busy={busy}
                onSynthesize={handleSynthesize}
                onInspectEvent={handleInspectEvent}
                onChallengeSubmit={handleChallengeSubmit}
                onContinueToQA={() => setStage("qa_plan")}
              />
            )}

            {stage === "qa_plan" && (
              <div className="space-y-8">
                <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
                  <div className="space-y-1.5">
                    <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-tight text-ink">
                      Q&amp;A &amp; {wsState.workspace.year + 1} plan
                    </h1>
                    <p className="text-sm text-slate max-w-prose">
                      Interrogate specific months or claims via streaming Q&amp;A, then convert
                      confirmed insights into an editable year-ahead roadmap.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setStage("story")}
                    className="rounded-lg bg-pine px-4 py-2 text-sm font-semibold text-white hover:bg-pine-hover"
                  >
                    Open Story Studio
                  </button>
                </div>

                <div className="grid grid-cols-1 gap-6 xl:grid-cols-12 items-start">
                  <div className="xl:col-span-6">
                    <QAChat
                      workspaceId={wsState.workspace.id}
                      workspaceType={wsState.workspace.workspace_type}
                      messages={wsState.qa_messages}
                      eventsByShortId={eventsByShortId}
                      onMessageCommitted={handleMessageCommitted}
                      onInspectEvent={handleInspectEvent}
                    />
                  </div>
                  <div className="xl:col-span-6">
                    <PlanBuilder
                      plan={wsState.plan}
                      targetYearDefault={wsState.workspace.year + 1}
                      insights={wsState.insights}
                      isGuest={isGuest}
                      busy={busy}
                      onGeneratePlan={handleGeneratePlan}
                      onSavePlan={handleSavePlan}
                    />
                  </div>
                </div>
              </div>
            )}

            {stage === "story" && (
              <StoryStudio
                stories={wsState.stories}
                privateEventCount={privateCount}
                privateKeywordCount={keywordCount}
                isGuest={isGuest}
                busy={busy}
                onGenerateStory={handleGenerateStory}
              />
            )}
          </>
        )}
      </main>

      <footer className="border-t border-rule bg-paper px-6 py-4">
        <div className="mx-auto max-w-6xl flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5 text-pine" aria-hidden="true" />
            <span>Year-in-Review Analyst · Deterministic citation &amp; privacy verification</span>
          </span>
          <span>Model Garden target: Gemini 3.5</span>
        </div>
      </footer>

      {/* Evidence Slide-Over Drawer */}
      <EvidenceDrawer
        event={drawerEvent}
        shortIdFallback={drawerShortId}
        isGuest={isGuest}
        updatingPrivacy={busy}
        onClose={handleCloseDrawer}
        onTogglePrivacy={handleToggleEventPrivacy}
      />
    </div>
  );
}
