export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export type HealthResponse = {
  status: string;
  service: string;
  environment: string;
};

const REQUEST_TIMEOUT_MS = 5000;

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const timeoutController = new AbortController();
  const timeoutId = window.setTimeout(() => timeoutController.abort(), REQUEST_TIMEOUT_MS);
  const requestSignal = signal
    ? AbortSignal.any([signal, timeoutController.signal])
    : timeoutController.signal;

  try {
    const response = await fetch(`${API_BASE_URL}/health`, {
      headers: { Accept: "application/json" },
      signal: requestSignal,
    });

    if (!response.ok) {
      throw new Error(`Backend responded with HTTP ${response.status}.`);
    }

    return (await response.json()) as HealthResponse;
  } finally {
    window.clearTimeout(timeoutId);
  }
}
