import type { AuthUser } from "../../services/auth";

type ProfilePanelProps = {
  user: AuthUser;
  busy: boolean;
  onLogout: () => Promise<void>;
};

export function ProfilePanel({ user, busy, onLogout }: ProfilePanelProps) {
  return (
    <div className="space-y-4">
      <dl className="space-y-2 text-sm">
        <div className="flex justify-between gap-4">
          <dt className="text-slate-400">Email</dt>
          <dd className="font-medium">{user.email}</dd>
        </div>
        <div className="flex justify-between gap-4">
          <dt className="text-slate-400">User ID</dt>
          <dd className="font-mono text-xs">{user.id}</dd>
        </div>
        <div className="flex justify-between gap-4">
          <dt className="text-slate-400">Member since</dt>
          <dd className="font-medium">{new Date(user.created_at).toLocaleString()}</dd>
        </div>
      </dl>
      <button
        className="w-full rounded-lg border border-slate-700 px-4 py-2 text-sm font-semibold text-slate-200 transition hover:border-slate-500 hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
        type="button"
        disabled={busy}
        onClick={() => void onLogout()}
      >
        {busy ? "Signing out…" : "Sign out"}
      </button>
    </div>
  );
}
