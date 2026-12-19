import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { LoginScreen } from "../components/LoginScreen";
import { IngestPanel } from "../components/IngestPanel";
import { EvidenceDrawer } from "../components/EvidenceDrawer";
import { TimelineHeatmap } from "../components/TimelineHeatmap";
import { QAChat } from "../components/QAChat";
import { StoryStudio } from "../components/StoryStudio";
import type {
  BatchUploadResponse,
  CoverageReport,
  QAMessage,
  ShareableStory,
  SourceFile,
  TimelineEvent,
  WorkspaceSummary,
} from "../types";

async function expectNoAxeViolations(container: HTMLElement) {
  const results = await axe.run(container, {
    rules: {
      // jsdom has no layout/canvas engine for computed color contrast
      "color-contrast": { enabled: false },
    },
  });
  expect(results.violations).toEqual([]);
}

const mockWorkspace: WorkspaceSummary = {
  id: "ws-1",
  owner_user_id: "user-1",
  name: "My 2026 Review",
  workspace_type: "personal",
  year: 2026,
  is_demo: false,
  private_keywords: ["medical"],
  dataset_hash: "abc123",
  event_count: 2,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-02T00:00:00Z",
};

const mockFile: SourceFile = {
  id: "file-1",
  workspace_id: "ws-1",
  filename: "notes.md",
  file_ext: ".md",
  source_type: "journal",
  size_bytes: 512,
  content_sha256: "sha1",
  event_count: 2,
  is_private: false,
  uploaded_at: "2026-01-02T00:00:00Z",
};

const mockEvents: TimelineEvent[] = [
  {
    id: "ev-uuid-1",
    workspace_id: "ws-1",
    source_file_id: "file-1",
    short_id: "EV-0001",
    event_date: "2026-03-10",
    event_month: "2026-03",
    source_type: "journal",
    title: "Sprint planning overload",
    content: "Four consecutive planning sessions left no deep work time.",
    metrics: { duration_mins: 180 },
    tags: ["meetings", "focus"],
    is_private: false,
    created_at: "2026-03-10T10:00:00Z",
  },
  {
    id: "ev-uuid-2",
    workspace_id: "ws-1",
    source_file_id: "file-1",
    short_id: "EV-0002",
    event_date: "2026-05-04",
    event_month: "2026-05",
    source_type: "expense",
    title: "Takeout dinner",
    content: "Late evening delivery order.",
    metrics: { amount: 42.5 },
    tags: ["food"],
    is_private: true,
    created_at: "2026-05-04T21:00:00Z",
  },
];

