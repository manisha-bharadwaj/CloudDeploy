import { useCallback, useEffect, useState, type FormEvent } from "react";

import { listProjectBuilds, type BuildSummary } from "../../services/builds";
import {
  cancelDeployment,
  createDeployment,
  deleteDeployment,
  downloadDeploymentLogs,
  getDeployment,
  getDeploymentHealth,
  getDeploymentLogs,
  getDeploymentMetrics,
  getProjectHealth,
  isDeploymentInFlight,
  listProjectDeployments,
  restartDeployment,
  rollbackDeployment,
  stopDeployment,
  type DeploymentDetail,
  type DeploymentHealthResponse,
  type DeploymentLogSource,
  type DeploymentLogsResponse,
  type DeploymentMetricsResponse,
  type DeploymentSummary,
  type EnvironmentHealthSummary,
} from "../../services/deployments";
import type { Environment } from "../../services/projects";

type ProjectDeploymentsSectionProps = {
  projectId: string;
  environments: Environment[];
};

type InspectorTab = "events" | "logs" | "health";

const STATUS_STYLES: Record<string, string> = {
  RUNNING: "border-emerald-200 bg-emerald-50 text-emerald-700",
  FAILED: "border-red-200 bg-red-50 text-red-700",
  CANCELLED: "border-slate-200 bg-slate-100 text-slate-600",
  STOPPED: "border-slate-200 bg-slate-100 text-slate-600",
  DELETED: "border-slate-200 bg-slate-100 text-slate-500",
  QUEUED: "border-amber-200 bg-amber-50 text-amber-700",
  CANCEL_REQUESTED: "border-amber-200 bg-amber-50 text-amber-700",
};

const HEALTH_STYLES: Record<string, string> = {
  healthy: "border-emerald-200 bg-emerald-50 text-emerald-700",
  unhealthy: "border-red-200 bg-red-50 text-red-700",
  unknown: "border-slate-200 bg-slate-100 text-slate-600",
};

function badgeClass(status: string): string {
  return STATUS_STYLES[status] ?? "border-blue-200 bg-blue-50 text-blue-700";
}

