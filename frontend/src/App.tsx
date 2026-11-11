import { useCallback, useEffect, useState } from "react";

import { API_BASE_URL, fetchHealth, type HealthResponse } from "./services/health";

type HealthState =
  | { status: "loading" }
  | { status: "connected"; data: HealthResponse }
  | { status: "error"; message: string };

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
  const [state, setState] = useState<HealthState>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  const retry = useCallback(() => setAttempt((current) => current + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading" });

    fetchHealth(controller.signal)
      .then((data) => setState({ status: "connected", data }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        if (error instanceof DOMException && error.name === "AbortError") {
          setState({
            status: "error",
            message: `The backend did not respond within 5 seconds at ${API_BASE_URL}.`,
          });
          return;
        }
        setState({
          status: "error",
          message:
            error instanceof Error
              ? error.message
              : `Could not reach the backend at ${API_BASE_URL}.`,
        });
      });

    return () => controller.abort();
  }, [attempt]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-6 py-12 text-slate-100">
      <section className="w-full max-w-xl rounded-2xl border border-slate-800 bg-slate-900/70 p-8 shadow-xl">
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-sky-400">
          CloudDeploy
        </p>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight">
          Development environment
        </h1>
        <p className="mt-2 text-sm text-slate-400">
          This page verifies that the React frontend can reach the FastAPI health
          endpoint.
        </p>

        <div className="mt-8 rounded-xl border border-slate-800 bg-slate-950/60 p-5">
          <div
            aria-live="polite"
            className={`inline-flex items-center rounded-full px-3 py-1 text-sm font-medium ring-1 ring-inset ${STATUS_STYLES[state.status]}`}
          >
            {STATUS_LABELS[state.status]}
          </div>

          {state.status === "connected" ? (
            <dl className="mt-5 space-y-2 text-sm">
              <div className="flex justify-between gap-4">
                <dt className="text-slate-400">Service</dt>
                <dd className="font-medium">{state.data.service}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-slate-400">Environment</dt>
                <dd className="font-medium">{state.data.environment}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-slate-400">Health status</dt>
                <dd className="font-medium">{state.data.status}</dd>
              </div>
            </dl>
          ) : null}

          {state.status === "loading" ? (
            <p className="mt-5 text-sm text-slate-400">
              Contacting the backend at <code>{API_BASE_URL}</code>…
            </p>
          ) : null}

          {state.status === "error" ? (
            <div className="mt-5 space-y-3">
              <p className="text-sm text-rose-200">{state.message}</p>
              <p className="text-xs text-slate-400">
                Start the backend with <code>uvicorn app.main:app</code> from{" "}
                <code>backend/</code>, then retry.
              </p>
              <button
                className="rounded-lg bg-sky-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-sky-400 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-300"
                type="button"
                onClick={retry}
              >
                Retry connection
              </button>
            </div>
          ) : null}
        </div>

        <p className="mt-6 font-mono text-xs text-slate-500">
          API base URL: {API_BASE_URL}
        </p>
        <p className="mt-2 text-xs text-slate-500">
          Authentication, projects, builds, and deployments are not implemented yet.
        </p>
      </section>
    </main>
  );
}
