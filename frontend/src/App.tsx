import { useCallback, useEffect, useState } from "react";

import { LoginForm, RegisterForm } from "./features/auth/AuthForms";
import { ProfilePanel } from "./features/auth/ProfilePanel";
import { ProjectDetailView } from "./features/projects/ProjectDetailView";
import { ProjectsView } from "./features/projects/ProjectsView";
import {
  login,
  logout,
  register,
  restoreSession,
  type AuthUser,
} from "./services/auth";
import { API_BASE_URL, fetchHealth, type HealthResponse } from "./services/health";

type HealthState =
  | { status: "loading" }
  | { status: "connected"; data: HealthResponse }
  | { status: "error"; message: string };

type AuthMode = "login" | "register";
type Page = { name: "projects" } | { name: "project"; id: string };

const STATUS_STYLES: Record<HealthState["status"], string> = {
  loading: "bg-amber-400/10 text-amber-300 ring-amber-400/30",
  connected: "bg-emerald-400/10 text-emerald-300 ring-emerald-400/30",
  error: "bg-rose-400/10 text-rose-300 ring-rose-400/30",
};

const STATUS_LABELS: Record<HealthState["status"], string> = {
  loading: "Checking backend…",
  connected: "Backend connected",
  error: "Backend unreachable",
};

export default function App() {
  const [health, setHealth] = useState<HealthState>({ status: "loading" });
  const [healthAttempt, setHealthAttempt] = useState(0);

  const [user, setUser] = useState<AuthUser | null>(null);
  const [sessionChecked, setSessionChecked] = useState(false);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [page, setPage] = useState<Page>({ name: "projects" });

  const retryHealth = useCallback(() => setHealthAttempt((current) => current + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setHealth({ status: "loading" });

    fetchHealth(controller.signal)
      .then((data) => setHealth({ status: "connected", data }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        if (error instanceof DOMException && error.name === "AbortError") {
          setHealth({
            status: "error",
            message: `The backend did not respond within 5 seconds at ${API_BASE_URL}.`,
          });
          return;
        }
        setHealth({
          status: "error",
          message:
            error instanceof Error
              ? error.message
              : `Could not reach the backend at ${API_BASE_URL}.`,
        });
      });

    return () => controller.abort();
  }, [healthAttempt]);

  useEffect(() => {
    let cancelled = false;
    restoreSession()
      .then((restored) => {
        if (!cancelled) {
          setUser(restored);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setSessionChecked(true);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleAuthSubmit(email: string, password: string) {
    setAuthBusy(true);
    setAuthError(null);
    try {
      const session =
        authMode === "login"
          ? await login(email, password)
          : await register(email, password);
      setUser(session.user);
      setPage({ name: "projects" });
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Authentication failed");
    } finally {
      setAuthBusy(false);
    }
  }

  async function handleLogout() {
    setAuthBusy(true);
    try {
      await logout();
      setUser(null);
      setPage({ name: "projects" });
    } catch (error) {
      setAuthError(error instanceof Error ? error.message : "Sign out failed");
    } finally {
      setAuthBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-start justify-center bg-slate-950 px-6 py-12 text-slate-100">
      <section className="w-full max-w-3xl rounded-2xl border border-slate-800 bg-slate-900/70 p-8 shadow-xl">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-400">
              CloudDeploy
            </p>
            <h1 className="mt-3 text-3xl font-semibold tracking-tight">
              {user ? "Your projects" : "Development environment"}
            </h1>
            <p className="mt-2 text-sm text-slate-400">
              {user
                ? "Create projects and their environments. Builds and deployments arrive in a later step."
                : "This page verifies that the React frontend can reach the FastAPI health endpoint and authenticate a user."}
            </p>
          </div>
          {user ? (
            <div className="w-full max-w-64 rounded-xl border border-slate-800 bg-slate-950/60 p-4">
              <ProfilePanel user={user} busy={authBusy} onLogout={handleLogout} />
            </div>
          ) : null}
        </div>

        <div className="mt-8 rounded-xl border border-slate-800 bg-slate-950/60 p-5">
          <div
            aria-live="polite"
            className={`inline-flex items-center rounded-full px-3 py-1 text-sm font-medium ring-1 ring-inset ${STATUS_STYLES[health.status]}`}
          >
            {STATUS_LABELS[health.status]}
          </div>

          {health.status === "connected" ? (
            <dl className="mt-5 space-y-2 text-sm">
              <div className="flex justify-between gap-4">
                <dt className="text-slate-400">Service</dt>
                <dd className="font-medium">{health.data.service}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-slate-400">Environment</dt>
                <dd className="font-medium">{health.data.environment}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-slate-400">Health status</dt>
                <dd className="font-medium">{health.data.status}</dd>
              </div>
            </dl>
          ) : null}

          {health.status === "loading" ? (
            <p className="mt-5 text-sm text-slate-400">
              Contacting the backend at <code>{API_BASE_URL}</code>…
            </p>
          ) : null}

          {health.status === "error" ? (
            <div className="mt-5 space-y-3">
              <p className="text-sm text-rose-200">{health.message}</p>
              <button
                className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                type="button"
                onClick={retryHealth}
              >
                Retry connection
              </button>
            </div>
          ) : null}
        </div>

        <div className="mt-6 rounded-xl border border-slate-800 bg-slate-950/60 p-5">
          {!sessionChecked ? (
            <p className="text-sm text-slate-400">Checking for an active session…</p>
          ) : user ? (
            page.name === "projects" ? (
              <ProjectsView onOpenProject={(id) => setPage({ name: "project", id })} />
            ) : (
              <ProjectDetailView
                projectId={page.id}
                onBack={() => setPage({ name: "projects" })}
                onDeleted={() => setPage({ name: "projects" })}
              />
            )
          ) : (
            <>
              <div className="flex items-center justify-between">
                <p className="text-sm font-semibold text-slate-200">
                  {authMode === "login" ? "Sign in" : "Create an account"}
                </p>
                <button
                  className="text-xs font-medium text-sky-400 hover:text-sky-300"
                  type="button"
                  onClick={() => {
                    setAuthMode(authMode === "login" ? "register" : "login");
                    setAuthError(null);
                  }}
                >
                  {authMode === "login" ? "Create an account" : "I already have an account"}
                </button>
              </div>
              <div className="mt-4">
                {authMode === "login" ? (
                  <LoginForm
                    busy={authBusy}
                    error={authError}
                    submitLabel="Sign in"
                    onSubmit={handleAuthSubmit}
                  />
                ) : (
                  <RegisterForm
                    busy={authBusy}
                    error={authError}
                    submitLabel="Create account"
                    onSubmit={handleAuthSubmit}
                  />
                )}
              </div>
            </>
          )}
        </div>

        <p className="mt-6 font-mono text-xs text-slate-500">
          API base URL: {API_BASE_URL}
        </p>
        <p className="mt-2 text-xs text-slate-500">
          Builds, deployments, and routing are not implemented yet.
        </p>
      </section>
    </main>
  );
}
