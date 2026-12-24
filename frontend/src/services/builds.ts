import { requestJson } from "./auth";

export type BuildStatus =
  | "validating"
  | "building"
  | "succeeded"
  | "failed"
  | "timed_out";

export type BuildSummary = {
  id: string;
  project_id: string;
  owner_id: string;
  source_id: string;
  source_filename: string;
  source_size_bytes: number;
  dockerfile_path: string;
  status: BuildStatus;
  image_repository: string | null;
  image_tag: string | null;
  image_id: string | null;
  image_digest: string | null;
  duration_ms: number | null;
  log_truncated: boolean;
  error_summary: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
};

export type BuildDetail = BuildSummary & {
  log_output: string | null;
};

export async function listProjectBuilds(
  projectId: string,
  limit = 50,
  offset = 0,
): Promise<BuildSummary[]> {
  const params = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  return requestJson<BuildSummary[]>(
    `/api/v1/projects/${projectId}/builds?${params.toString()}`,
  );
}

export async function getBuild(buildId: string): Promise<BuildDetail> {
  return requestJson<BuildDetail>(`/api/v1/builds/${buildId}`);
}

export async function uploadAndBuild(
  projectId: string,
  file: File,
  dockerfilePath = "Dockerfile",
): Promise<BuildDetail> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("dockerfile_path", dockerfilePath.trim() || "Dockerfile");
  return requestJson<BuildDetail>(`/api/v1/projects/${projectId}/builds`, {
    method: "POST",
    body: formData,
  });
}

export async function deleteBuild(buildId: string): Promise<void> {
  await requestJson<void>(`/api/v1/builds/${buildId}`, { method: "DELETE" });
}