function formatMiB(bytes: number | null): string {
  if (bytes === null) {
    return "—";
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}

export const POLL_INTERVAL_MS = 2500;

function formatUptime(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) {
    return "—";
  }
  if (seconds < 60) {
    return `${seconds}s`;
  }
  const mins = Math.floor(seconds / 60);
  if (mins < 60) {
    return `${mins}m ${seconds % 60}s`;
  }
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ${mins % 60}m`;
}

export function ProjectDeploymentsSection({
  projectId,
  environments,
}: ProjectDeploymentsSectionProps) {
  const [deployments, setDeployments] = useState<DeploymentSummary[]>([]);
  const [builds, setBuilds] = useState<BuildSummary[]>([]);
  const [healthSummaries, setHealthSummaries] = useState<
    EnvironmentHealthSummary[]
  >([]);
  const [environmentId, setEnvironmentId] = useState("");
  const [buildId, setBuildId] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [busyActionId, setBusyActionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selected, setSelected] = useState<DeploymentDetail | null>(null);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("events");
  const [logSource, setLogSource] = useState<DeploymentLogSource>("all");
  const [logs, setLogs] = useState<DeploymentLogsResponse | null>(null);
  const [health, setHealth] = useState<DeploymentHealthResponse | null>(null);
  const [metrics, setMetrics] = useState<DeploymentMetricsResponse | null>(null);
  const [loadingInspector, setLoadingInspector] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [depList, buildList, healthRes] = await Promise.all([
        listProjectDeployments(projectId),
        listProjectBuilds(projectId),
        getProjectHealth(projectId),
      ]);
      setDeployments(depList);
      setBuilds(buildList);
      setHealthSummaries(healthRes.environments);
      setBuildId((current) => {
        if (current && buildList.some((b) => b.id === current)) {
          return current;
        }
        const succeeded = buildList.find((b) => b.status === "succeeded");
        return succeeded?.id ?? buildList[0]?.id ?? "";
      });
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : "Could not load deployments.",
      );
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    setSelected(null);
    setLogs(null);
    setHealth(null);
    setMetrics(null);
    void loadData();
  }, [loadData]);

  useEffect(() => {
    setEnvironmentId((current) => {
      if (current && environments.some((e) => e.id === current)) {
        return current;
      }
      return environments[0]?.id ?? "";
    });
  }, [environments]);

  // Non-overlapping 2.5s sequential polling while any deployment is in flight.
  const hasInFlight = deployments.some((d) => isDeploymentInFlight(d.status));
  useEffect(() => {
    if (!hasInFlight) {
      return;
    }
    let cancelled = false;
    let timerId: number | undefined;
    const selectedId = selected?.id ?? null;
    const selectedInFlight = selected ? isDeploymentInFlight(selected.status) : false;

    const scheduleNext = () => {
      if (!cancelled) {
        timerId = window.setTimeout(() => {
          void pollOnce();
        }, POLL_INTERVAL_MS);
      }
    };

    const pollOnce = async () => {
      if (cancelled) {
        return;
      }
      try {
        const [updated, healthRes] = await Promise.all([
          listProjectDeployments(projectId),
          getProjectHealth(projectId),
        ]);
        if (cancelled) {
          return;
        }
        setDeployments(updated);
        setHealthSummaries(healthRes.environments);
        if (selectedId && selectedInFlight) {
          const detail = await getDeployment(selectedId);
          if (!cancelled) {
            setSelected(detail);
          }
        }
        if (!updated.some((d) => isDeploymentInFlight(d.status))) {
          return;
        }
      } catch (pollError) {
        if (!cancelled) {
          setError(
            pollError instanceof Error
              ? `Status refresh failed: ${pollError.message}`
              : "Status refresh failed.",
          );
        }
      }
      scheduleNext();
    };

    scheduleNext();
    return () => {
      cancelled = true;
      if (timerId !== undefined) {
        window.clearTimeout(timerId);
      }
    };
  }, [hasInFlight, projectId, selected?.id, selected?.status]);

  async function openInspector(deploymentId: string, tab: InspectorTab) {
    setInspectorTab(tab);
    setLoadingInspector(true);
    setError(null);
    try {
      const detail = await getDeployment(deploymentId);
      setSelected(detail);
      if (tab === "logs") {
        setLogs(await getDeploymentLogs(deploymentId, logSource));
      } else if (tab === "health") {
        const [healthRes, metricsRes] = await Promise.all([
          getDeploymentHealth(deploymentId, true),
          getDeploymentMetrics(deploymentId, true),
        ]);
        setHealth(healthRes);
        setMetrics(metricsRes);
      }
    } catch (inspectError) {
      setError(
        inspectError instanceof Error
          ? inspectError.message
          : "Could not load deployment details.",
      );
    } finally {
      setLoadingInspector(false);
    }
  }

  async function handleLogSourceChange(nextSource: DeploymentLogSource) {
    setLogSource(nextSource);
    if (!selected) {
      return;
    }
    setLoadingInspector(true);
    setError(null);
    try {
      setLogs(await getDeploymentLogs(selected.id, nextSource));
    } catch (logError) {
      setError(
        logError instanceof Error ? logError.message : "Could not load logs.",
      );
    } finally {
      setLoadingInspector(false);
    }
  }

  async function handleDownloadLogs() {
    if (!selected) {
      return;
    }
    setError(null);
    try {
      await downloadDeploymentLogs(selected.id, selected.version, logSource);
    } catch (downloadError) {
      setError(
        downloadError instanceof Error
          ? downloadError.message
          : "Could not download logs.",
      );
    }
  }

  async function handleDeploy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!environmentId || !buildId) {
      setError("Select both an environment and a build to deploy.");
      return;
    }
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createDeployment(projectId, {
        environment_id: environmentId,
        build_id: buildId,
      });
      setSelected(created);
      setInspectorTab("events");
      setNotice(`Deployment v${created.version} queued (${created.status}).`);
      await loadData();
    } catch (deployError) {
      setError(
        deployError instanceof Error
          ? deployError.message
          : "Could not start deployment.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function runAction(
    deployment: DeploymentSummary,
    label: string,
    action: () => Promise<DeploymentDetail | void>,
  ) {
    setBusyActionId(deployment.id);
    setError(null);
    setNotice(null);
    try {
      const result = await action();
      if (result) {
        setSelected(result);
        setNotice(
          `${label}: deployment v${result.version} is now ${result.status}.`,
        );
      } else {
        if (selected?.id === deployment.id) {
          setSelected(null);
        }
        setNotice(`${label}: deployment v${deployment.version} removed.`);
      }
      await loadData();
    } catch (actionError) {
      setError(
        actionError instanceof Error ? actionError.message : `${label} failed.`,
      );
    } finally {
      setBusyActionId(null);
    }
  }

  const environmentNameById = new Map(environments.map((e) => [e.id, e.name]));

  return (
    <div className="space-y-6">
      {error ? (
        <p
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
          role="alert"
        >
          {error}
        </p>
      ) : null}
      {notice ? (
        <p
          className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-700"
          role="status"
        >
          {notice}
        </p>
      ) : null}

      {/* Environment routes & health summary */}
      {healthSummaries.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {healthSummaries.map((summary) => (
            <div
              key={summary.environment_id}
              className="rounded-lg border border-[#E2E8F0] bg-white p-4"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold text-[#172033]">
                    {summary.environment_name}
                  </span>
                  {summary.active_version ? (
                    <span className="text-xs font-medium text-[#64748B]">
                      v{summary.active_version}
                    </span>
                  ) : null}
                </div>
                <span
                  className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${HEALTH_STYLES[summary.health_status] ?? HEALTH_STYLES.unknown}`}
                >
                  {summary.health_status}
                </span>
              </div>

              {summary.url ? (
                <p className="mt-2 truncate font-mono text-xs">
                  <a
                    href={summary.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[#2563EB] hover:underline"
                  >
                    {summary.url}
                  </a>
                  <span className="ml-1.5 text-[#64748B]">
                    ({summary.routing_status})
                  </span>
                </p>
              ) : (
                <p className="mt-2 text-xs text-[#64748B]">No active route</p>
              )}

              <dl className="mt-3 grid grid-cols-4 gap-2 border-t border-[#E2E8F0] pt-3 text-[11px]">
                <div>
                  <dt className="text-[#64748B]">HTTP</dt>
                  <dd className="mt-0.5 font-mono font-medium text-[#172033]">
                    {summary.http_status_code ?? "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[#64748B]">CPU</dt>
                  <dd className="mt-0.5 font-mono font-medium text-[#172033]">
                    {summary.cpu_percent !== null
                      ? `${summary.cpu_percent}%`
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[#64748B]">Memory</dt>
                  <dd className="mt-0.5 font-mono font-medium text-[#172033]">
                    {summary.memory_percent !== null
                      ? `${summary.memory_percent}%`
                      : "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[#64748B]">Restarts</dt>
                  <dd className="mt-0.5 font-mono font-medium text-[#172033]">
                    {summary.restart_count}
                  </dd>
                </div>
              </dl>
            </div>
          ))}
        </div>
      ) : null}

      {/* Compact deploy bar */}
      <form
        onSubmit={handleDeploy}
        className="grid grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-12 sm:items-end"
      >
        <div className="space-y-1.5 sm:col-span-3">
          <label
            className="block text-xs font-medium text-[#172033]"
            htmlFor="deploy-env"
          >
            Environment
          </label>
          <select
            className="w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-xs text-[#172033] outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15"
            id="deploy-env"
            value={environmentId}
            disabled={submitting || environments.length === 0}
            onChange={(event) => setEnvironmentId(event.target.value)}
          >
            {environments.length === 0 ? (
              <option value="">Create an environment first</option>
            ) : (
              environments.map((env) => (
                <option key={env.id} value={env.id}>
                  {env.name}
                </option>
              ))
            )}
          </select>
        </div>

        <div className="space-y-1.5 sm:col-span-5">
          <label
            className="block text-xs font-medium text-[#172033]"
            htmlFor="deploy-build"
          >
            Build
          </label>
          <select
            className="w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-xs text-[#172033] outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15"
            id="deploy-build"
            value={buildId}
            disabled={submitting || builds.length === 0}
            onChange={(event) => setBuildId(event.target.value)}
          >
            {builds.length === 0 ? (
              <option value="">Upload a build first</option>
            ) : (
              builds.map((build) => (
                <option key={build.id} value={build.id}>
                  {build.image_tag ?? build.source_id} ({build.status})
                </option>
              ))
            )}
          </select>
        </div>

        <div className="flex items-center gap-2 sm:col-span-4">
          <button
            className="flex-1 rounded-lg bg-[#2563EB] px-4 py-2 text-xs font-medium text-white transition hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={submitting || !environmentId || !buildId}
          >
            {submitting ? "Queuing…" : "Queue deployment"}
          </button>
          <button
            className="rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-medium text-[#172033] transition hover:bg-[#F8FAFC] disabled:opacity-60"
            type="button"
            onClick={() => void loadData()}
            disabled={loading || submitting}
          >
            Refresh
          </button>
        </div>
      </form>

      {/* Deployment history table */}
      <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div className="border-b border-[#E2E8F0] px-5 py-3.5">
          <h2 className="text-sm font-semibold text-[#172033]">
            Deployment history
          </h2>
        </div>

        {loading ? (
          <p className="p-5 text-xs text-[#64748B]">Loading deployments…</p>
        ) : deployments.length === 0 ? (
          <p className="p-8 text-center text-sm text-[#64748B]">
            No deployments yet. Queue a build above to start an asynchronous
            deployment.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] text-left text-xs">
              <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#64748B]">
                <tr>
                  <th className="px-4 py-2.5">Version</th>
                  <th className="px-4 py-2.5">Environment</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Image &amp; route</th>
                  <th className="px-4 py-2.5">Created</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {deployments.map((deployment) => {
                  const busy = busyActionId === deployment.id;
                  const inFlight = isDeploymentInFlight(deployment.status);
                  const canRollback =
                    deployment.status === "STOPPED" &&
                    Boolean(deployment.image_tag) &&
                    !deployment.is_active;
                  return (
                    <tr key={deployment.id} className="hover:bg-[#F8FAFC]">
                      <td className="px-4 py-3 align-top">
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-[#172033]">
                            v{deployment.version}
                          </span>
                          {deployment.is_active ? (
                            <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                              Active
                            </span>
                          ) : null}
                          {deployment.rollback_from_deployment_id ? (
                            <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-[#1E40AF]">
                              Rollback
                            </span>
                          ) : null}
                        </div>
                      </td>
                      <td className="px-4 py-3 align-top text-[#172033]">
                        {environmentNameById.get(deployment.environment_id) ??
                          "environment"}
                      </td>
                      <td className="px-4 py-3 align-top">
                        <span
                          className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${badgeClass(deployment.status)}`}
                        >
                          {deployment.status}
                        </span>
                        {deployment.retry_count > 0 ? (
                          <p className="mt-1 text-[11px] text-[#64748B]">
                            Retries: {deployment.retry_count}
                          </p>
                        ) : null}
                      </td>
                      <td className="max-w-xs px-4 py-3 align-top">
                        <p className="truncate font-mono text-[#172033]">
                          {deployment.image_tag ?? deployment.id}
                        </p>
                        {deployment.url ? (
                          deployment.routing_status === "active" ? (
                            <a
                              href={deployment.url}
                              target="_blank"
                              rel="noreferrer"
                              className="mt-0.5 block truncate font-mono text-[11px] text-[#2563EB] hover:underline"
                            >
                              {deployment.url}
                            </a>
                          ) : (
                            <p className="mt-0.5 truncate font-mono text-[11px] text-[#64748B]">
                              {deployment.url} ({deployment.routing_status})
                            </p>
                          )
                        ) : null}
                        {deployment.error_summary ? (
                          <p className="mt-1 text-red-700">
                            {deployment.error_summary}
                          </p>
                        ) : null}
                      </td>
                      <td className="px-4 py-3 align-top text-[#64748B]">
                        {new Date(deployment.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 align-top">
                        <div className="flex flex-wrap items-center justify-end gap-1.5">
                          <button
                            className="rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] font-medium text-[#172033] hover:border-[#2563EB] hover:text-[#2563EB]"
                            type="button"
                            onClick={() =>
                              void openInspector(deployment.id, "events")
                            }
                          >
                            Events
                          </button>
                          <button
                            className="rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] font-medium text-[#172033] hover:border-[#2563EB] hover:text-[#2563EB]"
                            type="button"
                            onClick={() =>
                              void openInspector(deployment.id, "logs")
                            }
                          >
                            Logs
                          </button>
                          <button
                            className="rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] font-medium text-[#172033] hover:border-[#2563EB] hover:text-[#2563EB]"
                            type="button"
                            onClick={() =>
                              void openInspector(deployment.id, "health")
                            }
                          >
                            Health
                          </button>
                          {deployment.status === "RUNNING" ? (
                            <button
                              className="rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-700 hover:bg-amber-100 disabled:opacity-60"
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void runAction(deployment, "Stop", () =>
                                  stopDeployment(deployment.id),
                                )
                              }
                            >
                              Stop
                            </button>
                          ) : null}
                          {deployment.status === "RUNNING" ||
                          deployment.status === "STOPPED" ? (
                            <button
                              className="rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] font-medium text-[#172033] hover:border-emerald-300 hover:text-emerald-700 disabled:opacity-60"
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void runAction(deployment, "Restart", () =>
                                  restartDeployment(deployment.id),
                                )
                              }
                            >
                              Restart
                            </button>
                          ) : null}
                          {canRollback ? (
                            <button
                              className="rounded-md border border-blue-200 bg-[#EFF6FF] px-2 py-1 text-[11px] font-medium text-[#1E40AF] hover:bg-blue-100 disabled:opacity-60"
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void runAction(deployment, "Rollback", () =>
                                  rollbackDeployment(deployment.id),
                                )
                              }
                            >
                              Rollback
                            </button>
                          ) : null}
                          {inFlight &&
                          deployment.status !== "CANCEL_REQUESTED" ? (
                            <button
                              className="rounded-md border border-red-200 bg-red-50 px-2 py-1 text-[11px] font-medium text-red-700 hover:bg-red-100 disabled:opacity-60"
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void runAction(deployment, "Cancel", () =>
                                  cancelDeployment(deployment.id),
                                )
                              }
                            >
                              Cancel
                            </button>
                          ) : null}
                          {!inFlight && deployment.status !== "DELETED" ? (
                            <button
                              className="rounded-md border border-[#E2E8F0] bg-white px-2 py-1 text-[11px] font-medium text-[#64748B] hover:border-red-200 hover:bg-red-50 hover:text-red-700 disabled:opacity-60"
                              type="button"
                              disabled={busy}
                              onClick={() => {
                                if (
                                  !window.confirm(
                                    `Delete deployment v${deployment.version} and remove its container/route?`,
                                  )
                                ) {
                                  return;
                                }
                                void runAction(deployment, "Delete", () =>
                                  deleteDeployment(deployment.id),
                                );
                              }}
                            >
                              Delete
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Deployment inspector */}
      {selected ? (
        <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-5 py-3.5">
            <div>
              <h3 className="text-sm font-semibold text-[#172033]">
                Deployment v{selected.version} ({selected.status})
              </h3>
              <p className="mt-0.5 font-mono text-[11px] text-[#64748B]">
                Correlation: {selected.correlation_id}
              </p>
            </div>
            <div className="flex items-center gap-4">
              <div className="flex items-center gap-4">
                {(["events", "logs", "health"] as InspectorTab[]).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    className={`border-b-2 pb-1 text-xs font-medium capitalize transition ${
                      inspectorTab === tab
                        ? "border-[#2563EB] text-[#2563EB]"
                        : "border-transparent text-[#64748B] hover:text-[#172033]"
                    }`}
                    onClick={() => void openInspector(selected.id, tab)}
                  >
                    {tab}
                  </button>
                ))}
              </div>
              <button
                className="rounded-md border border-[#E2E8F0] px-2.5 py-1 text-xs font-medium text-[#64748B] hover:bg-[#F8FAFC] hover:text-[#172033]"
                type="button"
                onClick={() => setSelected(null)}
              >
                Close
              </button>
            </div>
          </div>

          <div className="p-5">
            {loadingInspector ? (
              <p className="text-xs text-[#64748B]">Loading {inspectorTab}…</p>
            ) : inspectorTab === "events" ? (
              selected.events.length === 0 ? (
                <p className="text-xs text-[#64748B]">No events recorded yet.</p>
              ) : (
                <ol className="divide-y divide-[#E2E8F0] rounded-lg border border-[#E2E8F0] text-xs">
                  {selected.events.map((ev) => (
                    <li
                      key={ev.id}
                      className="flex flex-wrap items-baseline justify-between gap-2 px-3.5 py-2.5"
                    >
                      <div className="min-w-0">
                        <span className="font-mono text-[11px] font-medium text-[#1E40AF]">
                          {ev.event_type}
                        </span>
                        <span className="ml-2 text-[#172033]">{ev.message}</span>
                      </div>
                      <span className="shrink-0 text-[11px] text-[#64748B]">
                        {new Date(ev.created_at).toLocaleString()}
                      </span>
                    </li>
                  ))}
                </ol>
              )
            ) : inspectorTab === "logs" ? (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <label
                      className="text-xs font-medium text-[#64748B]"
                      htmlFor="log-source"
                    >
                      Source
                    </label>
                    <select
                      id="log-source"
                      className="rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs text-[#172033] outline-none focus:border-[#2563EB]"
                      value={logSource}
                      onChange={(event) =>
                        void handleLogSourceChange(
                          event.target.value as DeploymentLogSource,
                        )
                      }
                    >
                      <option value="all">all</option>
                      <option value="runtime">runtime</option>
                      <option value="build">build</option>
                    </select>
                    {logs?.truncated ? (
                      <span className="text-xs font-medium text-amber-700">
                        Truncated
                      </span>
                    ) : null}
                  </div>
                  <button
                    className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-medium text-[#172033] transition hover:border-[#2563EB] hover:text-[#2563EB]"
                    type="button"
                    onClick={() => void handleDownloadLogs()}
                  >
                    Download
                  </button>
                </div>
                <pre className="max-h-80 overflow-auto rounded-md bg-[#0F172A] p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-slate-100">
                  {logs && logs.lines.length > 0
                    ? logs.lines.join("\n")
                    : "(No logs captured.)"}
                </pre>
              </div>
            ) : (
              <div className="space-y-4 text-xs">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                    <p className="text-[11px] text-[#64748B]">Container</p>
                    <p className="mt-1 font-medium text-[#172033]">
                      {health?.container_state ?? "—"} (restarts:{" "}
                      {health?.restart_count ?? 0})
                    </p>
                    <p className="mt-0.5 text-[11px] text-[#64748B]">
                      Uptime: {formatUptime(health?.uptime_seconds)}
                      {health?.crashed ? (
                        <span className="ml-1.5 rounded border border-red-200 bg-red-50 px-1.5 py-0.5 text-[10px] font-medium text-red-700">
                          Crashed (exit {health.exit_code ?? "?"})
                        </span>
                      ) : null}
                    </p>
                  </div>
                  <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                    <p className="text-[11px] text-[#64748B]">Health</p>
                    <p className="mt-1 font-medium text-[#172033]">
                      {health?.latest_check
                        ? `${health.latest_check.status} (${health.latest_check.detail})`
                        : "unknown"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                    <p className="text-[11px] text-[#64748B]">CPU</p>
                    <p className="mt-1 font-mono font-medium text-[#172033]">
                      {metrics?.latest?.cpu_percent !== null &&
                      metrics?.latest?.cpu_percent !== undefined
                        ? `${metrics.latest.cpu_percent}%`
                        : "—"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                    <p className="text-[11px] text-[#64748B]">Memory</p>
                    <p className="mt-1 font-mono font-medium text-[#172033]">
                      {metrics?.latest
                        ? `${formatMiB(metrics.latest.memory_usage_bytes)} / ${formatMiB(metrics.latest.memory_limit_bytes)}`
                        : "—"}
                    </p>
                  </div>
                </div>
                {health && health.recent_checks.length > 0 ? (
                  <div className="overflow-x-auto rounded-lg border border-[#E2E8F0]">
                    <table className="w-full min-w-[420px] text-left text-xs">
                      <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#64748B]">
                        <tr>
                          <th className="px-3 py-2">Result</th>
                          <th className="px-3 py-2">Detail</th>
                          <th className="px-3 py-2">Latency</th>
                          <th className="px-3 py-2">Checked</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E2E8F0]">
                        {health.recent_checks.slice(0, 8).map((check) => (
                          <tr key={check.id}>
                            <td className="px-3 py-2">
                              <span
                                className={
                                  check.status === "healthy"
                                    ? "font-medium text-emerald-700"
                                    : "font-medium text-red-700"
                                }
                              >
                                {check.status}
                              </span>
                            </td>
                            <td className="px-3 py-2 text-[#172033]">
                              {check.detail}
                            </td>
                            <td className="px-3 py-2 font-mono text-[#64748B]">
                              {check.response_time_ms !== null
                                ? `${check.response_time_ms}ms`
                                : "—"}
                            </td>
                            <td className="px-3 py-2 text-[#64748B]">
                              {new Date(check.checked_at).toLocaleString()}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-[#64748B]">No health checks recorded yet.</p>
                )}
              </div>
            )}
          </div>
        </section>
      ) : null}
    </div>
  );
}
