import {
  AlertTriangle,
  CheckCircle2,
  EyeOff,
  FileCode2,
  FileSpreadsheet,
  FileText,
  Calendar,
  BookOpen,
  Info,
  Lock,
  Sparkles,
  Unlock,
} from "lucide-react";
import type { ConfidenceLevel, InsightCategory, SourceType } from "../types";

export function ConfidenceBadge({ level }: { level: ConfidenceLevel }) {
  if (level === "strong") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-pine-border bg-pine-soft px-2.5 py-0.5 text-xs font-medium text-pine">
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>Strong evidence</span>
      </span>
    );
  }
  if (level === "moderate") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full border border-rule-strong bg-sand px-2.5 py-0.5 text-xs font-medium text-slate">
        <Info className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>Moderate evidence</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-border bg-amber-soft px-2.5 py-0.5 text-xs font-medium text-amber">
      <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>Thin evidence</span>
    </span>
  );
}

export function PrivacyBadge({ isPrivate }: { isPrivate: boolean }) {
  if (isPrivate) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-crimson-border bg-crimson-soft px-2 py-0.5 text-xs font-medium text-crimson">
        <Lock className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>Private</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-rule bg-paper px-2 py-0.5 text-xs font-medium text-slate">
      <Unlock className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>Shareable</span>
    </span>
  );
}

export function StatusBadge({ status }: { status: "active" | "reshaped" | "dismissed" }) {
  if (status === "reshaped") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-pine-border bg-pine-soft px-2.5 py-0.5 text-xs font-medium text-pine">
        <Sparkles className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>Reshaped by you</span>
      </span>
    );
  }
  if (status === "dismissed") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-rule-strong bg-sand px-2.5 py-0.5 text-xs font-medium text-muted">
        <EyeOff className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>Dismissed</span>
      </span>
    );
  }
  return null;
}

export function categoryLabel(category: InsightCategory): string {
  switch (category) {
    case "pattern":
      return "Pattern";
    case "turning_point":
      return "Turning Point";
    case "blind_spot":
      return "Blind Spot";
  }
}

export function sourceTypeLabel(sourceType: SourceType | string): string {
  switch (sourceType) {
    case "journal":
      return "Journal";
    case "calendar":
      return "Calendar";
    case "expense":
      return "Expense";
    case "project_log":
      return "Project Log";
    case "retro":
      return "Retro";
    default:
      return sourceType;
  }
}

export function SourceTypeIcon({
  sourceType,
  className = "h-3.5 w-3.5",
}: {
  sourceType: SourceType | string;
  className?: string;
}) {
  switch (sourceType) {
    case "calendar":
      return <Calendar className={className} aria-hidden="true" />;
    case "expense":
      return <FileSpreadsheet className={className} aria-hidden="true" />;
    case "project_log":
      return <FileCode2 className={className} aria-hidden="true" />;
    case "retro":
      return <FileText className={className} aria-hidden="true" />;
    case "journal":
    default:
      return <BookOpen className={className} aria-hidden="true" />;
  }
}

export function CitationChip({
  shortId,
  isPrivate,
  onClick,
}: {
  shortId: string;
  isPrivate?: boolean;
  onClick: (shortId: string, trigger: HTMLButtonElement) => void;
}) {
  return (
    <button
      type="button"
      onClick={(e) => onClick(shortId, e.currentTarget)}
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-xs tabular transition-colors ${
        isPrivate
          ? "border-crimson-border bg-crimson-soft text-crimson hover:bg-[#f7dada]"
          : "border-rule-strong bg-sand/70 text-ink hover:border-pine hover:bg-pine-soft hover:text-pine"
      }`}
      aria-label={`Inspect evidence ${shortId}${isPrivate ? " (private event)" : ""}`}
    >
      {isPrivate && <Lock className="h-3 w-3 shrink-0" aria-hidden="true" />}
      <span>[{shortId}]</span>
    </button>
  );
}
