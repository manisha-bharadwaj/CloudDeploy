import { useCallback, useEffect, useState } from "react";

import { AccountSettingsView } from "./features/account/AccountSettingsView";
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
type Page =
  | { name: "projects" }
  | { name: "project"; id: string }
  | { name: "account" };

const DOT_STYLES: Record<HealthState["status"], string> = {
  loading: "bg-amber-500",
  connected: "bg-emerald-500",
  error: "bg-red-500",
};

const TEXT_STYLES: Record<HealthState["status"], string> = {
  loading: "text-amber-700",
  connected: "text-emerald-700",
  error: "text-red-700",
};

const STATUS_LABELS: Record<HealthState["status"], string> = {
  loading: "Checking backend…",
  connected: "Backend connected",
  error: "Backend unreachable",
};

function CloudDeployLogo() {
  return (
    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#2563EB] text-white">
      <svg
        className="h-4 w-4"
        viewBox="0 0 20 20"
        fill="none"
        aria-hidden="true"
      >
        <path
          d="M5.5 13.5a3.5 3.5 0 0 1-.4-6.98A4.75 4.75 0 0 1 14.3 5.4a3.25 3.25 0 0 1 .45 6.47"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
        />
        <path
          d="M10 16v-5.5m0 0-2 2m2-2 2 2"
          stroke="currentColor"
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}

export default function App() {
  const [health, setHealth] = useState<HealthState>({ status: "loading" });
  const [healthAttempt, setHealthAttempt] = useState(0);

  const [user, setUser] = useState<AuthUser | null>(null);
  const [sessionChecked, setSessionChecked] = useState(false);
  const [authMode, setAuthMode] = useState<AuthMode>("login");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [page, setPage] = useState<Page>({ name: "projects" });

  const retryHealth = useCallback(
    () => setHealthAttempt((current) => current + 1),
    [],
  );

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
      setAuthError(
        error instanceof Error ? error.message : "Authentication failed",
      );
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

  if (!sessionChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] px-4">
        <div className="flex items-center gap-2.5 text-sm text-[#64748B]">
          <CloudDeployLogo />
          <span>Checking active session…</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-[#F8FAFC] px-4 py-12">
        <div className="w-full max-w-md rounded-xl border border-[#E2E8F0] bg-white p-6 shadow-sm sm:p-8">
          <div className="flex items-center gap-2.5">
            <CloudDeployLogo />
            <span className="text-base font-semibold tracking-tight text-[#172033]">
              CloudDeploy
            </span>
          </div>

          <div className="mt-6">
            <h1 className="text-xl font-semibold tracking-tight text-[#172033]">
              {authMode === "login" ? "Sign in" : "Create an account"}
            </h1>
            <p className="mt-1 text-sm text-[#64748B]">
              {authMode === "login"
                ? "Sign in to manage projects and deployments."
                : "Get started deploying containerized HTTP applications."}
            </p>
          </div>

          <div className="mt-6">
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

          <div className="mt-5 border-t border-[#E2E8F0] pt-4 text-center">
            <button
              className="text-sm font-medium text-[#2563EB] transition hover:text-[#1E40AF]"
              type="button"
              onClick={() => {
                setAuthMode(authMode === "login" ? "register" : "login");
                setAuthError(null);
              }}
            >
              {authMode === "login"
                ? "Create an account"
                : "I already have an account"}
            </button>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-center gap-2 text-xs text-[#64748B]">
          <span
            aria-live="polite"
            className={`inline-flex items-center gap-1.5 font-medium ${TEXT_STYLES[health.status]}`}
          >
            <span
              className={`h-2 w-2 rounded-full ${DOT_STYLES[health.status]}`}
            />
            {STATUS_LABELS[health.status]}
          </span>
          {health.status === "error" ? (
            <button
              type="button"
              onClick={retryHealth}
              className="font-medium text-[#2563EB] hover:underline"
            >
              Retry
            </button>
          ) : null}
        </div>
        {health.status === "error" ? (
          <p className="mt-1 max-w-md text-center text-xs text-red-700">
            {health.message}
          </p>
        ) : null}
      </div>
    );
  }

  const isProjectsActive = page.name === "projects" || page.name === "project";
  const isAccountActive = page.name === "account";

  return (
    <div className="flex min-h-screen flex-col bg-[#F8FAFC] text-[#172033]">
      <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-5 sm:gap-7">
            <button
              type="button"
              onClick={() => setPage({ name: "projects" })}
              className="flex shrink-0 items-center gap-2 focus:outline-none"
            >
              <CloudDeployLogo />
              <span className="text-sm font-semibold tracking-tight text-[#172033]">
                CloudDeploy
              </span>
            </button>

            <nav aria-label="Primary navigation" className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setPage({ name: "projects" })}
                className={`rounded-md px-3 py-1.5 text-sm font-medium transition ${
                  isProjectsActive
                    ? "bg-[#EFF6FF] text-[#1E40AF]"
                    : "text-[#64748B] hover:bg-[#F8FAFC] hover:text-[#172033]"
                }`}
              >
                Projects
              </button>
              <button
                type="button"
                onClick={() => setPage({ name: "account" })}
                className={`whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium transition ${
                  isAccountActive
                    ? "bg-[#EFF6FF] text-[#1E40AF]"
                    : "text-[#64748B] hover:bg-[#F8FAFC] hover:text-[#172033]"
                }`}
              >
                Account settings
              </button>
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-3">
            <div
              aria-live="polite"
              className="hidden items-center gap-1.5 text-xs font-medium md:flex"
            >
              <span
                className={`h-2 w-2 rounded-full ${DOT_STYLES[health.status]}`}
              />
              <span className={TEXT_STYLES[health.status]}>
                {STATUS_LABELS[health.status]}
              </span>
              {health.status === "error" ? (
                <button
                  type="button"
                  onClick={retryHealth}
                  className="ml-1 text-[#2563EB] hover:underline"
                >
                  Retry
                </button>
              ) : null}
            </div>

            <ProfilePanel
              user={user}
              busy={authBusy}
              onOpenAccount={() => setPage({ name: "account" })}
              onLogout={handleLogout}
            />
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
        {health.status === "error" ? (
          <div
            role="alert"
            className="mb-5 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
          >
            <span>{health.message}</span>
            <button
              type="button"
              onClick={retryHealth}
              className="rounded-md border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-100"
            >
              Retry connection
            </button>
          </div>
        ) : null}

        {page.name === "projects" ? (
          <ProjectsView onOpenProject={(id) => setPage({ name: "project", id })} />
        ) : page.name === "project" ? (
          <ProjectDetailView
            projectId={page.id}
            onBack={() => setPage({ name: "projects" })}
            onDeleted={() => setPage({ name: "projects" })}
          />
        ) : (
          <AccountSettingsView
            user={user}
            onPasswordChanged={() => {
              void handleLogout();
            }}
          />
        )}
      </main>

      <footer className="border-t border-[#E2E8F0] bg-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs text-[#64748B] sm:px-6 lg:px-8">
          <span className="font-mono">{API_BASE_URL}</span>
          <span>Local standalone mode · HTTP routing via Traefik</span>
        </div>
      </footer>
    </div>
  );
}
