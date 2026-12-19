export type SourceType = "journal" | "calendar" | "expense" | "project_log" | "retro";
export type FileExt = ".csv" | ".ics" | ".md" | ".txt" | ".json";
export type UserRole = "evaluator" | "member" | "guest";
export type WorkspaceType = "personal" | "team";

export type InsightCategory = "pattern" | "turning_point" | "blind_spot";
export type ConfidenceLevel = "strong" | "moderate" | "thin_evidence";
export type InsightStatus = "active" | "reshaped" | "dismissed";
export type OverrideAction = "reshape" | "dismiss" | "restore";

export type StoryTone = "personal" | "team_retro" | "public_post";
export type StageId = "ingest" | "coverage" | "insights" | "qa_plan" | "story";

export interface UserPublic {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  is_demo_account: boolean;
}

export interface WorkspaceSummary {
  id: string;
  owner_user_id: string;
  name: string;
  workspace_type: WorkspaceType;
  year: number;
  is_demo: boolean;
  private_keywords: string[];
  dataset_hash: string | null;
  event_count: number;
  created_at: string;
  updated_at: string;
}

export interface AuthMeResponse {
  user: UserPublic;
  workspaces: WorkspaceSummary[];
}

export interface LoginResponse {
  user: UserPublic;
  workspaces: WorkspaceSummary[];
}

export interface SourceFile {
  id: string;
  workspace_id: string;
  filename: string;
  file_ext: FileExt;
  source_type: SourceType;
  size_bytes: number;
  content_sha256: string;
  event_count: number;
  is_private: boolean;
  uploaded_at: string;
}

export interface TimelineEvent {
  id: string;
  workspace_id: string;
  source_file_id: string;
  short_id: string;
  event_date: string;
  event_month: string;
  source_type: SourceType;
  title: string;
  content: string;
  metrics: Record<string, number | string>;
  tags: string[];
  is_private: boolean;
  created_at: string;
}

export interface MonthCoverage {
  month: string;
  total_events: number;
  by_source_type: Record<string, number>;
  low_coverage: boolean;
  missing_categories: string[];
  note: string | null;
}

export interface CoverageRollups {
  total_events: number;
  private_events: number;
  total_spend: number;
  peak_spend_month: string | null;
  monthly_spend: Record<string, number>;
  total_meeting_hours: number;
  peak_meeting_week: string | null;
  weekly_meeting_hours: Record<string, number>;
  top_tags: Array<[string, number]>;
}

export interface CoverageReport {
  workspace_id: string;
  year: number;
  months: MonthCoverage[];
  low_coverage_months: string[];
  missing_source_types: string[];
  rollups: CoverageRollups;
  thin_data_warnings: string[];
}

export interface Citation {
  event_id: string;
  short_id: string;
  snippet: string;
  event_date: string;
  title: string;
  source_type: string;
  is_private: boolean;
}

export interface Insight {
  id: string;
  workspace_id: string;
  category: InsightCategory;
  title: string;
  claim: string;
  original_claim: string | null;
  confidence: ConfidenceLevel;
  thin_evidence_note: string | null;
  status: InsightStatus;
  citations: Citation[];
  dataset_hash: string;
  created_at: string;
  updated_at: string;
}

export interface UserOverride {
  id: string;
  workspace_id: string;
  insight_id: string;
  action: OverrideAction;
  user_feedback: string;
  created_at: string;
}

export interface SynthesisResult {
  workspace_id: string;
  dataset_hash: string;
  cached: boolean;
  insights: Insight[];
  coverage_summary: string;
  verification_warnings: string[];
}

export interface QAMessage {
  id: string;
  workspace_id: string;
  role: "user" | "assistant";
  content: string;
  cited_event_ids: string[];
  thin_evidence: boolean;
  created_at: string;
}

export interface QuarterlyFocus {
  quarter: "Q1" | "Q2" | "Q3" | "Q4";
  theme: string;
  objectives: string[];
  linked_insight_ids: string[];
}

export interface HabitRule {
  action: "stop" | "start" | "continue";
  rule: string;
  rationale: string;
  linked_insight_ids: string[];
}

export interface Guardrail {
  trigger: string;
  response_action: string;
  linked_insight_ids: string[];
}

export interface YearAheadPlanData {
  quarterly_focus: QuarterlyFocus[];
  habit_rules: HabitRule[];
  guardrails: Guardrail[];
}

export interface YearAheadPlan {
  id: string;
  workspace_id: string;
  target_year: number;
  plan: YearAheadPlanData;
  linked_insight_ids: string[];
  dataset_hash: string;
  updated_at: string;
}

export interface PrivacyAuditReport {
  excluded_events: number;
  excluded_files: number;
  excluded_insights: number;
  redacted_keywords: number;
  matched_keywords: string[];
  leaks_detected: number;
  post_redactions_applied: number;
  summary_banner: string;
}

export interface ShareableStory {
  id: string;
  workspace_id: string;
  tone: StoryTone;
  title: string;
  markdown_body: string;
  privacy_audit: PrivacyAuditReport;
  created_at: string;
}

export interface WorkspaceState {
  workspace: WorkspaceSummary;
  files: SourceFile[];
  events: TimelineEvent[];
  coverage: CoverageReport;
  insights: Insight[];
  overrides: UserOverride[];
  qa_messages: QAMessage[];
  plan: YearAheadPlan | null;
  stories: ShareableStory[];
}

export interface PrivacyPatchRequest {
  event_updates?: Array<{ event_id: string; is_private: boolean }>;
  file_updates?: Array<{ file_id: string; is_private: boolean }>;
  private_keywords?: string[];
}

export interface UploadFileResponse {
  file: SourceFile;
  events: TimelineEvent[];
  coverage: CoverageReport;
  workspace?: WorkspaceSummary | null;
  timings_ms?: Record<string, number>;
}

export type BatchFileStatus = "ok" | "error" | "duplicate";

export interface BatchFileResult {
  filename: string;
  status: BatchFileStatus;
  error: string | null;
  file: SourceFile | null;
  event_count: number;
}

export interface BatchUploadResponse {
  results: BatchFileResult[];
  files: SourceFile[];
  events: TimelineEvent[];
  coverage: CoverageReport;
  workspace: WorkspaceSummary | null;
  timings_ms?: Record<string, number>;
}
