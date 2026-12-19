import type {
  AuthMeResponse,
  CoverageReport,
  DemoPreset,
  Insight,
  LoginResponse,
  OverrideAction,
  PrivacyPatchRequest,
  ShareableStory,
  SourceFile,
  SourceType,
  StoryTone,
  SynthesisResult,
  TimelineEvent,
  UserOverride,
  WorkspaceState,
  WorkspaceSummary,
  WorkspaceType,
  YearAheadPlan,
  YearAheadPlanData,
} from "../types";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as { detail?: string; message?: string };
      if (payload.detail) {
        detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
      } else if (payload.message) {
        detail = payload.message;
      }
    } catch {
      const text = await response.text().catch(() => "");
      if (text) detail = text.slice(0, 240);
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export const api = {
  // Auth
  providers(): Promise<{
    demo_mode: boolean;
    neon_auth_enabled: boolean;
    neon_auth_base_url: string;
  }> {
    return request("/api/v1/auth/providers");
  },

  exchangeNeonToken(token: string): Promise<LoginResponse> {
    return request<LoginResponse>("/api/v1/auth/neon/exchange", {
      method: "POST",
      body: JSON.stringify({ token }),
    });
  },

  me(): Promise<AuthMeResponse> {
    return request<AuthMeResponse>("/api/v1/auth/me");
  },

  login(email: string, password: string): Promise<LoginResponse> {
    return request<LoginResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  },

  demoGuest(): Promise<LoginResponse> {
    return request<LoginResponse>("/api/v1/auth/demo-guest", {
      method: "POST",
      body: JSON.stringify({}),
    });
  },

  logout(): Promise<{ ok: boolean }> {
    return request<{ ok: boolean }>("/api/v1/auth/logout", {
      method: "POST",
    });
  },

  // Workspaces
  createWorkspace(payload: {
    name: string;
    workspace_type: WorkspaceType;
    year?: number;
  }): Promise<WorkspaceSummary> {
    return request<WorkspaceSummary>("/api/v1/workspaces", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  resetDemo(preset: DemoPreset): Promise<{
    workspace: WorkspaceSummary;
    files: SourceFile[];
    events: TimelineEvent[];
    insights: Insight[];
  }> {
    return request(`/api/v1/workspaces/demo/${preset}/reset`, {
      method: "POST",
    });
  },

  getWorkspaceState(workspaceId: string): Promise<WorkspaceState> {
    return request<WorkspaceState>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/state`);
  },

  // Ingest & Coverage
  uploadFile(
    workspaceId: string,
    file: File,
    sourceType?: SourceType,
  ): Promise<{
    file: SourceFile;
    events: TimelineEvent[];
    coverage: CoverageReport;
  }> {
    const formData = new FormData();
    formData.append("file", file);
    if (sourceType) {
      formData.append("source_type", sourceType);
    }
    return request(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/files`, {
      method: "POST",
      body: formData,
    });
  },

  getCoverage(workspaceId: string): Promise<CoverageReport> {
    return request<CoverageReport>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/coverage`);
  },

  // Privacy
  updatePrivacy(
    workspaceId: string,
    patch: PrivacyPatchRequest,
  ): Promise<{
    workspace: WorkspaceSummary;
    updated_events: TimelineEvent[];
  }> {
    return request(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/privacy`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
  },

  // Synthesis & Challenge
  synthesize(workspaceId: string, force = false): Promise<SynthesisResult> {
    return request<SynthesisResult>(
      `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/synthesize`,
      {
        method: "POST",
        body: JSON.stringify({ force }),
      },
    );
  },

  challengeInsight(
    workspaceId: string,
    insightId: string,
    action: OverrideAction,
    userFeedback: string,
  ): Promise<{
    insight: Insight;
    override: UserOverride;
  }> {
    return request(
      `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/insights/${encodeURIComponent(insightId)}/challenge`,
      {
        method: "POST",
        body: JSON.stringify({ action, user_feedback: userFeedback }),
      },
    );
  },

  // Year-Ahead Plan
  saveOrGeneratePlan(
    workspaceId: string,
    payload: { target_year?: number; plan?: YearAheadPlanData },
  ): Promise<YearAheadPlan> {
    return request<YearAheadPlan>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/plan`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  // Story Studio
  generateStory(workspaceId: string, tone: StoryTone): Promise<ShareableStory> {
    return request<ShareableStory>(`/api/v1/workspaces/${encodeURIComponent(workspaceId)}/story`, {
      method: "POST",
      body: JSON.stringify({ tone }),
    });
  },
};
