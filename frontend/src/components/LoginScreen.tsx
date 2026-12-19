import { useState, type FormEvent } from "react";
import { ArrowRight } from "lucide-react";

interface LoginScreenProps {
  busy: boolean;
  error: string | null;
  onLogin: (email: string, password: string) => Promise<void>;
  onRegister: (email: string, password: string, displayName: string) => Promise<void>;
}

type AuthMode = "signin" | "register";

export function LoginScreen({ busy, error, onLogin, onRegister }: LoginScreenProps) {
  const [mode, setMode] = useState<AuthMode>("signin");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (mode === "signin") {
      await onLogin(email.trim(), password);
    } else {
      await onRegister(email.trim(), password, displayName.trim());
    }
  };

  return (
    <div className="acrylic-stage min-h-screen flex flex-col items-center justify-center px-4 py-12 text-ink">
      {/* Serene ambient gradient backdrop (GPU transform-only drift) */}
      <div className="acrylic-orb acrylic-orb-sage" aria-hidden="true" />
      <div className="acrylic-orb acrylic-orb-stone" aria-hidden="true" />
      <div className="acrylic-orb acrylic-orb-ivory" aria-hidden="true" />

      <main className="relative z-10 w-full max-w-[420px] space-y-6 stage-enter">
        {/* Quiet centered identity */}
        <header className="text-center space-y-2">
          <div
            className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-pine text-white font-display text-xl font-semibold shadow-sm"
            aria-hidden="true"
          >
            Y
          </div>
          <h1 className="font-display text-3xl font-medium tracking-[-0.02em] text-ink">
            Year-in-Review Analyst
          </h1>
        </header>

        {/* Acrylic frosted-glass card */}
        <section
          aria-label={mode === "signin" ? "Sign in" : "Create account"}
          className="acrylic-card rounded-2xl p-6 sm:p-8"
        >
          <div
            role="tablist"
            aria-label="Authentication mode"
            className="grid grid-cols-2 gap-1 rounded-xl bg-ink/[0.04] p-1 mb-6"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "signin"}
              onClick={() => setMode("signin")}
              className={`rounded-lg px-3 py-2 text-xs font-semibold transition-[background-color,color,box-shadow] duration-150 ${
                mode === "signin"
                  ? "bg-surface text-ink shadow-xs"
                  : "text-slate hover:text-ink"
              }`}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => setMode("register")}
              className={`rounded-lg px-3 py-2 text-xs font-semibold transition-[background-color,color,box-shadow] duration-150 ${
                mode === "register"
                  ? "bg-surface text-ink shadow-xs"
                  : "text-slate hover:text-ink"
              }`}
            >
              Create account
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <div>
                <label
                  htmlFor="register-name"
                  className="block text-sm font-medium text-ink mb-1.5"
                >
                  Display name
                </label>
                <input
                  id="register-name"
                  type="text"
                  required
                  maxLength={80}
                  autoComplete="name"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="Your name"
                  className="w-full rounded-xl border border-rule-strong/70 bg-white/75 px-3.5 py-2.5 text-sm text-ink placeholder:text-muted/75 transition-[background-color,border-color] duration-150 focus:border-pine focus:bg-white"
                />
              </div>
            )}

            <div>
              <label
                htmlFor="auth-email"
                className="block text-sm font-medium text-ink"
              >
                Email
              </label>
              {mode === "signin" && (
                <p id="email-test-hint" className="mt-0.5 mb-1.5 font-mono text-[11px] text-muted">
                  Test login: evaluator@yearreview.app
                </p>
              )}
              <input
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                aria-describedby={mode === "signin" ? "email-test-hint" : undefined}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className={`w-full rounded-xl border border-rule-strong/70 bg-white/75 px-3.5 py-2.5 text-sm text-ink placeholder:text-muted/75 transition-[background-color,border-color] duration-150 focus:border-pine focus:bg-white ${
                  mode === "register" ? "mt-1.5" : ""
                }`}
              />
            </div>

            <div>
              <label
                htmlFor="auth-password"
                className="block text-sm font-medium text-ink"
              >
                Password
              </label>
              {mode === "signin" ? (
                <p id="password-test-hint" className="mt-0.5 mb-1.5 font-mono text-[11px] text-muted">
                  Test password: ReviewTest!2026
                </p>
              ) : (
                <p id="password-hint" className="mt-0.5 mb-1.5 text-xs text-muted">
                  Minimum 8 characters.
                </p>
              )}
              <input
                id="auth-password"
                type="password"
                required
                minLength={mode === "register" ? 8 : undefined}
                autoComplete={mode === "signin" ? "current-password" : "new-password"}
                aria-describedby={mode === "signin" ? "password-test-hint" : "password-hint"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "signin" ? "Enter your password" : "Create a password"}
                className="w-full rounded-xl border border-rule-strong/70 bg-white/75 px-3.5 py-2.5 text-sm text-ink placeholder:text-muted/75 transition-[background-color,border-color] duration-150 focus:border-pine focus:bg-white"
              />
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-xl border border-crimson-border bg-crimson-soft/90 px-3.5 py-2.5 text-xs font-medium text-crimson"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="mt-1 w-full inline-flex items-center justify-center gap-2 rounded-xl bg-pine px-4 py-2.5 text-sm font-semibold text-white transition-[background-color,transform,opacity] duration-150 hover:bg-pine-hover active:scale-[0.99] disabled:opacity-60 disabled:cursor-not-allowed"
            >
              <span>
                {busy
                  ? mode === "signin"
                    ? "Signing in..."
                    : "Creating account..."
                  : mode === "signin"
                    ? "Sign in"
                    : "Create account"}
              </span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </form>
        </section>
      </main>
    </div>
  );
}
