import type { ShareableStory } from "../types";

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function renderInlineSafe(raw: string): string {
  // First escape all HTML entities so untrusted input can never execute script
  let out = escapeHtml(raw);
  // Safe formatting only: inline code, bold, italic
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  return out;
}

/**
 * Deterministic, XSS-safe Markdown -> printable HTML converter.
 * Escapes all raw HTML first and emits only allowlisted structural tags.
 */
function markdownToSafeHtml(markdown: string): string {
  const lines = markdown.split(/\r?\n/);
  const html: string[] = [];
  let inList: "ul" | "ol" | null = null;
  let paragraphLines: string[] = [];

  const flushParagraph = () => {
    if (paragraphLines.length === 0) return;
    html.push(`<p>${renderInlineSafe(paragraphLines.join(" "))}</p>`);
    paragraphLines = [];
  };

  const closeList = () => {
    if (!inList) return;
    html.push(`</${inList}>`);
    inList = null;
  };

  for (const rawLine of lines) {
    const line = rawLine.trimEnd();
    const trimmed = line.trim();

    if (!trimmed) {
      flushParagraph();
      closeList();
      continue;
    }

    if (/^---+$/.test(trimmed)) {
      flushParagraph();
      closeList();
      html.push("<hr />");
      continue;
    }

    const headingMatch = /^(#{1,3})\s+(.*)$/.exec(trimmed);
    if (headingMatch) {
      flushParagraph();
      closeList();
      const level = headingMatch[1].length;
      html.push(`<h${level}>${renderInlineSafe(headingMatch[2])}</h${level}>`);
      continue;
    }

    const ulMatch = /^[-*]\s+(.*)$/.exec(trimmed);
    if (ulMatch) {
      flushParagraph();
      if (inList !== "ul") {
        closeList();
        html.push("<ul>");
        inList = "ul";
      }
      html.push(`<li>${renderInlineSafe(ulMatch[1])}</li>`);
      continue;
    }

    const olMatch = /^\d+\.\s+(.*)$/.exec(trimmed);
    if (olMatch) {
      flushParagraph();
      if (inList !== "ol") {
        closeList();
        html.push("<ol>");
        inList = "ol";
      }
      html.push(`<li>${renderInlineSafe(olMatch[1])}</li>`);
      continue;
    }

    const quoteMatch = /^>\s?(.*)$/.exec(trimmed);
    if (quoteMatch) {
      flushParagraph();
      closeList();
      html.push(`<blockquote>${renderInlineSafe(quoteMatch[1])}</blockquote>`);
      continue;
    }

    closeList();
    paragraphLines.push(trimmed);
  }

  flushParagraph();
  closeList();
  return html.join("\n");
}

function slugify(input: string): string {
  return input
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60) || "year-in-review";
}

function triggerDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function downloadStoryMarkdown(story: ShareableStory) {
  const header = [
    `<!-- Privacy Audit: ${story.privacy_audit.summary_banner} -->`,
    `<!-- Tone: ${story.tone} | Generated: ${story.created_at} -->`,
    "",
  ].join("\n");
  triggerDownload(
    `${slugify(story.title)}.md`,
    `${header}${story.markdown_body}\n`,
    "text/markdown;charset=utf-8",
  );
}

export function downloadStoryHtml(story: ShareableStory) {
  const safeTitle = escapeHtml(story.title);
  const safeAudit = escapeHtml(story.privacy_audit.summary_banner);
  const safeTone = escapeHtml(story.tone.replace("_", " "));
  const bodyHtml = markdownToSafeHtml(story.markdown_body);

  const documentHtml = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>${safeTitle}</title>
<style>
  body {
    font-family: Georgia, "Times New Roman", serif;
    background: #faf8f4;
    color: #1c1b18;
    margin: 0;
    padding: 3rem 1.5rem;
    line-height: 1.72;
  }
  main {
    max-width: 720px;
    margin: 0 auto;
    background: #ffffff;
    border: 1px solid #e3ded4;
    border-radius: 12px;
    padding: 2.5rem 2.75rem;
  }
  .audit {
    font-family: system-ui, -apple-system, sans-serif;
    font-size: 0.8125rem;
    color: #14483f;
    background: #eaf3f0;
    border: 1px solid #b6d6ce;
    border-radius: 8px;
    padding: 0.75rem 1rem;
    margin-bottom: 2rem;
  }
  .meta {
    font-family: system-ui, -apple-system, sans-serif;
    font-size: 0.75rem;
    color: #57534e;
    text-transform: capitalize;
    margin-bottom: 0.5rem;
  }
  h1 { font-size: 2rem; line-height: 1.2; margin: 0 0 1rem; }
  h2 { font-size: 1.35rem; margin: 2rem 0 0.65rem; border-bottom: 1px solid #e3ded4; padding-bottom: 0.3rem; }
  h3 { font-size: 1.1rem; margin: 1.25rem 0 0.45rem; }
  p, ul, ol { margin: 0 0 1rem; }
  blockquote { margin: 1.25rem 0; padding: 0.75rem 1rem; background: #f3efe7; border-left: 2px solid #1b5e52; font-style: italic; }
  code { font-family: ui-monospace, monospace; font-size: 0.85em; background: #f3efe7; padding: 0.1rem 0.3rem; border-radius: 4px; }
  hr { border: 0; border-top: 1px solid #e3ded4; margin: 1.75rem 0; }
  @media print {
    body { background: #fff; padding: 0; }
    main { border: none; padding: 0; }
  }
</style>
</head>
<body>
  <main>
    <div class="audit"><strong>Privacy Audit:</strong> ${safeAudit}</div>
    <div class="meta">Tone: ${safeTone}</div>
    ${bodyHtml}
  </main>
</body>
</html>`;

  triggerDownload(`${slugify(story.title)}.html`, documentHtml, "text/html;charset=utf-8");
}

export function formatCurrency(value: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: value >= 100 ? 0 : 2,
  }).format(value);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatMonthShort(ym: string): string {
  const parts = ym.split("-");
  if (parts.length !== 2) return ym;
  const monthIdx = Number(parts[1]) - 1;
  const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return names[monthIdx] ?? ym;
}
