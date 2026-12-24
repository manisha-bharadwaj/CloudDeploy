import { requestJson } from "./auth";

export type EnvironmentVariable = {
  id: string;
  project_id: string;
  environment_id: string;
  key: string;
  is_secret: boolean;
  value: string | null;
  masked_value: string;
  created_at: string;
  updated_at: string;
};

export type EnvironmentVariableCreatePayload = {
  key: string;
  value: string;
  is_secret: boolean;
};

export type EnvironmentVariableUpdatePayload = {
  value?: string;
  is_secret?: boolean;
};

export function listEnvVars(environmentId: string): Promise<EnvironmentVariable[]> {
  return requestJson<EnvironmentVariable[]>(
    `/api/v1/environments/${encodeURIComponent(environmentId)}/variables`,
  );
}

export function createEnvVar(
  environmentId: string,
  payload: EnvironmentVariableCreatePayload,
): Promise<EnvironmentVariable> {
  return requestJson<EnvironmentVariable>(
    `/api/v1/environments/${encodeURIComponent(environmentId)}/variables`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
}

export function updateEnvVar(
  variableId: string,
  payload: EnvironmentVariableUpdatePayload,
): Promise<EnvironmentVariable> {
  return requestJson<EnvironmentVariable>(
    `/api/v1/environment-variables/${encodeURIComponent(variableId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
}

export function deleteEnvVar(variableId: string): Promise<void> {
  return requestJson<void>(
    `/api/v1/environment-variables/${encodeURIComponent(variableId)}`,
    { method: "DELETE" },
  );
}
