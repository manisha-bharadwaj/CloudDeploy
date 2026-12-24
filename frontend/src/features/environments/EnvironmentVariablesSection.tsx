import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  createEnvVar,
  deleteEnvVar,
  listEnvVars,
  updateEnvVar,
  type EnvironmentVariable,
} from "../../services/envVars";
import type { Environment } from "../../services/projects";

type EnvironmentVariablesSectionProps = {
  environments: Environment[];
};

const KEY_PATTERN = /^[A-Za-z_][A-Za-z0-9_]{0,127}$/;
const INPUT_CLASS =
  "w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-xs text-[#172033] placeholder:text-slate-400 outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15";

export function EnvironmentVariablesSection({
  environments,
}: EnvironmentVariablesSectionProps) {
  const [selectedEnvId, setSelectedEnvId] = useState<string>("");
  const [variables, setVariables] = useState<EnvironmentVariable[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [newKey, setNewKey] = useState("");
  const [newValue, setNewValue] = useState("");
  const [newIsSecret, setNewIsSecret] = useState(true);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");

  useEffect(() => {
    if (environments.length === 0) {
      setSelectedEnvId("");
      setVariables([]);
      return;
    }
    if (!selectedEnvId || !environments.some((env) => env.id === selectedEnvId)) {
      setSelectedEnvId(environments[0].id);
    }
  }, [environments, selectedEnvId]);

  const loadVariables = useCallback(async (envId: string) => {
    if (!envId) {
      setVariables([]);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const items = await listEnvVars(envId);
      setVariables(items);
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : "Could not load environment variables.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selectedEnvId) {
      void loadVariables(selectedEnvId);
    }
  }, [selectedEnvId, loadVariables]);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedEnvId) {
      return;
    }
    const trimmedKey = newKey.trim();
    if (!KEY_PATTERN.test(trimmedKey)) {
      setError(
        "Key must start with a letter or underscore and use only letters, digits, and underscores.",
      );
      return;
    }

    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await createEnvVar(selectedEnvId, {
        key: trimmedKey,
        value: newValue,
        is_secret: newIsSecret,
      });
      setNewKey("");
      setNewValue("");
      setNotice(
        `Saved ${trimmedKey}. Changes take effect on the next deployment.`,
      );
      await loadVariables(selectedEnvId);
    } catch (createError) {
      setError(
        createError instanceof Error
          ? createError.message
          : "Could not save environment variable.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveUpdate(variable: EnvironmentVariable) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await updateEnvVar(variable.id, { value: editValue });
      setEditingId(null);
      setEditValue("");
      setNotice(
        `Updated ${variable.key}. Changes take effect on the next deployment.`,
      );
      await loadVariables(selectedEnvId);
    } catch (updateError) {
      setError(
        updateError instanceof Error
          ? updateError.message
          : "Could not update environment variable.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(variable: EnvironmentVariable) {
    if (
      !window.confirm(
        `Delete environment variable "${variable.key}"? This applies to future deployments.`,
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await deleteEnvVar(variable.id);
      setNotice(`Deleted ${variable.key}.`);
      await loadVariables(selectedEnvId);
    } catch (deleteError) {
      setError(
        deleteError instanceof Error
          ? deleteError.message
          : "Could not delete environment variable.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-5 py-4">
        <div>
          <h2 className="text-sm font-semibold text-[#172033]">
            Environment variables
          </h2>
          <p className="mt-0.5 text-xs text-[#64748B]">
            Encrypted at rest. Secret values are write-only and redacted in logs.
          </p>
        </div>
        {environments.length > 0 ? (
          <select
            aria-label="Select environment for variables"
            className="rounded-md border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-xs font-medium text-[#172033] outline-none focus:border-[#2563EB]"
            value={selectedEnvId}
            onChange={(event) => {
              setSelectedEnvId(event.target.value);
              setEditingId(null);
              setEditValue("");
              setNotice(null);
            }}
          >
            {environments.map((env) => (
              <option key={env.id} value={env.id}>
                {env.name}
              </option>
            ))}
          </select>
        ) : null}
      </div>

      <div className="p-5">
        {error ? (
          <p
            className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
            role="alert"
          >
            {error}
          </p>
        ) : null}
        {notice ? (
          <p
            className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700"
            role="status"
          >
            {notice}
          </p>
        ) : null}

        {environments.length === 0 ? (
          <p className="rounded-lg border border-dashed border-[#CBD5E1] px-4 py-6 text-center text-sm text-[#64748B]">
            Create an environment first to configure variables.
          </p>
        ) : (
          <>
            {loading ? (
              <p className="text-xs text-[#64748B]">
                Loading environment variables…
              </p>
            ) : variables.length === 0 ? (
              <p className="rounded-lg border border-dashed border-[#CBD5E1] px-4 py-6 text-center text-sm text-[#64748B]">
                No environment variables configured for this environment.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-lg border border-[#E2E8F0]">
                <table className="w-full min-w-[460px] text-left text-xs">
                  <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#64748B]">
                    <tr>
                      <th className="px-3 py-2">Key</th>
                      <th className="px-3 py-2">Visibility</th>
                      <th className="px-3 py-2">Value</th>
                      <th className="px-3 py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E2E8F0]">
                    {variables.map((item) => (
                      <tr key={item.id} className="align-top">
                        <td colSpan={4} className="p-0">
                          <div className="flex flex-wrap items-center gap-2 px-3 py-2.5 sm:flex-nowrap">
                            <div className="w-1/3 min-w-28 truncate font-mono font-semibold text-[#1E40AF]">
                              {item.key}
                            </div>
                            <div className="w-20 shrink-0">
                              {item.is_secret ? (
                                <span className="inline-flex rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-700">
                                  Secret
                                </span>
                              ) : (
                                <span className="inline-flex rounded-full border border-slate-200 bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
                                  Plain
                                </span>
                              )}
                            </div>
                            <div className="min-w-24 flex-1 truncate font-mono text-[#64748B]">
                              {item.masked_value}
                            </div>
                            <div className="flex shrink-0 items-center justify-end gap-1.5">
                              <button
                                className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#172033] transition hover:border-[#2563EB] hover:text-[#2563EB]"
                                type="button"
                                onClick={() => {
                                  setEditingId(
                                    editingId === item.id ? null : item.id,
                                  );
                                  setEditValue("");
                                }}
                              >
                                {editingId === item.id ? "Cancel" : "Update"}
                              </button>
                              <button
                                className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#64748B] transition hover:border-red-200 hover:bg-red-50 hover:text-red-700 disabled:opacity-60"
                                type="button"
                                disabled={busy}
                                onClick={() => void handleDelete(item)}
                              >
                                Delete
                              </button>
                            </div>
                          </div>
                          {editingId === item.id ? (
                            <div className="flex flex-wrap items-center gap-2 border-t border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2.5">
                              <input
                                aria-label={`New value for ${item.key}`}
                                className="min-w-48 flex-1 rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs text-[#172033] outline-none focus:border-[#2563EB]"
                                placeholder={
                                  item.is_secret
                                    ? "Enter new secret value"
                                    : "Enter new value"
                                }
                                type={item.is_secret ? "password" : "text"}
                                value={editValue}
                                onChange={(event) =>
                                  setEditValue(event.target.value)
                                }
                              />
                              <button
                                className="rounded-md bg-[#2563EB] px-3 py-1.5 text-xs font-medium text-white transition hover:bg-[#1E40AF] disabled:opacity-60"
                                type="button"
                                disabled={busy || editValue.length === 0}
                                onClick={() => void handleSaveUpdate(item)}
                              >
                                Save value
                              </button>
                            </div>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <form
              className="mt-5 space-y-3 border-t border-[#E2E8F0] pt-4"
              onSubmit={handleCreate}
            >
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label
                    className="block text-xs font-medium text-[#172033]"
                    htmlFor="env-var-key"
                  >
                    Variable key
                  </label>
                  <input
                    className={`${INPUT_CLASS} font-mono`}
                    id="env-var-key"
                    placeholder="APP_SECRET"
                    required
                    value={newKey}
                    onChange={(event) => setNewKey(event.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label
                    className="block text-xs font-medium text-[#172033]"
                    htmlFor="env-var-value"
                  >
                    Variable value
                  </label>
                  <input
                    className={INPUT_CLASS}
                    id="env-var-value"
                    type={newIsSecret ? "password" : "text"}
                    required
                    autoComplete="new-password"
                    value={newValue}
                    onChange={(event) => setNewValue(event.target.value)}
                  />
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <label className="inline-flex items-center gap-2 text-xs text-[#64748B]">
                  <input
                    checked={newIsSecret}
                    type="checkbox"
                    className="h-3.5 w-3.5 rounded border-[#CBD5E1] accent-[#2563EB]"
                    onChange={(event) => setNewIsSecret(event.target.checked)}
                  />
                  Mark as secret (write-only, masked in API &amp; redacted in logs)
                </label>
                <button
                  className="rounded-lg bg-[#2563EB] px-4 py-2 text-xs font-medium text-white transition hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-60"
                  type="submit"
                  disabled={busy}
                >
                  {busy ? "Saving…" : "Add variable"}
                </button>
              </div>
            </form>
          </>
        )}
      </div>
    </section>
  );
}
