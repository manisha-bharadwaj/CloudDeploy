import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  changePassword,
  listAuditLogs,
  type AuditLogEntry,
  type AuthUser,
} from "../../services/auth";

type AccountSettingsViewProps = {
  user: AuthUser;
  onPasswordChanged: () => void;
};

const INPUT_CLASS =
  "w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#172033] outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15";

export function AccountSettingsView({
  user,
  onPasswordChanged,
}: AccountSettingsViewProps) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [logsLoading, setLogsLoading] = useState(true);
  const [logsError, setLogsError] = useState<string | null>(null);

  const loadAudit = useCallback(async () => {
    setLogsLoading(true);
    setLogsError(null);
    try {
      const entries = await listAuditLogs(50, 0);
      setAuditLogs(entries);
    } catch (loadError) {
      setLogsError(
        loadError instanceof Error
          ? loadError.message
          : "Could not load audit activity.",
      );
    } finally {
      setLogsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAudit();
  }, [loadAudit]);

  async function handlePasswordSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);

    if (newPassword.length < 12) {
      setError("New password must be at least 12 characters long.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setError("New password and confirmation do not match.");
      return;
    }

    setBusy(true);
    try {
      await changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setNotice("Password updated. Existing sessions have been revoked.");
      onPasswordChanged();
    } catch (submitError) {
      setError(
        submitError instanceof Error
          ? submitError.message
          : "Could not update password.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#172033]">
          Account settings
        </h1>
        <p className="mt-1 text-sm text-[#64748B]">
          Manage your password and review recent security activity.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="space-y-6 lg:col-span-5">
          <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
            <h2 className="text-sm font-semibold text-[#172033]">Profile</h2>
            <dl className="mt-4 space-y-3 text-sm">
              <div className="flex flex-wrap justify-between gap-2">
                <dt className="text-[#64748B]">Email</dt>
                <dd className="font-medium text-[#172033]">{user.email}</dd>
              </div>
              <div className="flex flex-wrap justify-between gap-2 border-t border-[#E2E8F0] pt-3">
                <dt className="text-[#64748B]">Member since</dt>
                <dd className="text-[#172033]">
                  {new Date(user.created_at).toLocaleDateString()}
                </dd>
              </div>
            </dl>
          </section>

          <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
            <h2 className="text-sm font-semibold text-[#172033]">
              Change password
            </h2>
            <p className="mt-1 text-xs text-[#64748B]">
              Updating your password revokes all existing sessions.
            </p>

            {error ? (
              <p
                className="mt-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
                role="alert"
              >
                {error}
              </p>
            ) : null}
            {notice ? (
              <p
                className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700"
                role="status"
              >
                {notice}
              </p>
            ) : null}

            <form className="mt-4 space-y-3" onSubmit={handlePasswordSubmit}>
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="current-password"
                >
                  Current password
                </label>
                <input
                  className={INPUT_CLASS}
                  id="current-password"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(event) => setCurrentPassword(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="new-password"
                >
                  New password
                </label>
                <input
                  className={INPUT_CLASS}
                  id="new-password"
                  type="password"
                  required
                  minLength={12}
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <label
                  className="block text-xs font-medium text-[#172033]"
                  htmlFor="confirm-password"
                >
                  Confirm new password
                </label>
                <input
                  className={INPUT_CLASS}
                  id="confirm-password"
                  type="password"
                  required
                  minLength={12}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                />
              </div>
              <button
                className="rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-60"
                type="submit"
                disabled={busy}
              >
                {busy ? "Updating…" : "Update password"}
              </button>
            </form>
          </section>
        </div>

        <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white lg:col-span-7">
          <div className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] px-5 py-3.5">
            <h2 className="text-sm font-semibold text-[#172033]">
              Recent security activity
            </h2>
            <button
              className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#172033] transition hover:bg-[#F8FAFC]"
              type="button"
              onClick={() => void loadAudit()}
            >
              Refresh
            </button>
          </div>

          {logsError ? (
            <p className="p-5 text-xs text-red-700" role="alert">
              {logsError}
            </p>
          ) : logsLoading ? (
            <p className="p-5 text-xs text-[#64748B]">Loading audit logs…</p>
          ) : auditLogs.length === 0 ? (
            <p className="p-5 text-xs text-[#64748B]">
              No recorded audit activity yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[460px] text-left text-xs">
                <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#64748B]">
                  <tr>
                    <th className="px-4 py-2.5">Action</th>
                    <th className="px-4 py-2.5">Resource</th>
                    <th className="px-4 py-2.5">IP</th>
                    <th className="px-4 py-2.5">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {auditLogs.map((entry) => (
                    <tr key={entry.id} className="hover:bg-[#F8FAFC]">
                      <td className="px-4 py-2.5 font-mono font-medium text-[#1E40AF]">
                        {entry.action}
                      </td>
                      <td className="px-4 py-2.5 text-[#172033]">
                        {entry.resource_type}
                        {entry.resource_id ? (
                          <span className="ml-1.5 font-mono text-[#64748B]">
                            {entry.resource_id.slice(0, 8)}
                          </span>
                        ) : null}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[#64748B]">
                        {entry.ip_address ?? "—"}
                      </td>
                      <td className="px-4 py-2.5 text-[#64748B]">
                        {new Date(entry.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