const mockCoverage: CoverageReport = {
  workspace_id: "ws-1",
  year: 2026,
  months: Array.from({ length: 12 }, (_, idx) => {
    const mm = String(idx + 1).padStart(2, "0");
    const month = `2026-${mm}`;
    const total = idx === 2 ? 4 : idx === 4 ? 3 : 0;
    const by_source_type: Record<string, number> = total > 0 ? { journal: total } : {};
    return {
      month,
      total_events: total,
      by_source_type,
      low_coverage: total < 3,
      missing_categories: total === 0 ? ["journal", "expense"] : ["expense"],
      note: total < 3 ? "Few recorded events in this month." : null,
    };
  }),
  low_coverage_months: ["2026-01", "2026-02", "2026-04", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"],
  missing_source_types: ["calendar"],
  rollups: {
    total_events: 7,
    private_events: 1,
    total_spend: 42.5,
    peak_spend_month: "2026-05",
    monthly_spend: { "2026-05": 42.5 },
    total_meeting_hours: 3,
    peak_meeting_week: "2026-W11",
    weekly_meeting_hours: { "2026-W11": 3 },
    top_tags: [
      ["meetings", 4],
      ["focus", 2],
    ],
  },
  thin_data_warnings: ["Sparse entries in 2026-08 (0 events)."],
};

describe("LoginScreen", () => {
  it("renders Sign in / Create account tabs, single test hints, supports keyboard tabbing, and passes axe", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <LoginScreen
        busy={false}
        error={null}
        onLogin={vi.fn().mockResolvedValue(undefined)}
        onRegister={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(screen.getByText(/Test login: evaluator@yearreview\.app/i)).toBeInTheDocument();
    expect(screen.getByText(/Test password: ReviewTest!2026/i)).toBeInTheDocument();

    const signInTab = screen.getByRole("tab", { name: "Sign in" });
    const createTab = screen.getByRole("tab", { name: "Create account" });
    expect(signInTab).toHaveAttribute("aria-selected", "true");

    // Keyboard tab order reaches tabs and inputs cleanly
    await user.tab();
    expect(signInTab).toHaveFocus();
    await user.tab();
    expect(createTab).toHaveFocus();

    await expectNoAxeViolations(container);

    // Switch to Create account tab
    await user.click(createTab);
    expect(createTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Display name")).toBeInTheDocument();
    expect(screen.queryByText(/Test login:/i)).not.toBeInTheDocument();

    await expectNoAxeViolations(container);
  });
});

describe("IngestPanel", () => {
  it("handles multi-file queue and retries only failed files with zero axe violations", async () => {
    const user = userEvent.setup();
    const uploadedCalls: string[][] = [];

    const onUploadBatch = vi.fn(async (files: File[]): Promise<BatchUploadResponse> => {
      uploadedCalls.push(files.map((f) => f.name));
      if (uploadedCalls.length === 1) {
        return {
          results: [
            { filename: "good.md", status: "ok", error: null, file: mockFile, event_count: 2 },
            { filename: "dup.csv", status: "duplicate", error: "Already uploaded", file: null, event_count: 0 },
            { filename: "flaky.txt", status: "error", error: "Temporary storage timeout", file: null, event_count: 0 },
          ],
          files: [mockFile],
          events: mockEvents,
          coverage: mockCoverage,
          workspace: mockWorkspace,
        };
      }
      return {
        results: [
          { filename: "flaky.txt", status: "ok", error: null, file: { ...mockFile, id: "file-2", filename: "flaky.txt" }, event_count: 1 },
        ],
        files: [],
        events: [],
        coverage: mockCoverage,
        workspace: mockWorkspace,
      };
    });

    const { container } = render(
      <main>
        <IngestPanel
          workspace={mockWorkspace}
          workspaces={[mockWorkspace]}
          files={[mockFile]}
          events={mockEvents}
          busy={false}
          onSelectWorkspace={vi.fn()}
          onCreateWorkspace={vi.fn().mockResolvedValue(undefined)}
          onUploadBatch={onUploadBatch}
          onToggleFilePrivacy={vi.fn().mockResolvedValue(undefined)}
          onToggleEventPrivacy={vi.fn().mockResolvedValue(undefined)}
          onSaveKeywords={vi.fn().mockResolvedValue(undefined)}
          onInspectEvent={vi.fn()}
          onContinueToCoverage={vi.fn()}
        />
      </main>,
    );

    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input).toHaveAttribute("multiple");

    const goodFile = new File(["## 2026-01-01\nGood entry"], "good.md", { type: "text/markdown" });
    const dupFile = new File(["date,title\n2026-01-02,Dup"], "dup.csv", { type: "text/csv" });
    const flakyFile = new File(["## 2026-01-03\nRetry me"], "flaky.txt", { type: "text/plain" });

    await user.upload(input, [goodFile, dupFile, flakyFile]);

    await waitFor(() => {
      expect(screen.getByText(/complete \(2\)/i)).toBeInTheDocument();
      expect(screen.getByText(/duplicate/i)).toBeInTheDocument();
      expect(screen.getByText(/Temporary storage timeout/i)).toBeInTheDocument();
    });

    expect(uploadedCalls).toEqual([["good.md", "dup.csv", "flaky.txt"]]);

    await expectNoAxeViolations(container);

    const retryBtn = screen.getByRole("button", { name: /Retry failed \(1\)/i });
    await user.click(retryBtn);

    await waitFor(() => {
      expect(uploadedCalls).toHaveLength(2);
    });
    expect(uploadedCalls[1]).toEqual(["flaky.txt"]);
    expect(screen.getByText(/complete \(1\)/i)).toBeInTheDocument();
  });
});

describe("EvidenceDrawer", () => {
  it("renders role='dialog', closes on Escape, and passes axe", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();

    const { container } = render(
      <EvidenceDrawer
        event={mockEvents[0]}
        shortIdFallback="EV-0001"
        updatingPrivacy={false}
        onClose={onClose}
        onTogglePrivacy={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    await expectNoAxeViolations(container);

    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("TimelineHeatmap", () => {
  it("renders accessible monthly coverage and passes axe", async () => {
    const { container } = render(
      <main>
        <TimelineHeatmap coverage={mockCoverage} onContinueToInsights={vi.fn()} />
      </main>,
    );

    expect(screen.getByRole("list", { name: /Monthly event counts for 2026/i })).toBeInTheDocument();
    expect(screen.getByText(/Sparse entries in 2026-08/i)).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });
});

describe("QAChat", () => {
  it("exposes aria-live='polite' and passes axe", async () => {
    const messages: QAMessage[] = [
      {
        id: "m-1",
        workspace_id: "ws-1",
        role: "assistant",
        content: "Heavy meetings appeared in March [EV-0001].",
        cited_event_ids: ["EV-0001"],
        thin_evidence: true,
        created_at: "2026-03-11T00:00:00Z",
      },
    ];
    const eventMap = new Map(mockEvents.map((e) => [e.short_id, e]));

    const { container } = render(
      <main>
        <QAChat
          workspaceId="ws-1"
          messages={messages}
          eventsByShortId={eventMap}
          onMessageCommitted={vi.fn()}
          onInspectEvent={vi.fn()}
        />
      </main>,
    );

    const liveRegion = container.querySelector('[aria-live="polite"]');
    expect(liveRegion).toBeInTheDocument();
    expect(screen.getByText(/Thin evidence for this question/i)).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });
});

describe("StoryStudio", () => {
  it("renders privacy audit banner and safe markdown without raw HTML scripts and passes axe", async () => {
    const story: ShareableStory = {
      id: "st-1",
      workspace_id: "ws-1",
      tone: "public_post",
      title: "My 2026 Reflection",
      markdown_body: "# 2026 Summary\n\nA calm year. <script>window.__xss=1</script>",
      privacy_audit: {
        excluded_events: 1,
        excluded_files: 0,
        excluded_insights: 0,
        redacted_keywords: 1,
        matched_keywords: ["medical"],
        leaks_detected: 0,
        post_redactions_applied: 0,
        summary_banner: "1 private event and 1 restricted keyword stripped. 0 leaks detected.",
      },
      created_at: "2026-12-01T00:00:00Z",
    };

    const { container } = render(
      <main>
        <StoryStudio
          stories={[story]}
          privateEventCount={1}
          privateKeywordCount={1}
          busy={false}
          onGenerateStory={vi.fn().mockResolvedValue(story)}
        />
      </main>,
    );

    expect(screen.getByText(/0 leaks detected\./i)).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    await expectNoAxeViolations(container);
  });
});
