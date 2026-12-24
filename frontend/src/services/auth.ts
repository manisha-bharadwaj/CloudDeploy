const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export type AuthUser = {
  id: string;
  email: string;
  is_active: boolean;
  created_at: string;
};

export type AuthSession = {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
};

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

// The access token is kept in memory only. The refresh token lives in an
// HttpOnly cookie that the browser manages and the frontend cannot read.
let accessToken: string | null = null;

// A refresh rotates the cookie, so two parallel refreshes would make the
// second one look like token reuse. All callers share a single in-flight
// refresh instead.
let refreshInFlight: Promise<AuthSession> | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

export function clearAccessToken(): void {
  accessToken = null;
}

async function readErrorDetail(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string") {
      return data.detail;
    }
  } catch {
    // The response body was not JSON; fall through to the generic message.
  }
  return `Request failed with status ${response.status}`;
}

export async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  retryOnUnauthorized = true,
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const token = getAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 401 && retryOnUnauthorized) {
    try {
      const session = await refreshSession();
      accessToken = session.access_token;
      return await requestJson<T>(path, init, false);
    } catch {
      clearAccessToken();
      throw new ApiError("Your session has expired. Please sign in again.", 401);
    }
  }

  if (!response.ok) {
    throw new ApiError(await readErrorDetail(response), response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function register(email: string, password: string): Promise<AuthSession> {
  const session = await requestJson<AuthSession>(
    "/api/v1/auth/register",
    { method: "POST", body: JSON.stringify({ email, password }) },
    false,
  );
  accessToken = session.access_token;
  return session;
}

export async function login(email: string, password: string): Promise<AuthSession> {
  const session = await requestJson<AuthSession>(
    "/api/v1/auth/login",
    { method: "POST", body: JSON.stringify({ email, password }) },
    false,
  );
  accessToken = session.access_token;
  return session;
}

export async function refreshSession(): Promise<AuthSession> {
  if (refreshInFlight) {
    return refreshInFlight;
  }

  refreshInFlight = (async () => {
    const response = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      clearAccessToken();
      throw new ApiError("No active session.", response.status);
    }
    const session = (await response.json()) as AuthSession;
    accessToken = session.access_token;
    return session;
  })();

  try {
    return await refreshInFlight;
  } finally {
    refreshInFlight = null;
  }
}

export async function logout(): Promise<void> {
  try {
    await requestJson<void>("/api/v1/auth/logout", { method: "POST" }, false);
  } finally {
    clearAccessToken();
  }
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  return requestJson<AuthUser>("/api/v1/users/me");
}

export type AuditLogEntry = {
  id: string;
  user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  detail: Record<string, unknown> | null;
  created_at: string;
};

export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<void> {
  await requestJson<void>("/api/v1/users/me/password", {
    method: "POST",
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  });
}

export async function listAuditLogs(
  limit = 50,
  offset = 0,
): Promise<AuditLogEntry[]> {
  return requestJson<AuditLogEntry[]>(
    `/api/v1/users/me/audit-logs?limit=${encodeURIComponent(String(limit))}&offset=${encodeURIComponent(String(offset))}`,
  );
}

export async function restoreSession(): Promise<AuthUser | null> {
  if (getAccessToken()) {
    try {
      return await fetchCurrentUser();
    } catch {
      clearAccessToken();
    }
  }
  try {
    const session = await refreshSession();
    return session.user;
  } catch {
    return null;
  }
}
