import { getAccessToken, requestJson } from "./auth";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export type DeploymentEvent = {
  id: string;
  deployment_id: string;
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  message: string;
  event_metadata: Record<string, unknown> | null;
  correlation_id: string;
  created_at: string;
};

export type DeploymentSummary = {
  id: string;
  project_id: string;
  environment_id: string;
  build_id: string | null;
  owner_id: string;
  version: number;
  status: string;
  runtime_provider: string;
  image_tag: string | null;
  image_digest: string | null;
  idempotency_key: string | null;
  task_id: string | null;
  correlation_id: string;
  cancel_requested: boolean;
  retry_count: number;
  is_active: boolean;
  provider_metadata: Record<string, unknown> | null;
  error_summary: string | null;
  hostname: string | null;
  url: string | null;
  routing_status: string;
  rollback_from_deployment_id: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type DeploymentDetail = DeploymentSummary & {
  events: DeploymentEvent[];
};

export type DeploymentInput = {
  environment_id: string;
  build_id: string;
  idempotency_key?: string | null;
};

export type DeploymentLogSource = "all" | "build" | "runtime";

export type DeploymentLogsResponse = {
  deployment_id: string;
  source: string;
  lines: string[];
  total_lines: number;
  offset: number;
  limit: number;
  truncated: boolean;
};

export type HealthCheckRecord = {
  id: string;
  deployment_id: string;
  status: string;
  http_status_code: number | null;
  response_time_ms: number | null;
  detail: string;
  checked_at: string;
};

export type DeploymentHealthResponse = {
  deployment_id: string;
  deployment_status: string;
  container_state: string | null;
  container_running: boolean;
  restart_count: number;
  uptime_seconds?: number | null;
  exit_code?: number | null;
  crashed?: boolean;
  health_check_path: string;
  latest_check: HealthCheckRecord | null;
  recent_checks: HealthCheckRecord[];
};

export type MetricSample = {
  id: string;
  deployment_id: string;
  cpu_percent: number | null;
  memory_usage_bytes: number | null;
  memory_limit_bytes: number | null;
  memory_percent: number | null;
  pids: number | null;
  restart_count: number;
  collected_at: string;
};

export type DeploymentMetricsResponse = {
  deployment_id: string;
  latest: MetricSample | null;
  samples: MetricSample[];
};

export type DomainRoute = {
  id: string;
  project_id: string;
  environment_id: string;
  active_deployment_id: string | null;
  hostname: string;
  url: string;
  routing_status: string;
  updated_at: string;
};

export type EnvironmentHealthSummary = {
  environment_id: string;
  environment_name: string;
  active_deployment_id: string | null;
  active_version: number | null;
  deployment_status: string | null;
  hostname: string | null;
  url: string | null;
  routing_status: string;
  health_status: string;
  http_status_code: number | null;
  response_time_ms: number | null;
  last_checked_at: string | null;
  cpu_percent: number | null;
  memory_percent: number | null;
  restart_count: number;
};

export type ProjectHealthSummaryResponse = {
  project_id: string;
  environments: EnvironmentHealthSummary[];
};

const IN_FLIGHT_STATUSES = new Set([
  "QUEUED",
  "VALIDATING",
  "BUILDING",
  "PUSHING_IMAGE",
  "DEPLOYING",
  "STARTING",
  "HEALTH_CHECKING",
  "CANCEL_REQUESTED",
  "STOPPING",
  "ROLLING_BACK",
  "DELETING",
]);

export function isDeploymentInFlight(status: string): boolean {
  return IN_FLIGHT_STATUSES.has(status);
}

export async function listProjectDeployments(
  projectId: string,
  limit = 50,
  offset = 0,
): Promise<DeploymentSummary[]> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return requestJson<DeploymentSummary[]>(
    `/api/v1/projects/${projectId}/deployments?${params.toString()}`,
  );
}

export async function getDeployment(deploymentId: string): Promise<DeploymentDetail> {
  return requestJson<DeploymentDetail>(`/api/v1/deployments/${deploymentId}`);
}

export async function createDeployment(
  projectId: string,
  input: DeploymentInput,
): Promise<DeploymentDetail> {
  return requestJson<DeploymentDetail>(`/api/v1/projects/${projectId}/deployments`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function cancelDeployment(deploymentId: string): Promise<DeploymentDetail> {
  return requestJson<DeploymentDetail>(`/api/v1/deployments/${deploymentId}/cancel`, {
    method: "POST",
  });
}

export async function stopDeployment(deploymentId: string): Promise<DeploymentDetail> {
  return requestJson<DeploymentDetail>(`/api/v1/deployments/${deploymentId}/stop`, {
    method: "POST",
  });
}

export async function restartDeployment(deploymentId: string): Promise<DeploymentDetail> {
  return requestJson<DeploymentDetail>(`/api/v1/deployments/${deploymentId}/restart`, {
    method: "POST",
  });
}

export async function rollbackDeployment(
  deploymentId: string,
): Promise<DeploymentDetail> {
  return requestJson<DeploymentDetail>(`/api/v1/deployments/${deploymentId}/rollback`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function deleteDeployment(deploymentId: string): Promise<void> {
  await requestJson<void>(`/api/v1/deployments/${deploymentId}`, { method: "DELETE" });
}

export async function getDeploymentLogs(
  deploymentId: string,
  source: DeploymentLogSource = "all",
  tail = 200,
  offset = 0,
  limit = 200,
): Promise<DeploymentLogsResponse> {
  const params = new URLSearchParams({
    source,
    tail: String(tail),
    offset: String(offset),
    limit: String(limit),
  });
  return requestJson<DeploymentLogsResponse>(
    `/api/v1/deployments/${deploymentId}/logs?${params.toString()}`,
  );
}

export async function downloadDeploymentLogs(
  deploymentId: string,
  version: number,
  source: DeploymentLogSource = "all",
): Promise<void> {
  const params = new URLSearchParams({
    source,
    tail: "1000",
    limit: "1000",
    download: "true",
  });
  const headers = new Headers();
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(
    `${API_BASE_URL}/api/v1/deployments/${deploymentId}/logs?${params.toString()}`,
    { headers, credentials: "include" },
  );
  if (!response.ok) {
    throw new Error(`Failed to download logs (HTTP ${response.status}).`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `deployment-v${version}-logs.txt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export async function getDeploymentHealth(
  deploymentId: string,
  live = true,
): Promise<DeploymentHealthResponse> {
  return requestJson<DeploymentHealthResponse>(
    `/api/v1/deployments/${deploymentId}/health?live=${live ? "true" : "false"}`,
  );
}

export async function getDeploymentMetrics(
  deploymentId: string,
  live = true,
): Promise<DeploymentMetricsResponse> {
  return requestJson<DeploymentMetricsResponse>(
    `/api/v1/deployments/${deploymentId}/metrics?live=${live ? "true" : "false"}`,
  );
}

export async function getProjectHealth(
  projectId: string,
): Promise<ProjectHealthSummaryResponse> {
  return requestJson<ProjectHealthSummaryResponse>(
    `/api/v1/projects/${projectId}/health`,
  );
}

export async function getProjectRoutes(projectId: string): Promise<DomainRoute[]> {
  return requestJson<DomainRoute[]>(`/api/v1/projects/${projectId}/routes`);
}
