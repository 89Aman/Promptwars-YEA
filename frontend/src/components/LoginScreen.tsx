import { useState, type FormEvent } from "react";
import { ArrowRight, BookOpenCheck, Lock, ShieldCheck, Users } from "lucide-react";

interface LoginScreenProps {
  demoMode: boolean;
  busy: boolean;
  error: string | null;
  onLogin: (email: string, password: string) => Promise<void>;
  onDemoGuest: () => Promise<void>;
}

const EVALUATOR_ACCOUNTS = [
  {
    id: "personal",
    label: "Evaluator (Personal)",
    description: "Full ingest, Q&A, challenge loop, plan & privacy gate on personal_2026.",
    email: "evaluator.personal@noventra.local",
    password: "DemoReview!2026",
    icon: BookOpenCheck,
  },
  {
    id: "team",
    label: "Evaluator (Team Lead)",
    description: "Sprint retros, incidents, scope creep & Q3 gap on team_2026.",
    email: "evaluator.team@noventra.local",
    password: "TeamRetro!2026",
    icon: Users,
  },
] as const;

export function LoginScreen({
  demoMode,
  busy,
  error,
  onLogin,
  onDemoGuest,
}: LoginScreenProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await onLogin(email.trim(), password);
  };

  const handleQuickFillAndSignIn = async (acctEmail: string, acctPassword: string) => {
    setEmail(acctEmail);
    setPassword(acctPassword);
    await onLogin(acctEmail, acctPassword);
  };

  return (
    <div className="min-h-screen bg-paper text-ink flex flex-col">
      <header className="border-b border-rule px-6 py-4">
        <div className="mx-auto max-w-5xl flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <span
              className="flex h-8 w-8 items-center justify-center rounded-lg bg-pine text-white font-display text-lg font-semibold"
              aria-hidden="true"
            >
              Y
            </span>
            <span className="font-display text-xl font-semibold tracking-tight text-ink">
              Year-in-Review Analyst
            </span>
          </div>
          <div className="inline-flex items-center gap-1.5 text-xs font-medium text-slate">
            <ShieldCheck className="h-4 w-4 text-pine" aria-hidden="true" />
            <span>Evidence-grounded &amp; privacy-gated</span>
          </div>
        </div>
      </header>

      <main className="flex-1 mx-auto w-full max-w-5xl px-6 py-12 lg:py-20">
        <div className="grid grid-cols-1 gap-12 lg:grid-cols-12 lg:items-start">
          {/* Editorial introduction column */}
          <div className="lg:col-span-6 space-y-6">
            <h1 className="font-display text-4xl sm:text-5xl font-medium leading-[1.1] tracking-[-0.025em] text-ink">
              An honest annual review, backed by your own artifacts.
            </h1>
            <p className="text-base leading-relaxed text-slate max-w-prose">
              Bring together journals, calendar exports, expenses, project logs, and sprint
              retrospectives. Every pattern cites verified source entries, admits where data is
              thin, and strips private notes before anything leaves the room.
            </p>
            <ul className="space-y-3 pt-2 text-sm text-slate border-t border-rule">
              <li className="flex items-start gap-3">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-pine" aria-hidden="true" />
                <span>
                  Deterministic parsers normalize <code className="font-mono text-xs text-ink">.csv</code>,{" "}
                  <code className="font-mono text-xs text-ink">.ics</code>,{" "}
                  <code className="font-mono text-xs text-ink">.md</code>,{" "}
                  <code className="font-mono text-xs text-ink">.txt</code>, and{" "}
                  <code className="font-mono text-xs text-ink">.json</code> into canonical events.
                </span>
              </li>
              <li className="flex items-start gap-3">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-pine" aria-hidden="true" />
                <span>
                  Verified <span className="font-mono text-xs text-ink">[EV-xxxx]</span> citations
                  and explicit thin-evidence flags catch gaps like missing months automatically.
                </span>
              </li>
              <li className="flex items-start gap-3">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-pine" aria-hidden="true" />
                <span>
                  Code-enforced privacy gate removes marked events and keywords before story
                  generation, paired with a leak-scan audit banner.
                </span>
              </li>
            </ul>
          </div>

          {/* Auth form + Evaluator Quick Access */}
          <div className="lg:col-span-6 space-y-6">
            <section
              aria-labelledby="signin-heading"
              className="rounded-xl border border-rule bg-surface p-6 sm:p-8"
            >
              <h2 id="signin-heading" className="font-display text-2xl font-medium text-ink">
                Sign in to your workspace
              </h2>
              <p className="mt-1 text-sm text-slate">
                Sessions use an <code className="font-mono text-xs">HttpOnly</code> cookie scoped
                to your workspaces.
              </p>

              <form onSubmit={handleSubmit} className="mt-6 space-y-4">
                <div>
                  <label
                    htmlFor="login-email"
                    className="block text-sm font-medium text-ink mb-1.5"
                  >
                    Email address
                  </label>
                  <input
                    id="login-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full rounded-lg border border-rule-strong bg-paper px-3.5 py-2.5 text-sm text-ink placeholder:text-muted/80 focus:border-pine focus:bg-surface"
                  />
                </div>

                <div>
                  <label
                    htmlFor="login-password"
                    className="block text-sm font-medium text-ink mb-1.5"
                  >
                    Password
                  </label>
                  <input
                    id="login-password"
                    type="password"
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full rounded-lg border border-rule-strong bg-paper px-3.5 py-2.5 text-sm text-ink placeholder:text-muted/80 focus:border-pine focus:bg-surface"
                  />
                </div>

                {error && (
                  <div
                    role="alert"
                    className="rounded-lg border border-crimson-border bg-crimson-soft px-3.5 py-2.5 text-sm text-crimson"
                  >
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={busy}
                  className="w-full inline-flex items-center justify-center gap-2 rounded-lg bg-pine px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-pine-hover disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  <span>{busy ? "Signing in..." : "Sign in"}</span>
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </button>
              </form>
            </section>

            {demoMode && (
              <section
                aria-labelledby="quick-access-heading"
                className="rounded-xl border border-pine-border bg-pine-soft/60 p-6"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h2
                      id="quick-access-heading"
                      className="font-display text-xl font-medium text-ink"
                    >
                      Evaluator Quick Access
                    </h2>
                    <p className="mt-0.5 text-sm text-slate">
                      Pre-seeded workspaces active for demonstration. Select any role for one-click
                      access.
                    </p>
                  </div>
                </div>

                <div className="mt-4 space-y-2.5">
                  {EVALUATOR_ACCOUNTS.map((acct) => {
                    const Icon = acct.icon;
                    return (
                      <button
                        key={acct.id}
                        type="button"
                        disabled={busy}
                        onClick={() => handleQuickFillAndSignIn(acct.email, acct.password)}
                        className="w-full text-left rounded-lg border border-pine-border bg-surface p-3.5 transition-colors hover:border-pine hover:bg-paper disabled:opacity-60"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-2 text-sm font-semibold text-ink">
                            <Icon className="h-4 w-4 text-pine shrink-0" aria-hidden="true" />
                            <span>{acct.label}</span>
                          </span>
                          <span className="inline-flex items-center gap-1 text-xs font-medium text-pine">
                            <span>Open</span>
                            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-slate">{acct.description}</p>
                        <p className="mt-1.5 font-mono text-[11px] text-muted">
                          {acct.email} · {acct.password}
                        </p>
                      </button>
                    );
                  })}

                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onDemoGuest()}
                    className="w-full text-left rounded-lg border border-rule-strong bg-surface p-3.5 transition-colors hover:border-ink disabled:opacity-60"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-2 text-sm font-semibold text-ink">
                        <Lock className="h-4 w-4 text-slate shrink-0" aria-hidden="true" />
                        <span>Read-Only Guest</span>
                      </span>
                      <span className="inline-flex items-center gap-1 text-xs font-medium text-slate">
                        <span>Explore sandbox</span>
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate">
                      Browse pre-computed insights and verify the privacy audit without modifying
                      seeded data.
                    </p>
                  </button>
                </div>
              </section>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
