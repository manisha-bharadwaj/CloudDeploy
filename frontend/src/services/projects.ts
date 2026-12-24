import { requestJson } from "./auth";

export type Project = {
  id: string;
  owner_id: string;
  name: string;
  slug: string;
  description: string | null;
  application_port: number;
  health_check_path: string;
  runtime_provider: string;
  status: "active" | "deprecated";
  deprecated_at: string | null;
  created_at: string;
  updated_at: string;
};

export type Environment = {
  id: string;
  project_id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
};

export type ProjectDetail = Project & { environments: Environment[] };

export type EnvironmentName = "development" | "staging" | "production";

export type ProjectInput = {
  name: string;
  description: string | null;
  slug: string | null;
  application_port: number;
  health_check_path: string;
  runtime_provider: string;
};

export type ProjectUpdate = Partial<ProjectInput>;

export type EnvironmentInput = {
  name: EnvironmentName;
  description: string | null;
};

export const ENVIRONMENT_NAMES: EnvironmentName[] = [
  "development",
  "staging",
  "production",
];

export const RUNTIME_PROVIDERS = ["docker", "ec2_docker"] as const;

export async function listProjects(): Promise<Project[]> {
  return requestJson<Project[]>("/api/v1/projects");
}

export async function getProject(projectId: string): Promise<ProjectDetail> {
  return requestJson<ProjectDetail>(`/api/v1/projects/${projectId}`);
}

export async function createProject(input: ProjectInput): Promise<Project> {
  return requestJson<Project>("/api/v1/projects", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateProject(
  projectId: string,
  input: ProjectUpdate,
): Promise<Project> {
  return requestJson<Project>(`/api/v1/projects/${projectId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function deprecateProject(projectId: string): Promise<Project> {
  return requestJson<Project>(`/api/v1/projects/${projectId}/deprecate`, {
    method: "POST",
  });
}

export async function deleteProject(projectId: string): Promise<void> {
  await requestJson<void>(`/api/v1/projects/${projectId}`, { method: "DELETE" });
}

export async function listEnvironments(projectId: string): Promise<Environment[]> {
  return requestJson<Environment[]>(`/api/v1/projects/${projectId}/environments`);
}

export async function createEnvironment(
  projectId: string,
  input: EnvironmentInput,
): Promise<Environment> {
  return requestJson<Environment>(`/api/v1/projects/${projectId}/environments`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateEnvironment(
  environmentId: string,
  input: Partial<EnvironmentInput>,
): Promise<Environment> {
  return requestJson<Environment>(`/api/v1/environments/${environmentId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function deleteEnvironment(environmentId: string): Promise<void> {
  await requestJson<void>(`/api/v1/environments/${environmentId}`, { method: "DELETE" });
}
